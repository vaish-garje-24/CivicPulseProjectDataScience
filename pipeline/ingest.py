"""Load monthly complaint files into DuckDB, one month at a time, in any order.

Guarantees (each one has a test in tests/):
  * rows_read == rows_loaded + rows_set_aside, for every file, in run_log
  * loading the same file twice changes nothing
  * a corrected file with the same name replaces that month's rows
  * personal data columns are never written to the warehouse
"""
from __future__ import annotations

import hashlib
from datetime import datetime
from pathlib import Path

import duckdb
import polars as pl

from pipeline import settings, validate

SCHEMA = """
CREATE TABLE IF NOT EXISTS run_log (
    run_id          INTEGER PRIMARY KEY,
    source_file     VARCHAR NOT NULL,
    file_sha256     VARCHAR NOT NULL,
    started_at      TIMESTAMP NOT NULL,
    finished_at     TIMESTAMP,
    status          VARCHAR NOT NULL,      -- loaded | reloaded | skipped | failed
    rows_read       INTEGER,
    rows_loaded     INTEGER,
    rows_set_aside  INTEGER,
    message         VARCHAR
);
CREATE TABLE IF NOT EXISTS clean_complaints (
    complaint_id    VARCHAR PRIMARY KEY,
    received_at     TIMESTAMP NOT NULL,
    resolved_at     TIMESTAMP,        -- clock stop: RESOLVED_DT, or CLOSE_DT minus 3 days (D2)
    system_closed_at TIMESTAMP,       -- CLOSE_DT as exported
    category_code   VARCHAR NOT NULL,
    zone_code       VARCHAR NOT NULL,
    locality_key    VARCHAR,
    locality_raw    VARCHAR,
    channel         VARCHAR,
    status          VARCHAR NOT NULL,
    corrections     VARCHAR,          -- stated, rule-based corrections; NULL if none
    source_file     VARCHAR NOT NULL,
    hours_to_resolve  DOUBLE,           -- on the category's own clock (R19)
    run_id          INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS rejects (
    source_file    VARCHAR NOT NULL,
    row_number     INTEGER NOT NULL,
    reason_code    VARCHAR NOT NULL,
    complaint_id   VARCHAR,
    reg_dt_raw     VARCHAR,
    close_dt_raw   VARCHAR,
    comp_type_raw  VARCHAR,
    zone_raw       VARCHAR,
    status_raw     VARCHAR,
    run_id         INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS reason_codes (reason_code VARCHAR PRIMARY KEY, meaning VARCHAR);
CREATE TABLE IF NOT EXISTS correction_codes (correction_code VARCHAR PRIMARY KEY, meaning VARCHAR);
"""


def connect(db_path: Path = None, raw_dir: Path = None) -> duckdb.DuckDBPyConnection:
    db_path = Path(db_path or settings.DB_PATH)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(db_path))
    con.execute(SCHEMA)
    con.execute("DELETE FROM reason_codes")
    con.executemany("INSERT INTO reason_codes VALUES (?, ?)", list(validate.REASONS.items()))
    con.execute("DELETE FROM correction_codes")
    con.executemany("INSERT INTO correction_codes VALUES (?, ?)", list(validate.CORRECTIONS.items()))
    load_reference(con, raw_dir)
    return con


def load_reference(con, raw_dir: Path = None) -> None:
    """Client lists from config/, and the time-allowed targets file sent with the data (R18)."""
    for table, name in [("ref_categories", "categories.csv"), ("ref_zones", "zones.csv"),
                        ("ref_type_map", "type_map.csv"), ("ref_file_corrections", "file_corrections.csv")]:
        path = (settings.CONFIG_DIR / name).as_posix()
        con.execute(f"CREATE OR REPLACE TABLE {table} AS SELECT * FROM read_csv('{path}', header=true, all_varchar=true)")
    targets = sorted(Path(raw_dir or settings.RAW_DIR).glob(settings.TARGETS_PATTERN))
    if targets:
        con.execute(f"""CREATE OR REPLACE TABLE ref_targets AS
            SELECT upper(trim(COMP_TYPE)) AS category_code, CAST(TIME_ALLOWED_HRS AS DOUBLE) AS hours_allowed,
                   upper(trim(CLOCK)) AS clock
            FROM read_csv('{targets[-1].as_posix()}', header=true, all_varchar=true)""")
    else:
        con.execute("CREATE TABLE IF NOT EXISTS ref_targets (category_code VARCHAR, hours_allowed DOUBLE, clock VARCHAR)")
    # Changes the client gave us that the targets file does not show (D5, D13): leak repair was
    # 48 hours until 31 March 2026, and it is on the 24-hour clock.
    changes = (settings.CONFIG_DIR / "target_changes.csv").as_posix()
    con.execute(f"""CREATE OR REPLACE TABLE ref_target_changes AS
        SELECT upper(trim(category_code)) AS category_code, CAST(valid_from AS DATE) AS valid_from,
               CAST(nullif(valid_to, '') AS DATE) AS valid_to, CAST(hours_allowed AS DOUBLE) AS hours_allowed,
               upper(trim(clock)) AS clock, agreed
        FROM read_csv('{changes}', header=true, all_varchar=true)""")
    con.execute("""UPDATE ref_targets t SET clock = c.clock FROM ref_target_changes c
                   WHERE c.category_code = t.category_code AND c.valid_to IS NULL""")


def _lookup(con, sql) -> dict[str, str]:
    return dict(con.execute(sql).fetchall())


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_file(con, path: Path) -> dict:
    """Load one monthly file. Returns the run_log row as a dict."""
    path = Path(path)
    source = path.name
    digest = sha256(path)
    run_id = con.execute("SELECT coalesce(max(run_id), 0) + 1 FROM run_log").fetchall()[0][0]
    started = datetime.now()

    previous = con.execute(
        "SELECT file_sha256 FROM run_log WHERE source_file = ? AND status IN ('loaded', 'reloaded') "
        "ORDER BY run_id DESC LIMIT 1", [source]).fetchall()
    previous = previous[0] if previous else None
    if previous and previous[0] == digest:
        con.execute("INSERT INTO run_log VALUES (?, ?, ?, ?, ?, 'skipped', NULL, NULL, NULL, ?)",
                    [run_id, source, digest, started, datetime.now(), "same file already loaded; nothing changed"])
        return _run(con, run_id)

    con.execute("BEGIN TRANSACTION")
    try:
        # A corrected file replaces everything this file loaded before.
        con.execute("DELETE FROM clean_complaints WHERE source_file = ?", [source])
        con.execute("DELETE FROM rejects WHERE source_file = ?", [source])

        raw = validate.read_raw(path)
        type_map = _lookup(con, "SELECT raw_type, category_code FROM ref_type_map")
        zones = {r[0] for r in con.execute("SELECT zone_code FROM ref_zones").fetchall()}
        clocks = _lookup(con, "SELECT category_code, clock FROM ref_targets")
        y, m = validate.file_month(source)
        shift = con.execute("SELECT coalesce(max(CAST(shift_minutes AS INTEGER)), 0) FROM ref_file_corrections "
                            "WHERE file_month = ?", [f"{y}_{m:02d}"]).fetchall()[0][0]
        other_ids = {r[0] for r in con.execute("SELECT complaint_id FROM clean_complaints").fetchall()}
        clean, rejects = validate.check(raw, source, type_map, zones, clocks, other_ids, shift)

        clean = clean.with_columns(pl.lit(run_id, dtype=pl.Int32).alias("run_id"))
        rejects = rejects.with_columns(pl.lit(run_id, dtype=pl.Int32).alias("run_id"))
        con.register("clean_df", clean.to_arrow())
        con.register("rejects_df", rejects.to_arrow())
        con.execute("INSERT INTO clean_complaints BY NAME SELECT * FROM clean_df")
        con.execute("INSERT INTO rejects BY NAME SELECT * FROM rejects_df")
        con.unregister("clean_df")
        con.unregister("rejects_df")

        status = "reloaded" if previous else "loaded"
        con.execute("INSERT INTO run_log VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)",
                    [run_id, source, digest, started, datetime.now(), status,
                     len(raw), len(clean), len(rejects)])
        con.execute("COMMIT")
    except Exception as exc:
        con.execute("ROLLBACK")
        con.execute("INSERT INTO run_log VALUES (?, ?, ?, ?, ?, 'failed', NULL, NULL, NULL, ?)",
                    [run_id, source, digest, started, datetime.now(), str(exc)[:500]])
        raise
    return _run(con, run_id)


def _run(con, run_id) -> dict:
    cur = con.execute("SELECT * FROM run_log WHERE run_id = ?", [run_id])
    cols = [c[0] for c in cur.description]
    return dict(zip(cols, cur.fetchall()[0]))


def raw_files(raw_dir: Path = None) -> list[Path]:
    return sorted(Path(raw_dir or settings.RAW_DIR).glob(settings.FILE_PATTERN))


def load_all(con, raw_dir: Path = None) -> list[dict]:
    return [load_file(con, p) for p in raw_files(raw_dir)]
