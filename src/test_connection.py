import os
from dotenv import load_dotenv
from azure_io import make_engine

load_dotenv()
engine = make_engine(
    os.getenv("AZURE_SQL_SERVER"),
    os.getenv("AZURE_SQL_DATABASE"),
    os.getenv("AZURE_SQL_USERNAME"),
    os.getenv("AZURE_SQL_PASSWORD"),
    driver=os.getenv("AZURE_SQL_DRIVER", "ODBC Driver 18 for SQL Server"),
)

with engine.connect() as conn:
    rows = conn.exec_driver_sql("SELECT TOP (1) name FROM sys.tables").fetchall()
    print("Connected! Sample:", rows)
