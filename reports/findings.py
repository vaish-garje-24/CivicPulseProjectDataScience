"""Findings report for KJSL management (BRD R29, R30).

At most six charts and three recommendations, with a direct answer to the
client's question: which zones miss the leak repair target most often, and is
it getting better or worse over the twelve months?

Every number is computed here from the warehouse through metrics.measures,
the same single set of definitions the dashboard uses (R10). Nothing is typed
by hand. Output: data/out/findings/findings.html (outside version control,
because it holds the client's figures). Print it to PDF from a browser.

    python -m pipeline.cli findings
"""
from __future__ import annotations

import html
from datetime import date
from pathlib import Path

import altair as alt
import pandas as pd

from metrics import measures

START, END = date(2025, 11, 1), date(2026, 10, 31)
LEAK = ["LEAKAGE"]
FIRST_HALF = ("2025-11", "2026-04")   # Nov to Apr
SECOND_HALF = ("2026-05", "2026-10")  # May to Oct
INK, MUTE, ACC, BAD = "#1b2033", "#8a90a3", "#3b5bdb", "#d9480f"


def pct(x) -> str:
    return "n/a" if pd.isna(x) else f"{100 * x:.1f}%"


def _half(df: pd.DataFrame, lo: str, hi: str) -> pd.DataFrame:
    return df[(df["year_month"] >= lo) & (df["year_month"] <= hi)]


def _floor5(x: float) -> float:
    return max(0.0, 5 * (int(x) // 5) - 5)


def compute(con) -> dict:
    """All figures the report states, in one place so tests can check them."""
    zones = measures.zone_ranking(con, "complaint", START, END, categories=LEAK)
    zones = zones[zones["zone_group"] != "Unallocated"].reset_index(drop=True)
    overall = measures.summary(con, "complaint", START, END, categories=LEAK)
    inc = measures.zone_ranking(con, "incident", START, END, categories=LEAK)
    worst = list(zones["zone_group"].head(2))

    monthly = measures.measure_table(con, "complaint", START, END, ["year_month", "zone_group"], LEAK)
    monthly_all = measures.measure_table(con, "complaint", START, END, ["year_month"], LEAK)

    def half_share(lo, hi, zone=None):
        d = _half(monthly if zone else monthly_all, lo, hi)
        if zone:
            d = d[d["zone_group"] == zone]
        return (d["share_within_allowed"] * d["resolved"]).sum() / d["resolved"].sum()

    halves = {z: (half_share(*FIRST_HALF, z), half_share(*SECOND_HALF, z)) for z in worst}
    halves["All zones"] = (half_share(*FIRST_HALF), half_share(*SECOND_HALF))

    locality = con.execute("""
        SELECT locality, count(*) AS resolved,
               count(*) FILTER (WHERE NOT resolved_within_allowed) AS late
        FROM fact_complaint
        WHERE in_measures AND category_code = 'LEAKAGE' AND is_resolved AND zone_group = ?
          AND received_at >= ? AND received_at < ?
        GROUP BY locality ORDER BY late DESC""", [worst[0], START, measures._end_ts(END)]).df()
    late_total = int(locality["late"].sum())
    top = locality.head(5)

    weekday = con.execute("""
        SELECT dayname(received_at) AS day, isodow(received_at) AS n,
               avg(CAST(NOT resolved_within_allowed AS DOUBLE)) AS late_share, count(*) AS resolved
        FROM fact_complaint
        WHERE in_measures AND category_code = 'LEAKAGE' AND is_resolved AND zone_group IN (?, ?)
          AND received_at >= ? AND received_at < ?
        GROUP BY 1, 2 ORDER BY 2""", [*worst, START, measures._end_ts(END)]).df()

    summer = measures.measure_table(con, "complaint", date(2026, 4, 1), date(2026, 6, 30),
                                    ["zone_group"], ["NO WATER"]).sort_values("registered", ascending=False)

    set_aside = con.execute("SELECT count(*) FILTER (WHERE reason_code = 'RESOLVED_BEFORE_OPENED'), "
                            "count(*) FROM rejects").fetchone()
    loaded = con.execute("SELECT count(*) FROM fact_complaint").fetchone()[0]

    return dict(resolved_before_opened=int(set_aside[0]), set_aside=int(set_aside[1]), loaded=int(loaded),
                zones=zones, overall=overall, incidents=inc, worst=worst, monthly=monthly,
                monthly_all=monthly_all, halves=halves, locality=locality, late_total=late_total,
                top_localities=top, weekday=weekday, summer=summer)


def _charts(f: dict) -> list[tuple[str, str, alt.Chart]]:
    w = f["worst"]
    z = f["zones"].copy()
    z["pct"] = z["share_within_allowed"] * 100
    z["flag"] = z["zone_group"].isin(w).map({True: "Misses most often", False: "Other zones"})
    avg = f["overall"]["share_within_allowed"] * 100
    c1 = (alt.Chart(z).mark_bar(clip=True).encode(
        x=alt.X("pct:Q", title="Leaks repaired within the time allowed (%)", scale=alt.Scale(domain=[_floor5(z["pct"].min()), 100])),
        y=alt.Y("zone_group:N", sort=list(z["zone_group"]), title=None),
        color=alt.Color("flag:N", scale=alt.Scale(domain=["Misses most often", "Other zones"], range=[BAD, "#b9c2d8"]),
                        legend=alt.Legend(title=None, orient="bottom")))
          + alt.Chart(pd.DataFrame({"x": [avg]})).mark_rule(color=INK, strokeDash=[4, 3]).encode(x="x:Q"))

    m = f["monthly"][f["monthly"]["zone_group"].isin(w)][["year_month", "zone_group", "share_within_allowed"]]
    a = f["monthly_all"][["year_month", "share_within_allowed"]].assign(zone_group="All zones")
    t = pd.concat([m, a])
    t["pct"] = t["share_within_allowed"] * 100
    c2 = alt.Chart(t).mark_line(point=True).encode(
        x=alt.X("year_month:O", title=None),
        y=alt.Y("pct:Q", title="Within time allowed (%)", scale=alt.Scale(domain=[_floor5(t["pct"].min()), 100])),
        color=alt.Color("zone_group:N", scale=alt.Scale(domain=[*w, "All zones"], range=[BAD, "#f08c00", INK]),
                        legend=alt.Legend(title=None, orient="bottom")))

    v = f["monthly"].copy()
    v["group"] = v["zone_group"].where(v["zone_group"].isin(w), "Other 10 zones")
    v = v.groupby(["year_month", "group"], as_index=False)["registered"].sum()
    c3 = alt.Chart(v[v["group"] != "Other 10 zones"]).mark_bar().encode(
        x=alt.X("year_month:O", title=None), y=alt.Y("registered:Q", title="Leak complaints registered"),
        color=alt.Color("group:N", scale=alt.Scale(domain=w, range=[BAD, "#f08c00"]),
                        legend=alt.Legend(title=None, orient="bottom")))

    loc = f["locality"].head(8)
    c4 = alt.Chart(loc).mark_bar(color=BAD).encode(
        x=alt.X("late:Q", title=f"Late leak repairs, {w[0]}"), y=alt.Y("locality:N", sort="-x", title=None))

    wd = f["weekday"].copy()
    wd["pct"] = wd["late_share"] * 100
    c5 = alt.Chart(wd).mark_bar(color=ACC).encode(
        x=alt.X("day:N", sort=list(wd["day"]), title=f"Day the leak was reported ({w[0]} and {w[1]})"),
        y=alt.Y("pct:Q", title="Repaired late (%)"))

    s = f["summer"].head(12)
    c6 = alt.Chart(s).mark_bar(color=ACC).encode(
        x=alt.X("registered:Q", title="No-water complaints, April to June 2026"),
        y=alt.Y("zone_group:N", sort="-x", title=None))

    return [("1", "Which zones miss the leak target", c1), ("2", "Month by month", c2),
            ("3", "Leak complaints reported in the two zones", c3), ("4", f"Where the late repairs are in {w[0]}", c4),
            ("5", "Late repairs by the day the leak was reported", c5),
            ("6", "No-water complaints, April to June (for the Collector's note)", c6)]


def render(f: dict) -> str:
    w, h = f["worst"], f["halves"]
    z = f["zones"].set_index("zone_group")
    inc = f["incidents"].set_index("zone_group")
    top = f["top_localities"]
    top_late = int(top["late"].sum())
    wd = f["weekday"].set_index("day")["late_share"]
    early = wd.reindex(["Monday", "Tuesday", "Wednesday"]).mean()
    late_wk = wd.reindex(["Thursday", "Friday", "Saturday"]).mean()
    s = f["summer"].head(3)
    e = html.escape

    def move(a, b):
        return "rose" if b > a + 0.005 else "fell" if b < a - 0.005 else "stayed level"
    trend = ("It is getting worse" if h[w[0]][1] < h[w[0]][0] - 0.005
             else "It is improving, but still below the rest" if h[w[0]][1] > h[w[0]][0] + 0.005
             else "It is not changing")
    answer = (f"{w[0]} and {w[1]} miss the leak repair target most often: {pct(z.loc[w[0], 'share_within_allowed'])} "
              f"and {pct(z.loc[w[1], 'share_within_allowed'])} of leaks repaired within the time allowed, "
              f"against {pct(f['overall']['share_within_allowed'])} across all zones. {trend}: "
              f"{w[0]} {move(*h[w[0]])} from {pct(h[w[0]][0])} (Nov to Apr) to {pct(h[w[0]][1])} (May to Oct), "
              f"{w[1]} {move(*h[w[1]])} from {pct(h[w[1]][0])} to {pct(h[w[1]][1])}, and all zones "
              f"{move(*h['All zones'])} from {pct(h['All zones'][0])} to {pct(h['All zones'][1])}.")

    recs = [
        (f"Add repair capacity in {w[0]}, starting with {', '.join(top['locality'].head(3))}.",
         f"The 5 worst localities ({', '.join(top['locality'])}) hold {top_late} of {w[0]}'s "
         f"{f['late_total']} late leak repairs (chart 4), so extra crew there reaches most of the problem."),
        ("Put extra repair crew on duty Monday to Wednesday." if early > late_wk else
         "Keep crew numbers even across the week, and check Thursday to Saturday cover.",
         f"In {w[0]} and {w[1]}, leaks reported Monday to Wednesday are repaired late {pct(early)} of the time, "
         f"against {pct(late_wk)} for Thursday to Saturday (chart 5)."),
        (f"Put {w[0]} and {w[1]} on the Monday review, with a target to reach the all-zone figure "
         f"({pct(f['overall']['share_within_allowed'])}) by March.",
         "The dashboard's zone ranking and overdue list show it every week, so a slip is seen in days, not at year end."),
    ]

    same_bottom = set(f["incidents"][f["incidents"]["zone_group"] != "Unallocated"]["zone_group"].head(2)) == set(w)
    sure = [
        f"The gap is not caused by burst mains counted many times: counted as incidents, {w[0]} is still "
        f"{pct(inc.loc[w[0], 'share_within_allowed'])} and {w[1]} {pct(inc.loc[w[1], 'share_within_allowed'])}.",
        f"Each zone has {int(z['resolved'].min())} or more resolved leak complaints. These are small numbers, "
        "so zones a few points apart could swap places"
        + ("; the same two zones are at the bottom when counted as incidents." if same_bottom else "."),
        f"Clock stop (agreed with KJSL, 17 Dec): the clock stops when the complaint is RESOLVED. RESOLVED_DT is "
        f"used from April 2026; before that, CLOSE_DT minus the system's three-day timer. For "
        f"{f['resolved_before_opened']:,} complaints that time is earlier than the registration time, so they are "
        f"set aside (reason RESOLVED_BEFORE_OPENED) until KJSL checks them. This report uses the {f['loaded']:,} "
        f"complaints that passed every check, and its figures will change when those rows are cleared.",
        "Time allowed for a leak repair (agreed with KJSL, 17 Dec): 48 hours until 31 March 2026 and 24 hours from "
        "1 April 2026, when the regulator's rules took effect, on the 24-hour clock. The September 2026 file was "
        "exported in UTC and is shifted by +5:30.",
        "Other limits: public holidays are not yet excluded because the list has not arrived; October still has "
        "open complaints, so its figure may move.",
    ]

    charts = _charts(f)
    specs = "".join(f"<figure><figcaption><b>{n}.</b> {e(t)}</figcaption><div id='c{n}'></div></figure>"
                    for n, t, _ in charts)
    embeds = "".join(f"vegaEmbed('#c{n}', {c.properties(width=560, height=230).to_json(indent=None)}, {{actions:false}});"
                     for n, _, c in charts)
    summer_line = ", ".join(f"{e(r.zone_group)} ({int(r.registered)})" for r in s.itertuples())

    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>Leak repair findings, KJSL</title>
<script src="https://cdn.jsdelivr.net/npm/vega@5.30.0"></script>
<script src="https://cdn.jsdelivr.net/npm/vega-lite@5.21.0"></script>
<script src="https://cdn.jsdelivr.net/npm/vega-embed@6.26.0"></script>
<style>body{{font:15px/1.55 Inter,Segoe UI,sans-serif;color:{INK};max-width:820px;margin:32px auto;padding:0 24px}}
h1{{font-size:28px;margin:0 0 4px}}h2{{font-size:19px;margin:28px 0 8px}}.sub{{color:{MUTE}}}
.ans{{border-left:4px solid {BAD};padding:12px 16px;background:#fff4ed;font-size:16px}}
ol li{{margin-bottom:10px}}figure{{margin:18px 0;break-inside:avoid}}figcaption{{margin-bottom:6px}}
@media print{{body{{margin:0 auto}}}}</style></head><body>
<h1>Leak repairs by zone: findings for the board</h1>
<div class="sub">Kshipra Jal Seva Limited · Release 1.0 · data 1 Nov 2025 to 31 Oct 2026 · prepared by Team 3, LogicVeda</div>
<h2>The answer</h2><p class="ans">{e(answer)}</p>
<h2>What to do</h2><ol>{"".join(f"<li><b>{e(a)}</b><br>{e(b)}</li>" for a, b in recs)}</ol>
<h2>How sure we are</h2><ul>{"".join(f"<li>{e(x)}</li>" for x in sure)}</ul>
<h2>The evidence</h2>{specs}
<p class="sub">Chart 6 answers the Collector's summer preparedness request: April to June, the most no-water
complaints came from {summer_line}. Tankers sent per zone will be added when the tanker log arrives.</p>
<p class="sub">Every figure is reproducible with the queries in docs/review_queries.sql.</p>
<script>{embeds}</script></body></html>"""


def write(con, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "findings.html"
    path.write_text(render(compute(con)), encoding="utf-8")
    return path
