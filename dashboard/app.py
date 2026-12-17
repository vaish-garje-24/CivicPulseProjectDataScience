"""CivicPulse operations dashboard (Streamlit).

Run:  streamlit run dashboard/app.py
Every number comes from metrics/measures.py, so it matches the regulator
return, the review queries and the findings report exactly.
"""
from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import altair as alt  # noqa: E402
import duckdb  # noqa: E402
import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from dashboard import theme as T  # noqa: E402
from metrics import measures  # noqa: E402
from pipeline import settings  # noqa: E402

st.set_page_config(page_title="CivicPulse · Service Analytics", page_icon="◆", layout="wide",
                   initial_sidebar_state="collapsed")
st.markdown(T.CSS, unsafe_allow_html=True)


# ---------------------------------------------------------------- data access
@st.cache_resource(show_spinner="Building the sample warehouse (first visit only)…")
def sample_warehouse() -> Path:
    """The client's files never leave the laptop (Annexure A.3), so the public
    deployment builds a warehouse from SYNTHETIC files in the client's layout."""
    import tempfile

    from pipeline import build, generate_dummy, ingest
    work = Path(tempfile.mkdtemp(prefix="civicpulse_"))
    raw, db = work / "raw", work / "civicpulse.duckdb"
    generate_dummy.generate(raw)
    c = ingest.connect(db, raw)
    ingest.load_all(c, raw)
    build.build(c)
    c.close()
    return work


@st.cache_resource
def connection():
    if settings.DB_PATH.exists():
        return duckdb.connect(str(settings.DB_PATH), read_only=True), settings.RAW_DIR
    work = sample_warehouse()
    return duckdb.connect(str(work / "civicpulse.duckdb"), read_only=True), work / "raw"


base_con, raw_dir = connection()
# One DuckDB connection is shared across sessions; each script run gets its own
# cursor, because a DuckDB connection must not be used by two threads at once.
con = base_con.cursor()
cats = con.execute("SELECT category_code, category_name, hours_allowed, clock FROM dim_category WHERE in_measures").df()
# Zone 7 was split into 7A and 7B in April 2026; measures report the combined zone group.
zones = con.execute("SELECT DISTINCT zone_group FROM dim_zone").df()
zones["n"] = pd.to_numeric(zones.zone_group.str.extract(r"(\d+)")[0], errors="coerce").fillna(99)
first, last = con.execute("SELECT min(received_date), max(received_date) FROM fact_complaint").fetchall()[0]
CAT = dict(zip(cats.category_code, cats.category_name))
ZONE = {z: z for z in zones.sort_values(["n", "zone_group"]).zone_group}
CLOCK = {"24X7": "24-hour clock", "WORKING": "Working hours (Mon–Sat 10:00–17:30)"}
VIEW_KEY = {"Complaints": "complaint", "Incidents": "incident"}
is_dummy = (raw_dir / ".dummy").exists()


def fmt_hours(x) -> str:
    return "–" if pd.isna(x) else f"{x:,.1f}"


def fmt_pct(x) -> str:
    return "–" if pd.isna(x) else f"{x:.1%}"


def card_title(title: str, sub: str = "") -> None:
    st.markdown(f'<div class="cp-card-title">{title}</div><div class="cp-card-sub">{sub or "&nbsp;"}</div>',
                unsafe_allow_html=True)


def zone_rank(*a, **k) -> pd.DataFrame:
    t = measures.zone_ranking(con, *a, **k)
    return t.assign(zone_name=t["zone_group"])


def show(chart, height=260):
    st.altair_chart(T.style(chart, height), width="stretch", theme=None)


# ---------------------------------------------------------------- header
tags = ['<span class="cp-tag">Release v1.0.0</span>',
        f'<span class="cp-tag">{len(ZONE)} zones · {len(CAT)} complaint types</span>']
if is_dummy:
    tags.insert(0, '<span class="cp-tag warn"><span class="cp-dot" style="background:#e0a100"></span>'
                   'Sample data · client figures shown offline only</span>')
st.markdown(f"""
<div class="cp-head">
  <div>
    <div class="cp-eyebrow">Kshipra Jal Seva Limited · Customer Services</div>
    <div class="cp-title">Complaint Service Performance</div>
    <div class="cp-sub">How quickly complaints are resolved, where, and against which standard.</div>
  </div>
  <div class="cp-tags">{''.join(tags)}</div>
</div>""", unsafe_allow_html=True)

# ---------------------------------------------------------------- filters (one row)
f1, f2, f3, f4 = st.columns([1.25, 1.5, 1.5, 1.0], gap="medium")
with f1:
    period = st.date_input("Date received", (first, last), min_value=first, max_value=last, format="DD/MM/YYYY")
with f2:
    sel_cats = st.multiselect("Complaint type", sorted(CAT, key=CAT.get), format_func=CAT.get, placeholder="All types")
with f3:
    sel_zones = st.multiselect("Zone", list(ZONE), format_func=ZONE.get, placeholder="All zones")
with f4:
    view_label = st.segmented_control("Count as", list(VIEW_KEY), default="Complaints") or "Complaints"
start, end = period if isinstance(period, (tuple, list)) and len(period) == 2 else (first, last)
view = VIEW_KEY[view_label]
view_color = T.SERIES[view_label]
args = dict(start=start, end=end, categories=sel_cats or None, zones=sel_zones or None)

# ---------------------------------------------------------------- KPI tiles (both ways)
sc = measures.summary(con, "complaint", **args)
si = measures.summary(con, "incident", **args)
tiles = [
    ("Received", f"{int(sc['registered']):,}", "", f"{int(si['registered']):,}"),
    ("Median time to resolve", fmt_hours(sc["median_hours_to_resolve"]), "h", fmt_hours(si["median_hours_to_resolve"]) + " h"),
    ("90th percentile to resolve", fmt_hours(sc["p90_hours_to_resolve"]), "h", fmt_hours(si["p90_hours_to_resolve"]) + " h"),
    ("Resolved within time allowed", fmt_pct(sc["share_within_allowed"]), "", fmt_pct(si["share_within_allowed"])),
    (f"Open at {end:%d %b %Y}", f"{int(sc['open_backlog']):,}", "", f"{int(si['open_backlog']):,}"),
]
st.markdown('<div class="cp-kpis">' + "".join(
    f'<div class="cp-kpi"><div class="cp-kpi-label">{label}</div>'
    f'<div class="cp-kpi-value">{value}<span class="cp-kpi-unit">{unit}</span></div>'
    f'<div class="cp-kpi-alt">As incidents&nbsp; <b>{alt_value}</b></div></div>'
    for label, value, unit, alt_value in tiles) + "</div>", unsafe_allow_html=True)


# ---------------------------------------------------------------- chart builders
def weekly_long(metric: str) -> pd.DataFrame:
    frames = []
    for label, key in VIEW_KEY.items():
        w = measures.weekly_trend(con, key, **args)
        w = w[~w["partial_week"]]
        frames.append(pd.DataFrame({"week": w["received_week"], "series": label, "value": w[metric]}))
    return pd.concat(frames, ignore_index=True)


def trend_chart(df: pd.DataFrame, axis_fmt: str, tip_fmt: str) -> alt.LayerChart:
    """Two smooth lines with a crosshair and one tooltip for both series."""
    color = alt.Color("series:N", scale=alt.Scale(domain=list(T.SERIES), range=list(T.SERIES.values())))
    x = alt.X("week:T", title=None, axis=alt.Axis(format="%b %y", tickCount="month", labelAngle=0))
    hover = alt.selection_point(nearest=True, on="pointerover", fields=["week"], empty=False, clear="pointerout")
    base = alt.Chart(df).encode(x=x)
    lines = base.mark_line(strokeWidth=2, interpolate="monotone").encode(
        y=alt.Y("value:Q", title=None, axis=alt.Axis(format=axis_fmt, tickCount=5)), color=color)
    dots = base.mark_circle(size=70, stroke="white", strokeWidth=2, opacity=1).encode(
        y="value:Q", color=color).transform_filter(hover)
    wide = df.pivot(index="week", columns="series", values="value").reset_index()
    rule = alt.Chart(wide).mark_rule(color=T.FAINT, strokeWidth=1).encode(
        x="week:T",
        opacity=alt.condition(hover, alt.value(0.9), alt.value(0)),
        tooltip=[alt.Tooltip("week:T", title="Week of", format="%d %b %Y")]
        + [alt.Tooltip(f"{s}:Q", format=tip_fmt) for s in T.SERIES if s in wide],
    ).add_params(hover)
    return alt.layer(lines, rule, dots)


def hbar(df, y, x, color, x_fmt, sort_desc=True, label_fmt=None, ref=None):
    order = df.sort_values(x, ascending=not sort_desc)[y].tolist()
    base = alt.Chart(df).encode(y=alt.Y(f"{y}:N", sort=order, title=None, axis=alt.Axis(labelLimit=170, minExtent=112)))
    bars = base.mark_bar(cornerRadiusEnd=4, height=14, color=color).encode(
        x=alt.X(f"{x}:Q", title=None, axis=alt.Axis(format=x_fmt, tickCount=4),
                scale=alt.Scale(domain=[0, float(df[x].max()) * 1.18], nice=False)),
        tooltip=[alt.Tooltip(f"{y}:N", title=""), alt.Tooltip(f"{x}:Q", format=label_fmt or x_fmt, title="Value")])
    text = base.mark_text(align="left", dx=6, fontSize=11.5, color=T.INK, fontWeight=500).encode(
        x=f"{x}:Q", text=alt.Text(f"{x}:Q", format=label_fmt or x_fmt), tooltip=alt.value(None))
    layers = [bars, text]
    if ref is not None:
        layers.append(alt.Chart(pd.DataFrame({"v": [ref]})).mark_rule(
            color=T.MUTED, strokeDash=[4, 4], strokeWidth=1).encode(x="v:Q"))
    return alt.layer(*layers)


# ---------------------------------------------------------------- tabs
tab_over, tab_monday, tab_zone, tab_leak, tab_quality, tab_defs = st.tabs(
    ["Overview", "Monday review", "Zones", "Leak repairs", "Data quality", "Definitions"])

with tab_over:
    c1, c2 = st.columns([1.75, 1], gap="medium")
    with c1, st.container(border=True, key="card_1"):
        card_title("Complaints received each week", "A burst main is one incident but many complaints")
        show(trend_chart(weekly_long("registered"), ",.0f", ",.0f"), 270)
    with c2, st.container(border=True, key="card_2"):
        by_cat = measures.measure_table(con, view, start, end, ["category_code"], sel_cats or None, sel_zones or None)
        by_cat["Type"] = by_cat["category_code"].map(CAT)
        card_title(f"{view_label} by type", "Received in the selected period")
        show(hbar(by_cat, "Type", "registered", view_color, ",.0f"), 270)

    c3, c4 = st.columns([1.75, 1], gap="medium")
    with c3, st.container(border=True, key="card_3"):
        card_title("Share resolved within time allowed, by week", "Each type is measured on its own clock: 24 hours or working hours")
        show(trend_chart(weekly_long("share_within_allowed"), ".0%", ".1%"), 270)
    with c4, st.container(border=True, key="card_4"):
        card_title("Share within time allowed, by type", f"{view_label} · dashed line is the overall share")
        overall = (sc if view == "complaint" else si)["share_within_allowed"]
        show(hbar(by_cat.dropna(subset=["share_within_allowed"]), "Type", "share_within_allowed",
                  view_color, ".0%", sort_desc=False, label_fmt=".0%", ref=overall), 270)

with tab_monday:
    # BRD 9 weekly status, R14/R26 backlog trend, R20 overdue list, R22/R23 the filed return.
    week_start = end - timedelta(days=end.weekday())
    m1, m2 = st.columns([1.15, 1], gap="medium")
    with m1, st.container(border=True, key="card_m1"):
        card_title(f"Weekly status, week of {week_start:%d %b %Y}", "The Monday report, by zone · complaints view")
        ws = measures.weekly_status(con, week_start, zones=sel_zones or None)
        ws["Zone"] = ws["zone_group"].map(ZONE).fillna(ws["zone_group"])
        st.dataframe(ws[["Zone", "brought_forward", "registered", "resolved", "pending", "pending_beyond_allowed"]],
                     hide_index=True, width="stretch", height=35 * (len(ws) + 1) + 3, column_config={
                         "brought_forward": st.column_config.NumberColumn("Brought forward", format="%d"),
                         "registered": st.column_config.NumberColumn("Registered", format="%d"),
                         "resolved": st.column_config.NumberColumn("Resolved", format="%d"),
                         "pending": st.column_config.NumberColumn("Pending", format="%d"),
                         "pending_beyond_allowed": st.column_config.NumberColumn("Beyond time allowed", format="%d")})
    with m2, st.container(border=True, key="card_m2"):
        card_title("Open backlog at the end of each day", "Complaints still open · selected types and zones")
        bt = measures.backlog_trend(con, start, end, sel_cats or None, sel_zones or None)
        show(alt.Chart(bt).mark_area(line={"color": view_color}, color=view_color, opacity=0.18).encode(
            x=alt.X("date:T", title=None, axis=alt.Axis(format="%b %y", tickCount="month", labelAngle=0)),
            y=alt.Y("open_end_of_day:Q", title=None),
            tooltip=[alt.Tooltip("date:T", format="%d %b %Y", title="Day"),
                     alt.Tooltip("open_end_of_day:Q", title="Open", format=","),
                     alt.Tooltip("oldest_open_days:Q", title="Oldest open, days")]), 300)

    with st.container(border=True, key="card_m3"):
        as_of = datetime.combine(end + timedelta(days=1), datetime.min.time())
        od = measures.overdue_list(con, as_of, sel_cats or None, sel_zones or None)
        card_title(f"Overdue at {end:%d %b %Y}: {len(od):,} complaints",
                   "Open and past their time allowed · oldest first · for zone engineers")
        if not od.empty:
            od = od.assign(Type=od["category_code"].map(CAT), Zone=od["zone_group"].map(ZONE).fillna(od["zone_group"]))
            st.dataframe(od[["complaint_id", "Zone", "Type", "locality", "received_at", "hours_over"]].head(500),
                         hide_index=True, width="stretch", height=320, column_config={
                             "complaint_id": "Reference", "locality": "Locality",
                             "received_at": st.column_config.DatetimeColumn("Received", format="DD MMM YYYY HH:mm"),
                             "hours_over": st.column_config.NumberColumn("Hours over", format="%.0f")})

    with st.container(border=True, key="card_m4"):
        filed = con.execute("SELECT DISTINCT year_month FROM regulator_return ORDER BY 1 DESC").df()["year_month"].tolist()
        if filed:
            r1, r2 = st.columns([1, 3])
            with r1:
                ym = st.selectbox("Return for", filed, key="return_month")
            card_title(f"Regulator return, {ym}", "As filed and frozen: later months never change it (R23) · whole numbers (rule 8)")
            ret = con.execute("SELECT item, registered, resolved_within_time, resolved_late, pending_month_end, pct_within_time "
                              "FROM regulator_return WHERE year_month = ? AND cut = 'type' ORDER BY item = 'TOTAL', item", [ym]).df()
            ret["item"] = ret["item"].map(lambda c: CAT.get(c, c.capitalize()))
            st.dataframe(ret, hide_index=True, width="stretch", column_config={
                "item": "Complaint type", "registered": st.column_config.NumberColumn("Registered", format="%d"),
                "resolved_within_time": st.column_config.NumberColumn("Resolved within time", format="%d"),
                "resolved_late": st.column_config.NumberColumn("Resolved late", format="%d"),
                "pending_month_end": st.column_config.NumberColumn("Pending at month end", format="%d"),
                "pct_within_time": st.column_config.NumberColumn("% within time", format="%d%%")})

with tab_zone:
    rank = zone_rank(view, **args)
    z1, z2 = st.columns([1, 1.15], gap="medium")
    with z1, st.container(border=True, key="card_5"):
        overall = (sc if view == "complaint" else si)["share_within_allowed"]
        card_title("Resolved within time allowed, by zone", f"{view_label} · worst first · dashed line is the overall share")
        show(hbar(rank.dropna(subset=["share_within_allowed"]), "zone_name", "share_within_allowed",
                  view_color, ".0%", sort_desc=False, label_fmt=".1%", ref=overall), 330)
    with z2, st.container(border=True, key="card_6"):
        card_title("Zone ranking", f"{view_label} · ranked by share within time allowed, then slowest 90th percentile")
        table = rank.assign(share=rank["share_within_allowed"] * 100)[
            ["rank", "zone_name", "registered", "median_hours_to_resolve", "p90_hours_to_resolve", "share", "open_backlog"]]
        st.dataframe(table, hide_index=True, width="stretch", height=35 * (len(table) + 1) + 3, column_config={
            "rank": st.column_config.NumberColumn("#", width="small"),
            "zone_name": st.column_config.TextColumn("Zone"),
            "registered": st.column_config.NumberColumn("Received", format="%d"),
            "median_hours_to_resolve": st.column_config.NumberColumn("Median h", format="%.1f"),
            "p90_hours_to_resolve": st.column_config.NumberColumn("90th pct h", format="%.1f"),
            "share": st.column_config.ProgressColumn("Within allowed", format="%.1f%%", min_value=0, max_value=100),
            "open_backlog": st.column_config.NumberColumn("Open", format="%d"),
        })

    with st.container(border=True, key="card_7"):
        card_title("Zone × complaint type", f"{view_label} · share resolved within time allowed · darker is better")
        grid = measures.measure_table(con, view, start, end, ["zone_group", "category_code"],
                                      sel_cats or None, sel_zones or None).dropna(subset=["share_within_allowed"])
        grid["Zone"] = grid["zone_group"].map(ZONE)
        grid["Type"] = grid["category_code"].map(CAT)
        base = alt.Chart(grid).encode(
            x=alt.X("Type:N", title=None, axis=alt.Axis(labelAngle=0, labelLimit=110, orient="top")),
            y=alt.Y("Zone:N", title=None, sort=rank["zone_name"].tolist(), axis=alt.Axis(minExtent=104)))
        heat = base.mark_rect(cornerRadius=4, stroke="white", strokeWidth=3).encode(
            color=alt.Color("share_within_allowed:Q", title=None,
                            scale=alt.Scale(range=T.BLUE_RAMP, domain=[0.3, 1], clamp=True),
                            legend=alt.Legend(format=".0%", orient="right", gradientLength=180, direction="vertical")),
            tooltip=["Zone:N", "Type:N", alt.Tooltip("share_within_allowed:Q", title="Within allowed", format=".1%"),
                     alt.Tooltip("registered:Q", title="Received", format=",")])
        labels = base.mark_text(fontSize=11, fontWeight=500).encode(
            text=alt.Text("share_within_allowed:Q", format=".0%"),
            color=alt.condition("datum.share_within_allowed > 0.72", alt.value("white"), alt.value(T.INK)),
            tooltip=alt.value(None))
        show(alt.layer(heat, labels), 340)

with tab_leak:
    leak_args = dict(start=start, end=end, categories=["LEAKAGE"], zones=sel_zones or None)
    allowed = float(cats.set_index("category_code").loc["LEAKAGE", "hours_allowed"])
    leak_clock = cats.set_index("category_code").loc["LEAKAGE", "clock"]
    std_label = f"{allowed:.0f}-hour" if leak_clock == "24X7" else f"{allowed:.0f}-working-hour"
    lr = zone_rank(view, **leak_args).dropna(subset=["share_within_allowed"])
    lo = measures.summary(con, view, **leak_args)
    other_view = "incident" if view == "complaint" else "complaint"
    lr_other = zone_rank(other_view, **leak_args)
    if len(lr) >= 2:
        w1, w2 = lr.iloc[0], lr.iloc[1]
        same = set(lr_other["zone_name"].head(2)) == {w1.zone_name, w2.zone_name}
        st.markdown(f"""
        <div class="cp-answer">
          <div class="cp-answer-q">Which zones repair leaks late?</div>
          <div class="cp-answer-a">{w1.zone_name} and {w2.zone_name}. Only {w1.share_within_allowed:.0%} and
            {w2.share_within_allowed:.0%} of their leaks are resolved within the {std_label} standard,
            against {lo['share_within_allowed']:.0%} across all zones.</div>
          <div class="cp-answer-n">90% of leaks in {w1.zone_name} close within {w1.p90_hours_to_resolve:.0f} hours
            (all zones: {lo['p90_hours_to_resolve']:.0f} h). {"The same two zones rank worst when counted as "
            + ("incidents" if view == "complaint" else "complaints") + "." if same else
            "Counted the other way, the ranking differs: see the Zones tab."}
            Based on {int(lo['registered']):,} leak {view_label.lower()} received {start:%d %b %Y} – {end:%d %b %Y}.</div>
        </div>""", unsafe_allow_html=True)

    l1, l2 = st.columns([1.15, 1], gap="medium")
    with l1, st.container(border=True, key="card_8"):
        card_title("Leak repair time by zone", f"Median to 90th percentile, in hours · dashed line is the {std_label} standard")
        d = lr.melt(id_vars=["zone_name"], value_vars=["median_hours_to_resolve", "p90_hours_to_resolve"],
                    var_name="m", value_name="hours")
        d["Measure"] = d["m"].map({"median_hours_to_resolve": "Median", "p90_hours_to_resolve": "90th percentile"})
        order = lr.sort_values("p90_hours_to_resolve", ascending=False)["zone_name"].tolist()
        y = alt.Y("zone_name:N", sort=order, title=None, axis=alt.Axis(minExtent=104))
        span = alt.Chart(lr).mark_rule(strokeWidth=3, color="#cfe0f7").encode(
            y=y, x=alt.X("median_hours_to_resolve:Q", title=None, axis=alt.Axis(tickCount=5, labelExpr="datum.value + ' h'")),
            x2="p90_hours_to_resolve:Q")
        pts = alt.Chart(d).mark_circle(size=110, opacity=1, stroke="white", strokeWidth=1.5).encode(
            y=y, x="hours:Q",
            color=alt.Color("Measure:N", scale=alt.Scale(domain=["Median", "90th percentile"],
                                                         range=[T.BLUE_RAMP[4], T.BLUE_RAMP[7]])),
            tooltip=[alt.Tooltip("zone_name:N", title="Zone"), "Measure:N", alt.Tooltip("hours:Q", format=".1f")])
        std = alt.Chart(pd.DataFrame({"v": [allowed]})).mark_rule(color=T.MUTED, strokeDash=[4, 4]).encode(x="v:Q")
        show(alt.layer(span, std, pts), 320)
    with l2, st.container(border=True, key="card_9"):
        card_title("Leaks resolved within standard, by month", "Two slowest zones against all other zones")
        if len(lr) >= 2:
            worst = [lr.iloc[0].zone_group, lr.iloc[1].zone_group]
            rows = []
            for name, zs in [(ZONE[worst[0]], [worst[0]]), (ZONE[worst[1]], [worst[1]]),
                             ("Other zones", [z for z in (sel_zones or ZONE) if z not in worst])]:
                if not zs:
                    continue
                m = measures.measure_table(con, view, start, end, ["year_month"], ["LEAKAGE"], zs)
                rows.append(pd.DataFrame({"month": pd.to_datetime(m["year_month"]), "series": name,
                                          "value": m["share_within_allowed"]}))
            mdf = pd.concat(rows)
            dom = [ZONE[worst[0]], ZONE[worst[1]], "Other zones"]
            chart = alt.Chart(mdf).mark_line(strokeWidth=2, interpolate="monotone", point=alt.OverlayMarkDef(
                size=36, filled=True)).encode(
                x=alt.X("month:T", title=None, axis=alt.Axis(format="%b", tickCount="month", labelAngle=0)),
                y=alt.Y("value:Q", title=None, axis=alt.Axis(format=".0%", tickCount=5), scale=alt.Scale(zero=False)),
                color=alt.Color("series:N", scale=alt.Scale(domain=dom, range=["#6a4ce2", "#00a888", T.FAINT])),
                tooltip=[alt.Tooltip("month:T", format="%B %Y", title="Month"), alt.Tooltip("series:N", title="Zone"),
                         alt.Tooltip("value:Q", format=".1%", title="Within standard")])
            show(chart, 320)

with tab_quality:
    runs = con.execute("SELECT source_file, status, rows_read, rows_loaded, rows_set_aside FROM run_log "
                       "WHERE status IN ('loaded','reloaded') ORDER BY source_file").df()
    read, loaded, aside = runs["rows_read"].sum(), runs["rows_loaded"].sum(), runs["rows_set_aside"].sum()
    balanced = bool((runs["rows_read"] == runs["rows_loaded"] + runs["rows_set_aside"]).all())
    st.markdown('<div class="cp-kpis" style="grid-template-columns:repeat(4,minmax(0,1fr))">' + "".join(
        f'<div class="cp-kpi"><div class="cp-kpi-label">{a}</div><div class="cp-kpi-value">{b}</div>'
        f'<div class="cp-kpi-alt">{c}</div></div>' for a, b, c in [
            ("Rows read", f"{read:,}", f"{len(runs)} monthly files"),
            ("Rows loaded", f"{loaded:,}", "Passed every check"),
            ("Rows set aside", f"{aside:,}", f"{aside / read:.1%} of rows · kept with a reason"),
            ("Files balance", "Yes" if balanced else "No", "Read = loaded + set aside, every file"),
        ]) + "</div>", unsafe_allow_html=True)
    q1, q2 = st.columns([1, 1.2], gap="medium")
    with q1, st.container(border=True, key="card_10"):
        card_title("Why rows were set aside", "Rows are never dropped or silently corrected")
        reasons = con.execute("SELECT r.reason_code, c.meaning, count(*) AS rows FROM rejects r "
                              "JOIN reason_codes c USING (reason_code) GROUP BY ALL").df()
        reasons["Reason"] = reasons["reason_code"].str.replace("_", " ").str.capitalize()
        show(hbar(reasons, "Reason", "rows", "#64748b", ",.0f"), 300)
    with q2, st.container(border=True, key="card_11"):
        card_title("Load log", "One entry per monthly file")
        st.dataframe(runs, hide_index=True, width="stretch", height=310, column_config={
            "source_file": "File", "status": "Status", "rows_read": st.column_config.NumberColumn("Read", format="%d"),
            "rows_loaded": st.column_config.NumberColumn("Loaded", format="%d"),
            "rows_set_aside": st.column_config.NumberColumn("Set aside", format="%d")})

with tab_defs:
    with st.container(border=True, key="card_12"):
        card_title("How each measure is defined", "Defined once in metrics/measures.py and used everywhere")
        rows = "".join(f"<tr><td><b>{n.replace('_', ' ').capitalize()}</b></td><td>{t}</td></tr>"
                       for n, (_, t) in measures.MEASURES.items())
        rows += f"<tr><td><b>Open backlog</b></td><td>{measures.BACKLOG_DEFINITION}</td></tr>"
        st.markdown(f"""<table style="width:100%;border-collapse:collapse;font-size:14px;line-height:1.55">
            {rows.replace('<td>', '<td style="padding:10px 12px;border-top:1px solid #eef0f3;vertical-align:top">')}
            </table>""", unsafe_allow_html=True)
    with st.container(border=True, key="card_13"):
        card_title("Time allowed by complaint type", "From the client's targets file · billing and tanker requests are not measured (BRD 5.2)")
        std = cats.assign(Clock=cats["clock"].map(CLOCK))
        st.dataframe(std[["category_name", "hours_allowed", "Clock"]].sort_values("hours_allowed"), hide_index=True,
                     width="stretch", column_config={
                         "category_name": "Complaint type",
                         "hours_allowed": st.column_config.NumberColumn("Hours allowed", format="%d h")})
        st.caption("Leak repair: 48 hours until 31 March 2026, 24 hours from 1 April 2026, on the 24-hour clock "
                   "(agreed with KJSL, 17 Dec). The clock stops when a complaint is RESOLVED; before April 2026, "
                   "CLOSE_DT minus three days.")

st.markdown('<div class="cp-foot">CivicPulse Phase 1 · Team No 3 · figures reproduce with docs/review_queries.sql</div>',
            unsafe_allow_html=True)
