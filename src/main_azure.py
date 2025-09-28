# src/main_azure.py
from pathlib import Path
import os
import argparse
import numpy as np
import pandas as pd

from dotenv import load_dotenv
from sqlalchemy import text

from azure_io import make_engine, load_sql_tables, write_decisions_to_sql, write_run_metrics
from io_utils import build_sku_inputs
from optimizer import optimize_single
from data_checks import check_inputs, DataIssue

# Load .env at startup
load_dotenv()

# ---- Connection settings from environment
SERVER   = os.getenv("AZURE_SQL_SERVER")
DATABASE = os.getenv("AZURE_SQL_DATABASE")
USERNAME = os.getenv("AZURE_SQL_USERNAME")
PASSWORD = os.getenv("AZURE_SQL_PASSWORD")
DRIVER   = os.getenv("AZURE_SQL_DRIVER", "ODBC Driver 18 for SQL Server")

# Fail fast if required vars missing
missing = [k for k, v in {
    "AZURE_SQL_SERVER": SERVER,
    "AZURE_SQL_DATABASE": DATABASE,
    "AZURE_SQL_USERNAME": USERNAME,
    "AZURE_SQL_PASSWORD": PASSWORD,
}.items() if not v]
if missing:
    raise RuntimeError(f"Missing env vars in .env: {', '.join(missing)}")

# ---- Helpers for run lifecycle & params
def start_run(engine, notes: str = None) -> str:
    with engine.begin() as conn:
        res = conn.execute(
            text("INSERT INTO runs (notes) OUTPUT inserted.run_id VALUES (:notes)"),
            {"notes": notes or "inventory-optimizer run"},
        )
        run_id = res.scalar()
    return str(run_id)

def finish_run(engine, run_id: str, status: str = "success"):
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE runs SET finished_at = SYSUTCDATETIME(), status = :status WHERE run_id = :rid"),
            {"status": status, "rid": run_id},
        )

def read_parameters(engine) -> dict:
    try:
        with engine.connect() as conn:
            rows = conn.execute(text("SELECT param_name, param_value FROM parameters"))
            return {r.param_name: r.param_value for r in rows}
    except Exception:
        return {}

def load_scenario_overrides(engine, scenario_id: int) -> pd.DataFrame:
    """Return overrides for a scenario_id (empty DF if None or inactive)."""
    if scenario_id is None:
        return pd.DataFrame()
    q = """
    SELECT o.*
    FROM dbo.scenario_item_overrides o
    JOIN dbo.scenarios s ON s.scenario_id = o.scenario_id
    WHERE o.scenario_id = :sid AND s.is_active = 1
    """
    with engine.connect() as conn:
        return pd.read_sql(text(q), conn, params={"sid": scenario_id})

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

def parse_args():
    p = argparse.ArgumentParser(description="Inventory optimizer (Azure SQL)")
    p.add_argument("--sku", type=str, default=None,
                   help="Run only this SKU (default: all SKUs)")
    p.add_argument("--horizon", type=int, default=None,
                   help="Override planning horizon in weeks (default: DB/params)")
    p.add_argument("--notes", type=str, default=None,
                   help="Optional note to attach to the run")
    p.add_argument("--scenario", type=int, default=None,
                   help="Scenario ID from dbo.scenarios (optional)")
    return p.parse_args()

def main():
    args = parse_args()

    # Make engine and quick connectivity probe
    engine = make_engine(SERVER, DATABASE, USERNAME, PASSWORD, driver=DRIVER)
    with engine.connect() as conn:
        rows = conn.exec_driver_sql("SELECT TOP (1) name FROM sys.tables").fetchall()
        print("Connected in main():", rows)

    # Params (optional tuning knobs saved in DB)
    params = read_parameters(engine)
    print("Params:", params)
    if args.horizon is not None:
        params["planning_horizon_weeks"] = str(args.horizon)

    # Start a run
    run_note = args.notes or f"manual run; scenario={args.scenario}"
    run_id = start_run(engine, notes=run_note)

    try:
        # Load base tables
        items, inv, fc, inbound = load_sql_tables(engine)

        # Optional SKU filter
        if args.sku:
            fc = fc[fc["item_id"] == args.sku]
            if fc.empty:
                print(f"No forecast rows found for {args.sku}. Aborting.")
                write_run_metrics(engine, run_id, status="no-results",
                                  sku_count=0, total_orders=0, total_backorders=0,
                                  stockout_weeks=0, notes=f"No forecast for {args.sku}")
                finish_run(engine, run_id, status="no-results")
                return

        # Optional horizon override: trim per-SKU to first N weeks
        if args.horizon:
            fc = fc.sort_values(["item_id", "week_start"])
            ffc = (fc.groupby("item_id", group_keys=False)
                .apply(lambda g: g.head(args.horizon), include_groups=False)
                .reset_index(drop=True))

        # Data validation
        issues = check_inputs(items, inv, fc, inbound)
        for lvl, msg in issues:
            if lvl == "WARN":
                print("WARN:", msg)

        # Load & apply scenario overrides (if any)
        sc_over = load_scenario_overrides(engine, args.scenario)
        if not sc_over.empty:
            items = items.copy()
            # item attribute overrides
            for _, r in sc_over.iterrows():
                mask = items["item_id"] == r["item_id"]
                if "hold_cost" in sc_over.columns and pd.notna(r.get("hold_cost")):
                    items.loc[mask, "hold_cost"] = float(r["hold_cost"])
                if "stockout_penalty" in sc_over.columns and pd.notna(r.get("stockout_penalty")):
                    items.loc[mask, "stockout_penalty"] = float(r["stockout_penalty"])
                if "backorder_cap" in sc_over.columns and pd.notna(r.get("backorder_cap")):
                    items.loc[mask, "backorder_cap"] = float(r["backorder_cap"])
                if "max_ending_inventory" in sc_over.columns and pd.notna(r.get("max_ending_inventory")):
                    items.loc[mask, "max_ending_inventory"] = float(r["max_ending_inventory"])
                if "max_order_per_period" in sc_over.columns and pd.notna(r.get("max_order_per_period")):
                    items.loc[mask, "max_order_per_period"] = float(r["max_order_per_period"])

            # starting on-hand delta (optional)
            if "start_on_hand_delta" in sc_over.columns:
                inv = inv.copy()
                inv = inv.merge(sc_over[["item_id", "start_on_hand_delta"]], on="item_id", how="left")
                inv["start_on_hand_delta"] = inv["start_on_hand_delta"].fillna(0).infer_objects(copy=False)
                inv["on_hand"] = inv["on_hand"] + inv["start_on_hand_delta"]
                inv.drop(columns=["start_on_hand_delta"], inplace=True)

        # Solve per SKU
        results, summaries, infeasible_skus = [], [], []
        for sku in sorted(fc["item_id"].unique()):
            inp = build_sku_inputs(items, inv, fc, inbound, sku)

            # pick up per-SKU cap if present
            cap = None
            if "backorder_cap" in items.columns:
                row = items[items["item_id"] == sku]
                if not row.empty and pd.notna(row.iloc[0].get("backorder_cap")):
                    cap = float(row.iloc[0]["backorder_cap"])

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
                exogenous_arrivals=inp["exogenous_arrivals"],
                periods=inp["periods"],
                backorder_cap=cap,
            )
            if res is None:
                print(f"No feasible solution for {sku}")
                infeasible_skus.append(sku)
                continue

            orders, invs, backs, obj = res
            df = pd.DataFrame({
                "item_id": sku,
                "week_start": inp["calendar"],
                "order_qty": np.rint(orders).astype(int),
                "ending_inventory": np.round(invs, 4),
                "backorders": np.round(backs, 4),
                "run_id": run_id,
            })
            results.append(df)

            kpi = kpis_for_block(df)
            kpi["item_id"] = sku
            summaries.append(kpi)

        # No results?
        if not results:
            print("No results produced.")
            note = "No feasible SKUs"
            if infeasible_skus:
                note += f": {', '.join(infeasible_skus)}"
            write_run_metrics(engine, run_id, status="no-results",
                              sku_count=0, total_orders=0, total_backorders=0,
                              stockout_weeks=0, notes=note)
            finish_run(engine, run_id, status="no-results")
            return

        # Append decisions
        all_decisions = pd.concat(results, ignore_index=True)
        all_decisions.to_sql("decisions", engine, if_exists="append", index=False)
        print(f"Wrote {len(all_decisions)} rows to decisions table for run {run_id}.")

        # KPI summary print
        kpi_df = pd.DataFrame(summaries)[
            ["item_id", "total_order_qty", "num_order_events",
             "avg_ending_inventory", "max_ending_inventory",
             "total_backorders", "stockout_weeks"]
        ]
        print("\nKPI Summary:")
        print(kpi_df.to_string(index=False))

        # Aggregate metrics for this run
        sku_count        = kpi_df.shape[0]
        total_orders     = float(kpi_df["total_order_qty"].sum())
        total_backorders = float(kpi_df["total_backorders"].sum())
        stockout_weeks   = int(kpi_df["stockout_weeks"].sum())
        notes = ""
        if infeasible_skus:
            notes = f"Infeasible SKUs: {', '.join(infeasible_skus)}"

        write_run_metrics(engine, run_id, status="success",
                          sku_count=sku_count, total_orders=total_orders,
                          total_backorders=total_backorders, stockout_weeks=stockout_weeks,
                          notes=notes)
        finish_run(engine, run_id, status="success")

    except DataIssue as di:
        # Validation failure → log & finish as error
        write_run_metrics(engine, run_id, status="error", sku_count=0,
                          total_orders=0, total_backorders=0, stockout_weeks=0,
                          notes=f"DataIssue: {str(di)}")
        finish_run(engine, run_id, status="error")
        raise
    except Exception as e:
        # Unexpected crash → log & finish as error
        write_run_metrics(engine, run_id, status="error", sku_count=0,
                          total_orders=0, total_backorders=0, stockout_weeks=0,
                          notes=str(e))
        finish_run(engine, run_id, status="error")
        raise

if __name__ == "__main__":
    main()
