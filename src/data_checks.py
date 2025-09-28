# src/data_checks.py
import pandas as pd

class DataIssue(Exception):
    """Raised when fatal data validation issues are found."""
    pass

def _require(cond, msg, issues):
    if not cond:
        issues.append(("FATAL", msg))

def _warn(cond, msg, issues):
    if not cond:
        issues.append(("WARN", msg))

def check_inputs(items: pd.DataFrame, inv: pd.DataFrame, fc: pd.DataFrame, inbound: pd.DataFrame):
    issues = []

    # Basic presence
    _require(not items.empty, "items is empty", issues)
    _require(not inv.empty, "inventory is empty", issues)
    _require(not fc.empty, "forecast_weekly is empty", issues)

    if items.empty or inv.empty or fc.empty:
        raise DataIssue("; ".join(m for s,m in issues if s=="FATAL"))

    # Required columns
    for tbl, cols in {
        "items": ["item_id","hold_cost","stockout_penalty","lead_time_days"],
        "inventory": ["item_id","on_hand"],
        "forecast_weekly": ["item_id","week_start","forecast_qty"],
    }.items():
        df = {"items":items,"inventory":inv,"forecast_weekly":fc}[tbl]
        missing = [c for c in cols if c not in df.columns]
        _require(len(missing)==0, f"{tbl} missing columns: {missing}", issues)

    # Negative or nulls
    _warn((items["hold_cost"]>=0).all(), "items.hold_cost has negatives", issues)
    _warn((items["stockout_penalty"]>=0).all(), "items.stockout_penalty has negatives", issues)
    _require((items["lead_time_days"]>=0).all(), "items.lead_time_days has negatives", issues)
    _require((inv["on_hand"]>=0).all(), "inventory.on_hand has negatives", issues)
    _require(fc["forecast_qty"].isna().sum()==0, "forecast has NaNs", issues)
    _warn((fc["forecast_qty"]>=0).all(), "forecast has negatives", issues)

    # Calendar continuity per SKU (weekly)
    fc = fc.copy()
    fc["week_start"] = pd.to_datetime(fc["week_start"])
    for sku, g in fc.groupby("item_id"):
        g = g.sort_values("week_start")
        diffs = (g["week_start"].diff().dt.days.dropna()).unique()
        if len(diffs)>0 and not set(diffs).issubset({7}):
            _warn(False, f"{sku}: forecast weeks not 7-day steps", issues)

    # Inbound alignment warnings
    if not inbound.empty:
        inbound = inbound.copy()
        inbound["arrival_week_start"] = pd.to_datetime(inbound["arrival_week_start"])
        missing_match = (~inbound.set_index(["item_id","arrival_week_start"]).index
                         .isin(fc.set_index(["item_id","week_start"]).index)).any()
        _warn(not missing_match, "inbound has arrivals outside forecast calendar (will be treated as zero in plots)", issues)

    # SKU coverage
    sku_fc = set(fc["item_id"].unique())
    sku_items = set(items["item_id"].unique())
    sku_inv = set(inv["item_id"].unique())
    _require(sku_fc.issubset(sku_items), f"SKUs in forecast not present in items: {sorted(sku_fc - sku_items)}", issues)
    _require(sku_fc.issubset(sku_inv),   f"SKUs in forecast not present in inventory: {sorted(sku_fc - sku_inv)}", issues)

    fatals = [m for s,m in issues if s=="FATAL"]
    if fatals:
        raise DataIssue("; ".join(fatals))
    return issues  # list of ("WARN"/"FATAL", message)
