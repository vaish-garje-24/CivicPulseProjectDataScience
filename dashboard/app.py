"""CivicPulse operations dashboard (Streamlit).

Run:  streamlit run dashboard/app.py
Every number comes from metrics/measures.py, so it matches the regulator
return and the findings report exactly.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import duckdb  # noqa: E402
import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from metrics import measures  # noqa: E402
from pipeline import settings  # noqa: E402

st.set_page_config(page_title="CivicPulse · Service Analytics", layout="wide")


@st.cache_resource
def connection():
    if not settings.DB_PATH.exists():
        st.error("No warehouse yet. Run `python -m pipeline.cli rebuild` first.")
        st.stop()
    return duckdb.connect(str(settings.DB_PATH), read_only=True)


con = connection()
cats = con.execute("SELECT category_code, category_name FROM dim_category ORDER BY 2").df()
zones = con.execute("SELECT zone_code, zone_name FROM dim_zone ORDER BY 2").df()
first, last = con.execute("SELECT min(received_date), max(received_date) FROM fact_complaint").fetchall()[0]
cat_name = dict(zip(cats.category_code, cats.category_name))
zone_name = dict(zip(zones.zone_code, zones.zone_name))

# ---------- filters ----------
st.sidebar.header("Filters")
period = st.sidebar.date_input("Date received", (first, last), min_value=first, max_value=last)
start, end = (period if isinstance(period, (tuple, list)) and len(period) == 2 else (first, last))
sel_cats = st.sidebar.multiselect("Category", list(cat_name), format_func=cat_name.get)
sel_zones = st.sidebar.multiselect("Area (zone)", list(zone_name), format_func=zone_name.get)
st.sidebar.caption("Empty filter = all. Time to close uses each category's own clock "
                   "(24h or working hours).")
args = dict(start=start, end=end, categories=sel_cats or None, zones=sel_zones or None)

st.title("CivicPulse · Service Analytics")
st.caption(f"Kshipra Jal Seva · received {start:%d %b %Y} to {end:%d %b %Y}")

# ---------- headline measures, both ways ----------
def kpis(view: str, label: str):
    s = measures.summary(con, view, **args)
    c = st.columns(6)
    c[0].markdown(f"**{label}**")
    c[1].metric("Volume", f"{int(s['volume']):,}")
    c[2].metric("Median hrs to close", "–" if pd.isna(s["median_hours_to_close"]) else f"{s['median_hours_to_close']:.1f}")
    c[3].metric("90th pct hrs", "–" if pd.isna(s["p90_hours_to_close"]) else f"{s['p90_hours_to_close']:.1f}")
    c[4].metric("Closed within time allowed",
                "–" if pd.isna(s["share_closed_within_allowed"]) else f"{s['share_closed_within_allowed']:.1%}")
    c[5].metric("Open backlog (at end)", f"{int(s['open_backlog']):,}")

kpis("complaint", "Counted as complaints")
kpis("incident", "Counted as incidents")
st.caption("A burst main is one incident but many complaints, so every measure is shown both ways.")

# ---------- ranked table ----------
st.subheader("Zones ranked: worst first")
view = st.radio("Count by", ["complaint", "incident"], horizontal=True, key="rank_view")
rank = measures.zone_ranking(con, view, **args)
rank_show = rank.rename(columns={
    "rank": "Rank", "zone_name": "Zone", "volume": "Volume",
    "median_hours_to_close": "Median hrs", "p90_hours_to_close": "90th pct hrs",
    "share_closed_within_allowed": "Within time allowed", "open_backlog": "Open backlog",
}).drop(columns=["zone_code"])
st.dataframe(
    rank_show.style.format({"Median hrs": "{:.1f}", "90th pct hrs": "{:.1f}", "Within time allowed": "{:.1%}"}),
    hide_index=True, use_container_width=True)

# ---------- trends ----------
st.subheader("Trends")
trend_c = measures.daily_trend(con, "complaint", **args).set_index("received_date")
trend_i = measures.daily_trend(con, "incident", **args).set_index("received_date")
left, right = st.columns(2)
with left:
    st.markdown("**Received per day**")
    st.line_chart(pd.DataFrame({"Complaints": trend_c["volume"], "Incidents": trend_i["volume"]}))
with right:
    st.markdown("**Share closed within time allowed (7-day average)**")
    st.line_chart(pd.DataFrame({
        "Complaints": trend_c["share_closed_within_allowed"].rolling(7, min_periods=1).mean(),
        "Incidents": trend_i["share_closed_within_allowed"].rolling(7, min_periods=1).mean(),
    }))

with st.expander("How each measure is defined"):
    for name, (_, text) in measures.MEASURES.items():
        st.markdown(f"- **{name}**: {text}")
    st.markdown(f"- **open_backlog**: {measures.BACKLOG_DEFINITION}")

with st.expander("Data quality: rows set aside"):
    st.dataframe(con.execute(
        "SELECT r.reason_code, c.meaning, count(*) AS rows FROM rejects r "
        "JOIN reason_codes c USING (reason_code) GROUP BY ALL ORDER BY rows DESC").df(),
        hide_index=True, use_container_width=True)
    st.dataframe(con.execute(
        "SELECT source_file, status, rows_read, rows_loaded, rows_set_aside FROM run_log "
        "WHERE status IN ('loaded','reloaded') ORDER BY source_file").df(),
        hide_index=True, use_container_width=True)
