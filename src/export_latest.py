# src/export_latest.py
import os
from pathlib import Path
import pandas as pd
from dotenv import load_dotenv
from azure_io import make_engine

ROOT = Path(__file__).resolve().parents[1]
EXPORTS = ROOT / "exports"
EXPORTS.mkdir(exist_ok=True)

def main():
    load_dotenv()
    server   = os.getenv("AZURE_SQL_SERVER")
    database = os.getenv("AZURE_SQL_DATABASE")
    username = os.getenv("AZURE_SQL_USERNAME")
    password = os.getenv("AZURE_SQL_PASSWORD")
    driver   = os.getenv("AZURE_SQL_DRIVER", "ODBC Driver 18 for SQL Server")

    engine = make_engine(server, database, username, password, driver=driver)

    dec = pd.read_sql("SELECT * FROM vw_decisions_latest", engine, parse_dates=["week_start"])
    kpi = pd.read_sql("SELECT * FROM vw_kpi_latest", engine)

    # CSVs
    dec_csv = EXPORTS / "decisions_latest.csv"
    kpi_csv = EXPORTS / "kpi_latest.csv"
    dec.to_csv(dec_csv, index=False)
    kpi.to_csv(kpi_csv, index=False)

    # XLSX (single workbook with two sheets)
    xlsx_path = EXPORTS / "latest_plan.xlsx"
    with pd.ExcelWriter(xlsx_path, engine="xlsxwriter") as writer:
        dec.to_excel(writer, sheet_name="decisions", index=False)
        kpi.to_excel(writer, sheet_name="kpi", index=False)

    print(f"Exported:\n- {dec_csv}\n- {kpi_csv}\n- {xlsx_path}")

if __name__ == "__main__":
    main()
