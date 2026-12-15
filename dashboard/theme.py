"""Visual system for the dashboard: colours, type, cards and chart styling.

Colours follow a validated categorical order (blue, orange) so complaints and
incidents stay distinguishable for colour-blind readers; magnitude uses a
single blue ramp. Text never takes a series colour.
"""
from __future__ import annotations

import altair as alt

INK = "#0f172a"
MUTED = "#64748b"
FAINT = "#94a3b8"
HAIRLINE = "#e6e8ec"
GRID = "#eef0f3"
CANVAS = "#f5f6f8"
CARD = "#ffffff"

COMPLAINTS = "#2370cd"   # categorical slot 1 (blue)
INCIDENTS = "#f47230"    # categorical slot 2 (orange)
SERIES = {"Complaints": COMPLAINTS, "Incidents": INCIDENTS}
BLUE_RAMP = ["#eaf2fd", "#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]
FONT = "Inter, -apple-system, 'Segoe UI', Roboto, sans-serif"

CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');

html, body, .stApp, .stApp *:not([data-testid="stIconMaterial"]):not(.material-symbols-rounded) {{
    font-family: {FONT} !important;
    -webkit-font-smoothing: antialiased;
}}
.stApp {{ background: {CANVAS}; }}
.block-container {{ padding: 2.2rem 3rem 4rem; max-width: 1360px; }}
header[data-testid="stHeader"] {{ background: transparent; height: 0; }}
#MainMenu, footer, [data-testid="stStatusWidget"] {{ visibility: hidden; }}

/* ---------- header ---------- */
.cp-head {{ display: flex; justify-content: space-between; align-items: flex-end;
           gap: 24px; margin-bottom: 1.6rem; }}
.cp-eyebrow {{ font-size: 11.5px; letter-spacing: .14em; text-transform: uppercase;
              color: {MUTED}; font-weight: 600; margin-bottom: 6px; }}
.cp-title {{ font-size: 30px; font-weight: 650; color: {INK}; letter-spacing: -.02em; line-height: 1.15; }}
.cp-sub {{ color: {MUTED}; font-size: 14px; margin-top: 6px; }}
.cp-tags {{ display: flex; gap: 8px; flex-wrap: wrap; justify-content: flex-end; }}
.cp-tag {{ font-size: 12px; font-weight: 500; padding: 5px 11px; border-radius: 999px;
          border: 1px solid {HAIRLINE}; background: {CARD}; color: {MUTED}; white-space: nowrap; }}
.cp-tag.warn {{ border-color: #f3d9a4; background: #fff8eb; color: #8a5a00; }}
.cp-dot {{ display: inline-block; width: 7px; height: 7px; border-radius: 50%;
          margin-right: 6px; vertical-align: 1px; }}

/* ---------- cards (st.container(border=True)) ---------- */
[class*="st-key-card_"] {{
    background: {CARD} !important; border: 1px solid {HAIRLINE} !important; border-radius: 14px !important;
    box-shadow: 0 1px 2px rgba(15, 23, 42, .04); padding: 22px 24px 14px !important;
}}
.cp-card-title {{ font-size: 15px; font-weight: 600; color: {INK}; letter-spacing: -.005em; }}
.cp-card-sub {{ font-size: 12.5px; color: {MUTED}; margin: 2px 0 10px; }}

/* ---------- KPI tiles ---------- */
.cp-kpis {{ display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 14px; margin: 4px 0 22px; }}
.cp-kpi {{ background: {CARD}; border: 1px solid {HAIRLINE}; border-radius: 14px; padding: 18px 20px 16px;
          box-shadow: 0 1px 2px rgba(15, 23, 42, .04); }}
.cp-kpi-label {{ font-size: 12.5px; color: {MUTED}; font-weight: 500; }}
.cp-kpi-value {{ font-size: 30px; font-weight: 650; color: {INK}; letter-spacing: -.02em;
                font-variant-numeric: tabular-nums; margin: 8px 0 10px; line-height: 1; }}
.cp-kpi-unit {{ font-size: 14px; font-weight: 500; color: {MUTED}; margin-left: 3px; letter-spacing: 0; }}
.cp-kpi-alt {{ font-size: 12.5px; color: {MUTED}; border-top: 1px solid {GRID}; padding-top: 9px;
              font-variant-numeric: tabular-nums; }}
.cp-kpi-alt b {{ color: {INK}; font-weight: 600; }}

/* ---------- answer panel ---------- */
.cp-answer {{ background: {CARD}; border: 1px solid {HAIRLINE}; border-left: 3px solid {COMPLAINTS};
             border-radius: 12px; padding: 18px 22px; margin-bottom: 18px; }}
.cp-answer-q {{ font-size: 12px; letter-spacing: .12em; text-transform: uppercase; color: {MUTED}; font-weight: 600; }}
.cp-answer-a {{ font-size: 18px; color: {INK}; font-weight: 550; margin-top: 6px; line-height: 1.45; }}
.cp-answer-n {{ font-size: 13px; color: {MUTED}; margin-top: 8px; }}

/* ---------- filters ---------- */
[data-testid="stWidgetLabel"] p {{ font-size: 12.5px !important; color: {MUTED} !important; font-weight: 500; }}
div[data-baseweb="select"] > div, div[data-baseweb="input"] > div {{
    border-radius: 10px !important; border-color: {HAIRLINE} !important; background: {CARD} !important; }}
span[data-baseweb="tag"] {{ background: #eaf2fd !important; color: {COMPLAINTS} !important; border-radius: 6px !important; }}

/* ---------- tabs ---------- */
.stTabs [data-baseweb="tab-list"] {{ gap: 26px; border-bottom: 1px solid {HAIRLINE}; margin-bottom: 18px; }}
.stTabs [data-baseweb="tab"] {{ height: 44px; padding: 0 2px; font-weight: 500; color: {MUTED}; }}
.stTabs [aria-selected="true"] {{ color: {INK} !important; }}
.stTabs [data-baseweb="tab-highlight"] {{ background: {INK}; height: 2px; }}

/* ---------- tables ---------- */
[data-testid="stDataFrame"] {{ border-radius: 10px; overflow: hidden; }}
.cp-foot {{ color: {FAINT}; font-size: 12px; margin-top: 28px; text-align: center; }}
</style>
"""


def style(chart: alt.Chart, height: int = 260) -> alt.Chart:
    """Apply the house chart style: quiet axes, faint grid, Inter, no frame."""
    return (
        chart.properties(height=height)
        .configure(font=FONT, background="transparent", padding={"left": 16, "right": 10, "top": 8, "bottom": 4}, autosize={"type": "fit-x", "contains": "padding"})
        .configure_view(stroke=None)
        .configure_axis(
            labelColor=MUTED, labelFontSize=11, labelPadding=8, titleColor=MUTED, titleFontSize=11,
            titleFontWeight=500, titlePadding=10, gridColor=GRID, domain=False, ticks=False,
        )
        .configure_axisX(grid=False, domain=True, domainColor=HAIRLINE)
        .configure_axisY(minExtent=44)
        .configure_legend(
            orient="top", direction="horizontal", title=None, labelColor=INK, labelFontSize=12,
            symbolStrokeWidth=2.5, symbolSize=120, columnPadding=18, offset=6,
        )
        .configure_header(labelColor=MUTED, titleColor=MUTED)
    )
