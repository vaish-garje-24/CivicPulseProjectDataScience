"""Week 3 change request: the tanker log, for the Collector's summer note.

Rekha Chouhan (client) asked for April to June: which zones had the most
no-water complaints and how many tankers were sent to each. She sends the
tanker log as a separate file (agreed: it records tankers actually
dispatched, not requests; the register's "tanker request" rows stay out).

The log's layout is not known yet, so the loader accepts the usual names for
each field and is checked like the register: every row is loaded or set aside
with a reason, rows read = loaded + set aside, a run log row per load, and a
reload replaces the file's rows instead of adding them twice.

    python -m pipeline.cli tankers            # loads data/raw/*tanker*.csv
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

import polars as pl

from pipeline import settings
from pipeline.validate import normalise_zone

# Accepted column names, first match wins (upper-cased, spaces to underscores).
FIELDS = {
    "date": ["DISPATCH_DT", "DISPATCH_DATE", "TANKER_DT", "TANKER_DATE", "DATE", "SENT_DT", "TRIP_DATE"],
    "zone": ["ZONE", "ZONE_NAME", "AREA"],
    "tankers": ["TANKERS", "NO_OF_TANKERS", "TANKER_COUNT", "TRIPS", "QTY", "COUNT"],
}
DATE_FORMATS = ["%d-%m-%Y", "%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d", *settings.TIMESTAMP_FORMATS]
REASONS = {
    "MISSING_FIELD": "date or zone is empty",
    "BAD_DATE": "date is in none of the known formats",
    "UNKNOWN_ZONE": "zone is not a known zone (config/zones.csv)",
    "BAD_COUNT": "tanker count is not a whole number of 1 or more",
}

DDL = """
CREATE TABLE IF NOT EXISTS tanker_run_log (source_file VARCHAR, loaded_at TIMESTAMP,
    rows_read INTEGER, rows_loaded INTEGER, rows_set_aside INTEGER);
CREATE TABLE IF NOT EXISTS fact_tanker (source_file VARCHAR, row_number INTEGER, dispatch_date DATE,
    zone_code VARCHAR, tankers INTEGER);
CREATE TABLE IF NOT EXISTS tanker_rejects (source_file VARCHAR, row_number INTEGER, reason_code VARCHAR,
    date_raw VARCHAR, zone_raw VARCHAR, tankers_raw VARCHAR);
"""


def _pick(cols: list[str], names: list[str]) -> str | None:
    norm = {c.strip().upper().replace(" ", "_"): c for c in cols}
    return next((norm[n] for n in names if n in norm), None)


def _parse_date(col: str) -> pl.Expr:
    s = pl.col(col).str.strip_chars()
    return pl.coalesce([s.str.strptime(pl.Datetime("us"), f, strict=False) for f in DATE_FORMATS]).dt.date()


def check(df: pl.DataFrame, zones: set[str]) -> tuple[pl.DataFrame, pl.DataFrame]:
    d, z, t = (_pick(df.columns, FIELDS[k]) for k in ("date", "zone", "tankers"))
    if not d or not z:
        raise ValueError(f"tanker log needs a date and a zone column; found {df.columns}")
    df = df.with_row_index("row_number", offset=2).with_columns(
        pl.col(d).alias("date_raw"), pl.col(z).alias("zone_raw"),
        (pl.col(t) if t else pl.lit("1")).cast(pl.Utf8).alias("tankers_raw"))
    df = df.with_columns(
        _parse_date("date_raw").alias("dispatch_date"),
        pl.col("zone_raw").map_elements(normalise_zone, return_dtype=pl.Utf8, skip_nulls=False).alias("zone_code"),
        pl.col("tankers_raw").str.strip_chars().cast(pl.Int64, strict=False).alias("tankers"))
    empty = lambda c: pl.col(c).is_null() | (pl.col(c).str.strip_chars() == "")
    df = df.with_columns(
        pl.when(empty("date_raw") | empty("zone_raw")).then(pl.lit("MISSING_FIELD"))
        .when(pl.col("dispatch_date").is_null()).then(pl.lit("BAD_DATE"))
        .when(pl.col("zone_code").is_null() | ~pl.col("zone_code").is_in(list(zones))).then(pl.lit("UNKNOWN_ZONE"))
        .when(pl.col("tankers").is_null() | (pl.col("tankers") < 1)).then(pl.lit("BAD_COUNT"))
        .otherwise(None).alias("reason_code"))
    good = df.filter(pl.col("reason_code").is_null()).select("row_number", "dispatch_date", "zone_code", "tankers")
    bad = df.filter(pl.col("reason_code").is_not_null()).select(
        "row_number", "reason_code", "date_raw", "zone_raw", "tankers_raw")
    return good, bad


def load_file(con, path: Path) -> dict:
    con.execute(DDL)
    raw = pl.read_csv(path, infer_schema=False)
    zones = {r[0] for r in con.execute("SELECT zone_code FROM dim_zone").fetchall()}
    good, bad = check(raw, zones)
    name = Path(path).name
    con.execute("DELETE FROM fact_tanker WHERE source_file = ?", [name])
    con.execute("DELETE FROM tanker_rejects WHERE source_file = ?", [name])
    if len(good):
        con.register("g", good.with_columns(pl.lit(name).alias("source_file")).to_pandas())
        con.execute("INSERT INTO fact_tanker SELECT source_file, row_number, dispatch_date, zone_code, tankers FROM g")
        con.unregister("g")
    if len(bad):
        con.register("b", bad.with_columns(pl.lit(name).alias("source_file")).to_pandas())
        con.execute("INSERT INTO tanker_rejects SELECT source_file, row_number, reason_code, date_raw, zone_raw, tankers_raw FROM b")
        con.unregister("b")
    run = {"source_file": name, "rows_read": len(raw), "rows_loaded": len(good), "rows_set_aside": len(bad)}
    con.execute("INSERT INTO tanker_run_log VALUES (?, now(), ?, ?, ?)",
                [name, run["rows_read"], run["rows_loaded"], run["rows_set_aside"]])
    return run


def load_all(con, raw_dir: Path | None = None) -> list[dict]:
    return [load_file(con, p) for p in sorted(Path(raw_dir or settings.RAW_DIR).glob("*tanker*.csv"))
            if "targets" not in p.name.lower()]


def summer_note(con, start: date = date(2026, 4, 1), end: date = date(2026, 6, 30)):
    """No-water complaints and tankers sent, by zone group, most complaints first.
    Complaints use the same definition as the dashboard (registered, NO WATER)."""
    con.execute(DDL)
    return con.execute("""
        WITH c AS (SELECT zone_group, count(*) AS no_water_complaints FROM fact_complaint
                   WHERE in_measures AND category_code = 'NO WATER'
                     AND received_at >= ? AND received_at < ? + INTERVAL 1 DAY GROUP BY 1),
             t AS (SELECT z.zone_group, sum(f.tankers) AS tankers_sent FROM fact_tanker f
                   JOIN dim_zone z USING (zone_code)
                   WHERE f.dispatch_date BETWEEN ? AND ? GROUP BY 1)
        SELECT coalesce(c.zone_group, t.zone_group) AS zone_group,
               coalesce(no_water_complaints, 0) AS no_water_complaints,
               CAST(coalesce(tankers_sent, 0) AS INTEGER) AS tankers_sent
        FROM c FULL JOIN t USING (zone_group)
        ORDER BY no_water_complaints DESC, zone_group""", [start, end, start, end]).df()
