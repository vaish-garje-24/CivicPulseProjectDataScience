"""Every measure is defined ONCE, here (R10). The dashboard, the regulator
return, the weekly status report, the findings report and the tests all call
these functions.

Each measure can be counted two ways (R16):
  view="complaint" -> one row per complaint (the regulator's view)
  view="incident"  -> one row per incident  (the board's view)

Only categories with in_measures = true count (billing and tanker requests
are left out, BRD 5.2 and open point 5).

Period rules (docs/measure_definitions.md):
  * registered, time to resolve and share within time allowed use items
    REGISTERED in the period [start, end], both dates inclusive (rule 1).
  * time to resolve and share within time allowed use RESOLVED items only;
    the clock stops at CLOSE_DT (decision D2) on the category's clock (R19).
  * open backlog is a snapshot at the end of the period.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

import pandas as pd

from pipeline import clock

VIEWS = {"complaint": "fact_complaint", "incident": "fact_incident"}

# name -> (SQL aggregate over items registered in the period, plain-English definition)
MEASURES = {
    "registered": ("count(*)",
                   "Complaints (or incidents) registered in the period."),
    "resolved": ("count(*) FILTER (WHERE is_resolved)",
                 "Of those, how many have been resolved (CLOSE_DT filled in)."),
    "median_hours_to_resolve": ("median(time_to_resolve_hours)",
                                "Middle value of hours from registration to CLOSE_DT, resolved items only, "
                                "on the category's clock (24x7 or working hours 10:00-17:30 Mon-Sat)."),
    "p90_hours_to_resolve": ("quantile_cont(time_to_resolve_hours, 0.9)",
                             "90% of resolved items were resolved within this many hours (same clock rule)."),
    "share_within_allowed": ("avg(CAST(resolved_within_allowed AS DOUBLE))",
                             "Of the items registered in the period and resolved, the share resolved within "
                             "the time allowed for their type (targets file)."),
}
BACKLOG_DEFINITION = "Items registered before the end of the period and not resolved by then."

GROUPABLE = {"zone_group", "zone_code", "category_code", "received_date", "received_week", "year_month"}
EXPRESSIONS = {"received_week": "CAST(date_trunc('week', received_at) AS DATE)"}


def _filters(categories, zones) -> tuple[str, list]:
    sql, params = ["in_measures"], []
    if categories:
        sql.append(f"category_code IN ({', '.join('?' * len(categories))})")
        params += list(categories)
    if zones:
        sql.append(f"zone_group IN ({', '.join('?' * len(zones))})")
        params += list(zones)
    return " AND " + " AND ".join(sql), params


def _source(view: str) -> str:
    if view not in VIEWS:
        raise ValueError(f"view must be one of {list(VIEWS)}")
    return VIEWS[view]


def _end_ts(end: date) -> datetime:
    return datetime.combine(end + timedelta(days=1), datetime.min.time())


def measure_table(con, view: str, start: date, end: date, group_by: list[str] | None = None,
                  categories=None, zones=None) -> pd.DataFrame:
    """All measures for the period, optionally split by zone / category / day / week / month."""
    group_by = list(group_by or [])
    bad = set(group_by) - GROUPABLE
    if bad:
        raise ValueError(f"cannot group by {bad}")
    table = _source(view)
    end_ts = _end_ts(end)
    where, params = _filters(categories, zones)
    cols = {g: EXPRESSIONS.get(g, g) for g in group_by}
    select_g = "".join(f"{expr} AS {name}, " for name, expr in cols.items())
    group_sql = f"GROUP BY {', '.join(cols.values())}" if group_by else ""
    aggs = ", ".join(f"{sql} AS {name}" for name, (sql, _) in MEASURES.items())

    registered = con.execute(
        f"SELECT {select_g}{aggs} FROM {table} WHERE received_at >= ? AND received_at < ?{where} {group_sql}",
        [start, end_ts, *params]).df()

    snapshot = [g for g in group_by if g in ("zone_group", "zone_code", "category_code")]
    bl_select = "".join(f"{g}, " for g in snapshot)
    bl_group = f"GROUP BY {', '.join(snapshot)}" if snapshot else ""
    backlog = con.execute(
        f"SELECT {bl_select}count(*) AS open_backlog FROM {table} "
        f"WHERE received_at < ? AND (resolved_at IS NULL OR resolved_at >= ?){where} {bl_group}",
        [end_ts, end_ts, *params]).df()

    if not group_by:
        out = registered
        out["open_backlog"] = int(backlog["open_backlog"].iloc[0])
    elif snapshot:
        out = registered.merge(backlog, on=snapshot, how="outer")
        for c in ("registered", "resolved", "open_backlog"):
            out[c] = out[c].fillna(0).astype(int)
    else:
        out = registered
    return out.sort_values(group_by).reset_index(drop=True) if group_by else out


def summary(con, view: str, start: date, end: date, categories=None, zones=None) -> dict:
    return measure_table(con, view, start, end, None, categories, zones).iloc[0].to_dict()


def zone_ranking(con, view: str, start: date, end: date, categories=None, zones=None) -> pd.DataFrame:
    """Zones ranked worst first: lowest share within time allowed, then slowest 90th percentile."""
    t = measure_table(con, view, start, end, ["zone_group"], categories, zones)
    t = t.sort_values(["share_within_allowed", "p90_hours_to_resolve"], ascending=[True, False],
                      na_position="last").reset_index(drop=True)
    t.insert(0, "rank", range(1, len(t) + 1))
    return t


def weekly_trend(con, view: str, start: date, end: date, categories=None, zones=None) -> pd.DataFrame:
    """Weeks start on Monday. Partial first/last weeks are flagged."""
    t = measure_table(con, view, start, end, ["received_week"], categories, zones)
    t["partial_week"] = (t["received_week"] < pd.Timestamp(start)) | (
        t["received_week"] + pd.Timedelta(days=6) > pd.Timestamp(end))
    return t


def backlog_trend(con, start: date, end: date, categories=None, zones=None) -> pd.DataFrame:
    """R26 / R14: complaints open at the end of each day, from the daily table."""
    where, params = _filters(categories, zones)
    return con.execute(
        f"SELECT date, sum(open_end_of_day) AS open_end_of_day, max(oldest_open_days) AS oldest_open_days "
        f"FROM daily_summary WHERE date BETWEEN ? AND ?{where} GROUP BY date ORDER BY date",
        [start, end, *params]).df()


def overdue_list(con, as_of: datetime, categories=None, zones=None) -> pd.DataFrame:
    """R20: complaints open at `as_of` and already past their time allowed, oldest first.
    No personal data: reference, type, zone and locality only."""
    where, params = _filters(categories, zones)
    open_now = con.execute(
        f"SELECT complaint_id, category_code, zone_code, zone_group, locality, received_at, clock, hours_allowed "
        f"FROM fact_complaint WHERE received_at < ? AND (resolved_at IS NULL OR resolved_at >= ?) "
        f"AND hours_allowed IS NOT NULL{where}", [as_of, as_of, *params]).df()
    if open_now.empty:
        return open_now.assign(age_hours=[], hours_over=[])
    open_now["age_hours"] = [clock.elapsed(c, r.to_pydatetime(), as_of)
                             for c, r in zip(open_now["clock"], open_now["received_at"])]
    out = open_now[open_now["age_hours"] > open_now["hours_allowed"]].copy()
    out["hours_over"] = out["age_hours"] - out["hours_allowed"]
    return out.sort_values("received_at").reset_index(drop=True)


def weekly_status(con, week_start: date, zones=None) -> pd.DataFrame:
    """The Monday report (BRD 9): by zone, brought forward, registered, resolved,
    pending, and pending beyond the time allowed, for the week starting `week_start`."""
    ws = datetime.combine(week_start, datetime.min.time())
    we = ws + timedelta(days=7)
    where, params = _filters(None, zones)
    t = con.execute(f"""
        SELECT zone_group,
          count(*) FILTER (WHERE received_at < ? AND (resolved_at IS NULL OR resolved_at >= ?)) AS brought_forward,
          count(*) FILTER (WHERE received_at >= ? AND received_at < ?)                        AS registered,
          count(*) FILTER (WHERE resolved_at >= ? AND resolved_at < ?)                            AS resolved,
          count(*) FILTER (WHERE received_at < ? AND (resolved_at IS NULL OR resolved_at >= ?))   AS pending
        FROM fact_complaint WHERE true{where} GROUP BY zone_group ORDER BY zone_group""",
        [ws, ws, ws, we, ws, we, we, we, *params]).df()
    over = overdue_list(con, we, zones=zones).groupby("zone_group").size().rename("pending_beyond_allowed")
    t = t.merge(over, left_on="zone_group", right_index=True, how="left")
    t["pending_beyond_allowed"] = t["pending_beyond_allowed"].fillna(0).astype(int)
    return t


def regulator_return(con, year_month: str, by: str = "category_code") -> pd.DataFrame:
    """R22: the monthly return, complaints view, for complaints REGISTERED in the month.
    resolved within time + resolved late + pending at month end = registered.
    `by` = "category_code" (the regulator's layout) or "zone_group" (R24, internal)."""
    y, m = map(int, year_month.split("-"))
    ms = datetime(y, m, 1)
    me = datetime(y + (m == 12), m % 12 + 1, 1)
    t = con.execute(f"""
        SELECT {by},
          count(*)                                                                   AS registered,
          count(*) FILTER (WHERE resolved_at < ? AND resolved_within_allowed)            AS resolved_within_time,
          count(*) FILTER (WHERE resolved_at < ? AND NOT resolved_within_allowed)        AS resolved_late,
          count(*) FILTER (WHERE resolved_at IS NULL OR resolved_at >= ?)                AS pending_month_end
        FROM fact_complaint
        WHERE in_measures AND received_at >= ? AND received_at < ?
        GROUP BY {by} ORDER BY {by}""", [me, me, me, ms, me]).df()
    total = t.drop(columns=[by]).sum().to_frame().T
    total.insert(0, by, "TOTAL")
    t = pd.concat([t, total], ignore_index=True)
    done = t["resolved_within_time"] + t["resolved_late"]
    # Whole numbers, half rounded up (BRD rule 8); not Python/numpy half-to-even.
    t["pct_within_time"] = (100 * t["resolved_within_time"] / done.where(done > 0) + 0.5).apply(lambda v: v // 1 if v == v else v)
    return t
