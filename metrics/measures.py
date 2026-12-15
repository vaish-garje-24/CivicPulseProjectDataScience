"""Every measure is defined ONCE, here. The dashboard, the regulator return,
the findings report and the tests all call these functions.

Each measure can be counted two ways (client's rule):
  view="complaint" -> one row per complaint      (fact_complaint)
  view="incident"  -> one row per incident        (fact_incident; a burst main
                      with 30 complaints counts once)

Period rules (see docs/measure_definitions.md):
  * volume, time to close and share within time allowed use items RECEIVED
    in the period [start, end] (both dates inclusive).
  * time to close and share within time allowed use CLOSED items only.
  * open backlog is a snapshot: items received before the end of the period
    and not closed by then, whenever they were received.
"""
from __future__ import annotations

from datetime import date, timedelta

import pandas as pd

VIEWS = {"complaint": "fact_complaint", "incident": "fact_incident"}

# name -> (SQL aggregate over items received in the period, plain-English definition)
MEASURES = {
    "volume": ("count(*)",
               "Number of complaints (or incidents) received in the period."),
    "median_hours_to_close": ("median(time_to_close_hours)",
                              "Middle value of hours from received to closed, closed items only, "
                              "on the category's own clock (24h or working hours)."),
    "p90_hours_to_close": ("quantile_cont(time_to_close_hours, 0.9)",
                           "90% of closed items were closed within this many hours (same clock rule)."),
    "share_closed_within_allowed": ("avg(CAST(closed_within_allowed AS DOUBLE))",
                                    "Of the items received in the period and closed, the share closed "
                                    "within the time allowed for their category."),
}
BACKLOG_DEFINITION = ("Items received before the end of the period and still open at the end of "
                      "the period.")

GROUPABLE = {"zone_code", "category_code", "received_date", "received_week", "year_month"}
EXPRESSIONS = {
    "year_month": "strftime(received_at, '%Y-%m')",
    "received_week": "CAST(date_trunc('week', received_at) AS DATE)",
}


def _filters(categories, zones) -> tuple[str, list]:
    sql, params = [], []
    if categories:
        sql.append(f"category_code IN ({', '.join('?' * len(categories))})")
        params += list(categories)
    if zones:
        sql.append(f"zone_code IN ({', '.join('?' * len(zones))})")
        params += list(zones)
    return (" AND " + " AND ".join(sql)) if sql else "", params


def _source(view: str) -> str:
    if view not in VIEWS:
        raise ValueError(f"view must be one of {list(VIEWS)}")
    return VIEWS[view]


def measure_table(con, view: str, start: date, end: date, group_by: list[str] | None = None,
                  categories=None, zones=None) -> pd.DataFrame:
    """All measures for the period, optionally split by zone/category/day/month."""
    group_by = list(group_by or [])
    bad = set(group_by) - GROUPABLE
    if bad:
        raise ValueError(f"cannot group by {bad}")
    table = _source(view)
    end_excl = end + timedelta(days=1)
    where, params = _filters(categories, zones)
    cols = {g: EXPRESSIONS.get(g, g) for g in group_by}
    select_g = "".join(f"{expr} AS {name}, " for name, expr in cols.items())
    group_sql = f"GROUP BY {', '.join(cols.values())}" if group_by else ""
    aggs = ", ".join(f"{sql} AS {name}" for name, (sql, _) in MEASURES.items())

    received = con.execute(
        f"SELECT {select_g}{aggs} FROM {table} "
        f"WHERE received_at >= ? AND received_at < ?{where} {group_sql}",
        [start, end_excl, *params]).df()

    # Backlog is a snapshot at the end of the period; it cannot be split by day.
    backlog_groups = [g for g in group_by if g in ("zone_code", "category_code")]
    bl_select = "".join(f"{g}, " for g in backlog_groups)
    bl_group = f"GROUP BY {', '.join(backlog_groups)}" if backlog_groups else ""
    backlog = con.execute(
        f"SELECT {bl_select}count(*) AS open_backlog FROM {table} "
        f"WHERE received_at < ? AND (closed_at IS NULL OR closed_at >= ?){where} {bl_group}",
        [end_excl, end_excl, *params]).df()

    if not group_by:
        out = received
        out["open_backlog"] = int(backlog["open_backlog"].iloc[0])
    elif backlog_groups:
        out = received.merge(backlog, on=backlog_groups, how="outer")
        out["volume"] = out["volume"].fillna(0).astype(int)
        out["open_backlog"] = out["open_backlog"].fillna(0).astype(int)
    else:
        out = received
    return out.sort_values(group_by).reset_index(drop=True) if group_by else out


def summary(con, view: str, start: date, end: date, categories=None, zones=None) -> dict:
    """The five headline measures as a dict."""
    return measure_table(con, view, start, end, None, categories, zones).iloc[0].to_dict()


def zone_ranking(con, view: str, start: date, end: date, categories=None, zones=None) -> pd.DataFrame:
    """Zones ranked worst first: lowest share closed within time allowed, then slowest p90."""
    t = measure_table(con, view, start, end, ["zone_code"], categories, zones)
    names = con.execute("SELECT zone_code, zone_name FROM dim_zone").df()
    t = names.merge(t, on="zone_code", how="right")
    t = t.sort_values(["share_closed_within_allowed", "p90_hours_to_close"],
                      ascending=[True, False], na_position="last").reset_index(drop=True)
    t.insert(0, "rank", range(1, len(t) + 1))
    return t


def daily_trend(con, view: str, start: date, end: date, categories=None, zones=None) -> pd.DataFrame:
    return measure_table(con, view, start, end, ["received_date"], categories, zones)


def weekly_trend(con, view: str, start: date, end: date, categories=None, zones=None) -> pd.DataFrame:
    """Weeks start on Monday. Partial first/last weeks are flagged."""
    t = measure_table(con, view, start, end, ["received_week"], categories, zones)
    t["partial_week"] = (t["received_week"] < pd.Timestamp(start)) | (
        t["received_week"] + pd.Timedelta(days=6) > pd.Timestamp(end))
    return t
