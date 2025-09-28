from pathlib import Path
import pandas as pd
import numpy as np
from io_utils import load_csvs, build_sku_inputs
from optimizer import optimize_single

DATA_DIR = str(Path(__file__).resolve().parents[1] / "data")

def kpis_for_block(df: pd.DataFrame) -> dict:
    orders = df["order_qty"].values
    inv    = df["ending_inventory"].values
    backs  = df["backorders"].values if "backorders" in df.columns else np.zeros_like(orders)
    return {
        "total_order_qty": float(np.sum(orders)),
        "num_order_events": int(np.sum(np.array(orders) > 0.0001)),
        "avg_ending_inventory": float(np.mean(inv)),
        "max_ending_inventory": float(np.max(inv)),
        "total_backorders": float(np.sum(backs)),
        "stockout_weeks": int(np.sum(np.array(backs) > 0.0001)),
    }

def solve_all():
    items, inv, fc, inbound = load_csvs(DATA_DIR)
    results, summaries = [], []

    for sku in sorted(fc["item_id"].unique()):
        try:
            inp = build_sku_inputs(items, inv, fc, inbound, sku)
        except IndexError:
            print(f"Skipping {sku}: metadata or inventory missing")
            continue

        res = optimize_single(
            demands=inp["demands"],
            on_hand0=inp["on_hand0"],
            hold_cost=inp["hold_cost"],
            stockout_pen=inp["stockout_pen"],
            lead_L=inp["lead_L"],
            moq=inp["moq"],
            order_multiple=inp["order_multiple"],
            fixed_order_cost=inp["fixed_order_cost"],
            safety_stock=inp["safety_stock"],
            max_order_per_period=inp["max_order_per_period"],
            max_ending_inventory=inp["max_ending_inventory"],
            allow_backorders=inp["allow_backorders"],
            exogenous_arrivals=inp["exogenous_arrivals"],   # NEW
            periods=inp["periods"],
        )
        if res is None:
            print(f"No feasible solution for {sku}")
            continue

        orders, invs, backs, obj = res
        orders_rounded = np.rint(orders).astype(int)
        df = pd.DataFrame({
            "item_id": sku,
            "week_start": inp["calendar"],
            "order_qty": orders_rounded,
            "ending_inventory": np.round(invs, 4),
            "backorders": np.round(backs, 4),
        })
        results.append(df)

        summary = kpis_for_block(df)
        summary["item_id"] = sku
        summaries.append(summary)

    if not results:
        print("No results produced.")
        return

    all_decisions = pd.concat(results, ignore_index=True)
    out_path = Path(__file__).resolve().parents[1] / "decisions.csv"
    all_decisions.to_csv(out_path, index=False)
    print(f"\nSaved combined decisions to: {out_path}\n")

    for sku, g in all_decisions.groupby("item_id"):
        print(f"==== {sku} ====")
        print(g.to_string(index=False))
        kpi = next(s for s in summaries if s["item_id"] == sku)
        print(f"\nKPIs: total_order_qty={kpi['total_order_qty']:.0f}, "
              f"num_order_events={kpi['num_order_events']}, "
              f"avg_inv={kpi['avg_ending_inventory']:.1f}, "
              f"max_inv={kpi['max_ending_inventory']:.1f}, "
              f"total_backorders={kpi['total_backorders']:.0f}, "
              f"stockout_weeks={kpi['stockout_weeks']}\n")

    kpi_out = Path(__file__).resolve().parents[1] / "kpi_summary.csv"
    pd.DataFrame(summaries).to_csv(kpi_out, index=False)
    print(f"Saved KPI summary to: {kpi_out}")

if __name__ == "__main__":
    solve_all()
