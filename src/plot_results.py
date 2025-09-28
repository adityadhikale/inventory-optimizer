# src/plot_results.py
import os
import math
from pathlib import Path

import pandas as pd
import matplotlib.pyplot as plt
from dotenv import load_dotenv

from azure_io import make_engine, load_sql_tables  # uses your URL.create builder

ROOT = Path(__file__).resolve().parents[1]
PLOTS_DIR = ROOT / "plots"

def _compute_safety_stock(items_row) -> float:
    """
    SS = z * forecast_stddev * sqrt(lead_weeks), enforced from t >= lead time.
    service_level and forecast_stddev must be present; otherwise returns 0.
    """
    try:
        lead_days = float(items_row.get("lead_time_days", 0) or 0)
        lead_weeks = max(0, round(lead_days / 7.0))
        service_level = items_row.get("service_level", None)
        forecast_stddev = items_row.get("forecast_stddev", None)
        if pd.isna(service_level) or pd.isna(forecast_stddev) or lead_weeks <= 0:
            return 0.0
        z_table = {0.90: 1.2816, 0.95: 1.6449, 0.975: 1.96, 0.98: 2.0537, 0.99: 2.3263}
        z = z_table.get(round(float(service_level), 3), 1.6449)
        return float(z * float(forecast_stddev) * math.sqrt(lead_weeks))
    except Exception:
        return 0.0

def main():
    load_dotenv()

    server   = os.getenv("AZURE_SQL_SERVER")
    database = os.getenv("AZURE_SQL_DATABASE")
    username = os.getenv("AZURE_SQL_USERNAME")
    password = os.getenv("AZURE_SQL_PASSWORD")
    driver   = os.getenv("AZURE_SQL_DRIVER", "ODBC Driver 18 for SQL Server")

    # connect
    engine = make_engine(server, database, username, password, driver=driver)

    # read decisions + inputs from Azure SQL
    try:
        decisions = pd.read_sql(
            "SELECT * FROM decisions",
            engine,
            parse_dates=["week_start"],
        )
    except Exception as e:
        print("Could not read 'decisions' table. Run main_azure.py first.")
        raise

    if decisions.empty:
        print("decisions table is empty. Run main_azure.py to generate plans.")
        return

    # items, inventory, forecast, inbound
    items, inv, fc, inbound = load_sql_tables(engine)
    fc["week_start"] = pd.to_datetime(fc["week_start"])
    if not inbound.empty:
        inbound["arrival_week_start"] = pd.to_datetime(inbound["arrival_week_start"])

    # index helpers
    demand = (
        fc.sort_values(["item_id", "week_start"])
          .set_index(["item_id", "week_start"])["forecast_qty"]
    )
    items_lk = items.set_index("item_id").to_dict(orient="index")

    PLOTS_DIR.mkdir(exist_ok=True)

    for sku, g in decisions.groupby("item_id"):
        g = g.sort_values("week_start").reset_index(drop=True)

        # align demand to decision calendar
        idx = pd.MultiIndex.from_product([[sku], g["week_start"]], names=["item_id", "week_start"])
        d_series = demand.reindex(idx).reset_index(drop=True).fillna(0.0)

        # compute safety stock (flat line)
        ss = _compute_safety_stock(items_lk.get(sku, {}))

        # exogenous arrivals aligned to same calendar
        arrivals = pd.Series(0.0, index=g["week_start"])
        if not inbound.empty:
            inbound_sku = inbound[inbound["item_id"] == sku]
            if not inbound_sku.empty:
                arr_sum = (
                    inbound_sku.groupby("arrival_week_start")["qty"]
                    .sum()
                    .reindex(g["week_start"])
                    .fillna(0.0)
                )
                arrivals = arr_sum

        # --- Plot 1: Demand vs Orders (+ Arrivals bars)
        plt.figure()
        plt.plot(g["week_start"], d_series.values, label="Demand")
        plt.plot(g["week_start"], g["order_qty"].values, label="Order Qty")
        plt.bar(g["week_start"], arrivals.values, label="Inbound Arrivals")
        plt.title(f"{sku} — Demand vs Orders (+ Arrivals)")
        plt.xlabel("Week"); plt.ylabel("Units"); plt.legend()
        out1 = PLOTS_DIR / f"{sku}_demand_orders_arrivals.png"
        plt.savefig(out1, bbox_inches="tight"); plt.close()

        # --- Plot 2: Ending Inventory (+ Safety Stock)
        plt.figure()
        plt.plot(g["week_start"], g["ending_inventory"].values, label="Ending Inventory")
        if ss and ss > 0:
            plt.plot(g["week_start"], [ss] * len(g), linestyle="--", label=f"Safety Stock ({ss:.1f})")
        plt.title(f"{sku} — Ending Inventory")
        plt.xlabel("Week"); plt.ylabel("Units"); plt.legend()
        out2 = PLOTS_DIR / f"{sku}_ending_inventory.png"
        plt.savefig(out2, bbox_inches="tight"); plt.close()

        # --- Plot 3: Backorders (only if present)
        if "backorders" in g.columns and (g["backorders"] > 0).any():
            plt.figure()
            plt.plot(g["week_start"], g["backorders"].values, label="Backorders")
            plt.title(f"{sku} — Backorders")
            plt.xlabel("Week"); plt.ylabel("Units"); plt.legend()
            out3 = PLOTS_DIR / f"{sku}_backorders.png"
            plt.savefig(out3, bbox_inches="tight"); plt.close()

        print(f"Saved plots for {sku} → {out1.name}, {out2.name}" + (", backorders" if (g.get("backorders", 0) > 0).any() else ""))

if __name__ == "__main__":
    main()
