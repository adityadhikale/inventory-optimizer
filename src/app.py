import streamlit as st
import pandas as pd
import numpy as np
import altair as alt
import io
from datetime import datetime

# ---------------------
# Simulated / sample data
# ---------------------
@st.cache_data
def load_data():
    np.random.seed(42)
    dates = pd.date_range("2023-01-01", periods=30, freq="W")
    skus = ["A100", "B200", "C300"]
    regions = ["North", "South"]

    records = []
    for sku in skus:
        for reg in regions:
            demand = np.random.poisson(lam=20, size=len(dates))
            inv = np.maximum(50 + np.random.randint(-5, 5) - demand.cumsum(), 0)
            back = np.maximum(demand.cumsum() - 50, 0)
            for i, d in enumerate(dates):
                records.append({
                    "sku": sku,
                    "region": reg,
                    "week_start": d,
                    "demand": int(demand[i]),
                    "ending_inventory": int(inv[i]),
                    "backorders": int(back[i])
                })
    return pd.DataFrame(records)

df = load_data()

# ---------------------
# Streamlit App Layout
# ---------------------
st.set_page_config(page_title="Supply Chain Scenario Dashboard", layout="wide")
st.title("📦 Supply Chain Scenario Dashboard")

# Sidebar controls
with st.sidebar:
    st.header("Filters")
    sku_sel = st.selectbox("SKU", sorted(df["sku"].unique()))
    reg_sel = st.selectbox("Region", sorted(df["region"].unique()))
    run_choice = st.radio("Simulation Run", ["Baseline", "Scenario 1", "Scenario 2"])
    st.markdown("---")
    st.write("Download options at bottom of charts.")

# ---------------------
# Filtered data
# ---------------------
ts = df[(df["sku"] == sku_sel) & (df["region"] == reg_sel)].copy()

if run_choice == "Scenario 1":
    ts["demand"] = (ts["demand"] * 1.1).astype(int)
elif run_choice == "Scenario 2":
    ts["ending_inventory"] = (ts["ending_inventory"] * 1.2).astype(int)

# ---------------------
# Charts
# ---------------------
c1, c2 = st.columns(2)

with c1:
    # Demand & Inventory over time
    base = alt.Chart(ts).encode(x="week_start:T")
    bar = base.mark_bar(color="lightblue").encode(y="demand:Q")
    line = base.mark_line(color="orange").encode(y="ending_inventory:Q")
    st.altair_chart(bar + line, use_container_width=True)

with c2:
    # Demand, Inventory, Backorders lines
    ts_melted = ts.melt(
        id_vars=["week_start"],
        value_vars=["demand", "ending_inventory", "backorders"],
        var_name="metric",
        value_name="value"
    )
    ts_melted["value"] = pd.to_numeric(ts_melted["value"], errors="coerce")

    lines = alt.Chart(ts_melted).mark_line(point=True).encode(
        x="week_start:T",
        y=alt.Y("value:Q", title="Qty"),
        color="metric:N",
        tooltip=["week_start", "value", "metric"]
    ).properties(height=220)

    st.altair_chart(lines, use_container_width=True)

# ---------------------
# Export buttons
# ---------------------
st.subheader("⬇️ Export Data")

csv = ts.to_csv(index=False).encode("utf-8")
st.download_button(
    "Download CSV",
    csv,
    file_name=f"{sku_sel}_{run_choice}.csv",
    mime="text/csv",
    use_container_width=True
)

xbuf = io.BytesIO()
with pd.ExcelWriter(xbuf, engine="xlsxwriter") as writer:
    ts.to_excel(writer, index=False, sheet_name="time_series")
st.download_button(
    "Download Excel",
    xbuf.getvalue(),
    file_name=f"{sku_sel}_{run_choice}.xlsx",
    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    use_container_width=True
)
