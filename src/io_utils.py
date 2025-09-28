import math
import pandas as pd
from pathlib import Path
from typing import Dict, Any

def _get(df_row, col, default=None, cast=float):
    if col in df_row.index and pd.notna(df_row[col]):
        return cast(df_row[col])
    return default

def load_csvs(data_dir: str):
    data_path = Path(data_dir)
    items = pd.read_csv(data_path / "items.csv")
    inv = pd.read_csv(data_path / "inventory.csv")
    fc = pd.read_csv(data_path / "forecast_weekly.csv", parse_dates=["week_start"])
    # NEW: inbound POs (optional)
    inbound_path = data_path / "inbound_pos.csv"
    if inbound_path.exists():
        inbound = pd.read_csv(inbound_path, parse_dates=["arrival_week_start"])
    else:
        inbound = pd.DataFrame(columns=["item_id","arrival_week_start","qty"])
    return items, inv, fc, inbound

def build_sku_inputs(items: pd.DataFrame, inv: pd.DataFrame, fc: pd.DataFrame,
                     inbound: pd.DataFrame, sku_id: str) -> Dict[str, Any]:
    m = items[items.item_id == sku_id].iloc[0]
    on_hand = int(inv[inv.item_id == sku_id]["on_hand"].iloc[0])

    # Planning calendar = all weeks we’ll solve for, taken from the forecast
    g = fc[fc.item_id == sku_id].sort_values("week_start").reset_index(drop=True)
    weeks = g["week_start"].tolist()
    demands = g["forecast_qty"].to_numpy()

    # Map inbound arrivals to the calendar
    inbound_sku = inbound[inbound.item_id == sku_id].copy()
    if not inbound_sku.empty:
        inbound_sku = inbound_sku.groupby("arrival_week_start", as_index=False)["qty"].sum()
    arrivals_map = {d: 0.0 for d in weeks}
    for _, row in inbound_sku.iterrows():
        d = row["arrival_week_start"]
        if d in arrivals_map:
            arrivals_map[d] += float(row["qty"])
    exog_arrivals = [arrivals_map[d] for d in weeks]  # aligned list per week

    # Lead time in weeks
    lead_weeks = max(0, round(float(m["lead_time_days"]) / 7.0))

    # Optional knobs
    fixed_order_cost   = _get(m, "fixed_order_cost",   0.0, float)
    service_level      = _get(m, "service_level",      None, float)
    forecast_stddev    = _get(m, "forecast_stddev",    None, float)
    max_order_per_per  = _get(m, "max_order_per_period", 0.0, float)
    max_end_inv        = _get(m, "max_ending_inventory", 0.0, float)
    no_backorders_flag = _get(m, "no_backorders",      0.0, float)

    # Safety stock (if requested)
    safety_stock = 0.0
    if service_level is not None and forecast_stddev is not None and lead_weeks > 0:
        z_table = {0.90: 1.2816, 0.95: 1.6449, 0.975: 1.96, 0.98: 2.0537, 0.99: 2.3263}
        z = z_table.get(round(service_level, 3), 1.6449)
        safety_stock = z * forecast_stddev * math.sqrt(lead_weeks)

    return {
        "demands": demands,
        "on_hand0": on_hand,
        "hold_cost": float(m["holding_cost_per_week"]),
        "stockout_pen": float(m["stockout_penalty"]),
        "lead_L": int(lead_weeks),
        "moq": int(m["moq"]),
        "order_multiple": int(m["order_multiple"]),
        "fixed_order_cost": float(fixed_order_cost or 0.0),
        "safety_stock": float(safety_stock),
        "max_order_per_period": float(max_order_per_per or 0.0),
        "max_ending_inventory": float(max_end_inv or 0.0),
        "allow_backorders": (no_backorders_flag != 1.0) and (safety_stock <= 0.0),
        "exogenous_arrivals": exog_arrivals,   # NEW
        "periods": list(range(len(demands))),
        "calendar": weeks,
    }
