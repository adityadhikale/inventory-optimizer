# 📦 Inventory Optimization Tool

Inventory Optimization Tool is a software-only system designed to optimize inventory decisions for multiple SKUs and weeks. It reads item, inventory, and forecast data from Azure SQL, calculates optimal order quantities using Google OR-Tools, writes results and run history back to SQL for dashboards, and provides an interactive Streamlit UI for running “what-if” scenarios and exploring outputs. The tool includes caching for fast scenario analysis and supports run notes, scenario selection, and full audit trail. Features include end-to-end data ingestion, optimization, storage, and visualization, a Streamlit dashboard with charts, KPI tables, CSV/Excel export, and Azure SQL backend with reusable SQL views. Users can execute new runs with custom parameters, explore recent runs and KPIs by SKU, visualize demand, inventory, backorders, and orders, and export results.  

## 🚀 Quick Start

1. **Setup Environment**
   - Create a Python virtual environment:  
     `python -m venv .venv`
   - Activate:  
     `.\.venv\Scripts\Activate.ps1` (Windows PowerShell) or `source .venv/bin/activate` (macOS/Linux)  
   - Install dependencies:  
     `pip install -r requirements.txt`
   - Create a `.env` file with your Azure SQL credentials:  
     ```
     AZURE_SQL_SERVER=your-server.database.windows.net
     AZURE_SQL_DATABASE=InventoryOptDB
     AZURE_SQL_USERNAME=your_user
     AZURE_SQL_PASSWORD=your_password
     AZURE_SQL_DRIVER=ODBC Driver 18 for SQL Server
     ```

2. **Run Optimizer (CLI)**
   - Default run: `python src/main_azure.py`  
   - What-if run: `python src/main_azure.py --sku SKU002 --horizon 12 --notes "what-if 12w"`  
   - Scenario run: `python src/main_azure.py --scenario 3 --notes "SmoothOrders"`  

3. **Launch Streamlit UI**
   - `streamlit run src/app.py`  
   - Features:  
     - ✅ Execute new runs  
     - 📊 Explore recent runs and KPIs  
     - 📈 Visualize demand, inventory, backorders, and orders  
     - 💾 Export results to CSV or Excel  

## 🗂 Project Structure

inventory-optimizer/
  src/
    app.py             # Streamlit UI
    main_azure.py      # CLI entrypoint for optimization
    optimizer.py       # OR-Tools optimization model
    io_utils.py        # SQL helpers and converters
    azure_io.py        # Database engine/connection setup
    export_latest.py   # Data export utilities
    data_checks.py     # Validation and sanity checks
  requirements.txt
  README.md
  .env.example


## 🛠 SQL Views Used
- `w_kpi_latest` — KPIs for the latest run  
- `vw_supply_demand_latest` — snapshot of supply vs demand  
- `vw_inbound_pos_std` — normalized inbound arrivals per week  

## 🐳 Docker Usage
- Build & run container:  
- Dockerfile example:



## 🧪 Development & Testing
- Format code: `black .`  
- Lint: `ruff check .`  
- Run tests: `pytest tests/`  

## 🔒 Security
- Do not commit `.env` or credentials  
- Use least-privileged DB users  
- Store secrets in Azure Key Vault for production  

## 📜 License
MIT License  

## 🌟 Next Steps
- Schedule automated runs (Azure Functions / Batch)  
- Extend optimizer with lead times, service levels, and constraints  
- Add unit tests for `optimizer.py` and `io_utils.py`  
- Full containerization with CI/CD  

Built with **Python**, **OR-Tools**, **Streamlit**, and **Azure SQL**.
