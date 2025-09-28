# src/azure_io.py
import pandas as pd
from sqlalchemy.engine import URL
import sqlalchemy as sa
from sqlalchemy import text

def make_engine(
    server: str,
    database: str,
    username: str,
    password: str,
    driver: str = "ODBC Driver 18 for SQL Server",
    encrypt: str = "yes",
    trust_server_certificate: str = "yes",  # set "no" in prod
):
    """
    Minimal, known-good builder. Do NOT append ':1433'.
    """
    connection_url = URL.create(
        "mssql+pyodbc",
        username=username,
        password=password,  # raw password allowed (#, @, etc.)
        host=server,        # e.g. 'inventoryopt-sql.database.windows.net'
        database=database,  # e.g. 'InventoryOptDB'
        query={
            "driver": driver,                     # must match pyodbc.drivers()
            "Encrypt": encrypt,                   # 'yes' for Driver 18
            "TrustServerCertificate": trust_server_certificate,  # 'yes' for local dev
        },
    )
    return sa.create_engine(connection_url, fast_executemany=True)

def load_sql_tables(engine):
    items = pd.read_sql("SELECT * FROM items", engine)
    inv = pd.read_sql("SELECT * FROM inventory", engine)
    fc = pd.read_sql("SELECT * FROM forecast_weekly", engine, parse_dates=["week_start"])
    inbound = pd.read_sql("SELECT * FROM inbound_pos", engine, parse_dates=["arrival_week_start"])
    return items, inv, fc, inbound

def write_decisions_to_sql(df: pd.DataFrame, engine, if_exists: str = "replace"):
    df.to_sql("decisions", engine, if_exists=if_exists, index=False)

# NEW: write one row of aggregated run metrics (upsert by run_id)
def write_run_metrics(engine, run_id: str, status: str, sku_count: int,
                      total_orders: float, total_backorders: float,
                      stockout_weeks: int, notes: str = None):
    """
    Upserts into dbo.run_metrics keyed by run_id.
    Assumes table created:
      CREATE TABLE dbo.run_metrics (
        run_id UNIQUEIDENTIFIER PRIMARY KEY,
        started_at DATETIME2 NOT NULL,
        finished_at DATETIME2 NULL,
        status NVARCHAR(20) NOT NULL,
        sku_count INT NULL,
        total_orders FLOAT NULL,
        total_backorders FLOAT NULL,
        stockout_weeks INT NULL,
        notes NVARCHAR(400) NULL
      );
    """
    with engine.begin() as conn:
        conn.execute(text("""
            MERGE dbo.run_metrics AS t
            USING (SELECT CAST(:rid AS UNIQUEIDENTIFIER) AS run_id) AS s
            ON t.run_id = s.run_id
            WHEN MATCHED THEN UPDATE SET
                finished_at      = SYSUTCDATETIME(),
                status           = :status,
                sku_count        = :sku_count,
                total_orders     = :total_orders,
                total_backorders = :total_backorders,
                stockout_weeks   = :stockout_weeks,
                notes            = :notes
            WHEN NOT MATCHED THEN INSERT
                (run_id, started_at, finished_at, status, sku_count, total_orders, total_backorders, stockout_weeks, notes)
            VALUES
                (CAST(:rid AS UNIQUEIDENTIFIER), SYSUTCDATETIME(), SYSUTCDATETIME(),
                 :status, :sku_count, :total_orders, :total_backorders, :stockout_weeks, :notes);
        """), {
            "rid": run_id,
            "status": status,
            "sku_count": sku_count,
            "total_orders": total_orders,
            "total_backorders": total_backorders,
            "stockout_weeks": stockout_weeks,
            "notes": notes or "",
        })
