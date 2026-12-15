"""Group complaints into incidents (R15-R17).

Rule (R15, window agreed 23 Nov): complaints of the same type, in the same zone
and the same locality, registered within 6 hours of the incident's FIRST
complaint, are one incident. A complaint more than 6 hours after the first one
starts a new incident. Complaints with no locality are their own incident.

An incident is resolved when its last complaint is resolved (R17; open point 2),
so its time to resolve runs from the first registration to the last closure,
on the category's clock.

The grouping only depends on the loaded complaints, so it is the same whatever
order the monthly files were loaded in.
"""
from __future__ import annotations

from datetime import timedelta

import polars as pl

from pipeline import clock, settings


def assign(complaints: pl.DataFrame, window_hours: float = settings.INCIDENT_WINDOW_HOURS) -> pl.DataFrame:
    """complaints: complaint_id, received_at, category_code, zone_code, locality_key.
    Returns complaint_id, incident_id."""
    window = timedelta(hours=window_hours)
    rows = complaints.sort(["category_code", "zone_code", "locality_key", "received_at", "complaint_id"]).iter_rows(named=True)
    out_c, out_i = [], []
    key = start = incident = None
    for r in rows:
        k = (r["category_code"], r["zone_code"], r["locality_key"])
        if r["locality_key"] is None or k != key or r["received_at"] - start > window:
            key, start, incident = k, r["received_at"], f"INC-{r['complaint_id']}"
        out_c.append(r["complaint_id"])
        out_i.append(incident)
    return pl.DataFrame({"complaint_id": out_c, "incident_id": out_i}, schema={"complaint_id": pl.Utf8, "incident_id": pl.Utf8})


def incident_hours(con) -> pl.DataFrame:
    """Hours from first registration to last closure, on the category's clock."""
    rows = con.execute("""
        SELECT ci.incident_id, any_value(t.clock) AS clock, min(c.received_at) AS opened,
               CASE WHEN bool_and(c.closed_at IS NOT NULL) THEN max(c.closed_at) END AS closed
        FROM clean_complaints c
        JOIN complaint_incident ci USING (complaint_id)
        LEFT JOIN ref_targets t USING (category_code)
        GROUP BY ci.incident_id""").fetchall()
    return pl.DataFrame({
        "incident_id": [r[0] for r in rows],
        "hours_to_close": [clock.elapsed(r[1] or "24X7", r[2], r[3]) for r in rows],
    }, schema={"incident_id": pl.Utf8, "hours_to_close": pl.Float64})


def build(con) -> int:
    df = con.execute("SELECT complaint_id, received_at, category_code, zone_code, locality_key "
                     "FROM clean_complaints").df()
    df = pl.from_pandas(df)
    mapping = assign(df)
    con.register("ci_df", mapping.to_arrow())
    con.execute("CREATE OR REPLACE TABLE complaint_incident AS SELECT * FROM ci_df")
    con.unregister("ci_df")
    hours = incident_hours(con)
    con.register("ih_df", hours.to_arrow())
    con.execute("CREATE OR REPLACE TABLE incident_hours AS SELECT * FROM ih_df")
    con.unregister("ih_df")
    return mapping["incident_id"].n_unique()
