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
    complaint_id   VARCHAR PRIMARY KEY,
    incident_ref   VARCHAR,
    received_at    TIMESTAMP NOT NULL,
    closed_at      TIMESTAMP,
    category_code  VARCHAR NOT NULL,
    zone_code      VARCHAR NOT NULL,
    ward           VARCHAR,
    channel        VARCHAR,
    status         VARCHAR NOT NULL,
    source_file    VARCHAR NOT NULL,
    hours_24h      DOUBLE,
    hours_working  DOUBLE,
    run_id         INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS rejects (
    source_file   VARCHAR NOT NULL,
    row_number    INTEGER NOT NULL,
    reason_code   VARCHAR NOT NULL,
    complaint_id  VARCHAR,
    received_at   VARCHAR,
    closed_at     VARCHAR,
    category      VARCHAR,
    zone          VARCHAR,
    status        VARCHAR,
    run_id        INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS reason_codes (reason_code VARCHAR PRIMARY KEY, meaning VARCHAR);
"""


def connect(db_path: Path = None) -> duckdb.DuckDBPyConnection:
    db_path = Path(db_path or settings.DB_PATH)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(db_path))
    con.execute(SCHEMA)
    con.execute("DELETE FROM reason_codes")
    con.executemany("INSERT INTO reason_codes VALUES (?, ?)", list(validate.REASONS.items()))
    load_reference(con)
    return con


def load_reference(con) -> None:
    """Category standards and zones come from config/, the client's own lists."""
    for table, name in [("ref_standards", "standards.csv"), ("ref_zones", "zones.csv")]:
        path = (settings.CONFIG_DIR / name).as_posix()
        con.execute(f"CREATE OR REPLACE TABLE {table} AS SELECT * FROM read_csv('{path}', header=true)")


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
        categories = _lookup(con, "SELECT category_name, category_code FROM ref_standards")
        zones = _lookup(con, "SELECT zone_name, zone_code FROM ref_zones")
        other_ids = {r[0] for r in con.execute("SELECT complaint_id FROM clean_complaints").fetchall()}
        clean, rejects = validate.check(raw, source, categories, zones, other_ids)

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
