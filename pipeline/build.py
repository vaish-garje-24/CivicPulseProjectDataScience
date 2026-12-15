"""Build the warehouse tables from the documented SQL files, then publish the
monthly regulator return.

Regulator return rule (client): a month's return must not change when later
months are loaded. So each month's return is written ONCE ("frozen") and never
overwritten. If the figures computed today differ from the frozen ones (for
example a corrected file was reloaded) the difference is reported in
return_drift, and the frozen figures stay as filed.
"""
from __future__ import annotations

import calendar
from datetime import date, datetime
from pathlib import Path

from metrics import measures
from pipeline import settings

RETURN_SCHEMA = """
CREATE TABLE IF NOT EXISTS regulator_return (
    year_month                  VARCHAR NOT NULL,
    view                        VARCHAR NOT NULL,   -- complaint | incident
    category_code               VARCHAR NOT NULL,   -- or ALL
    volume                      INTEGER,
    median_hours_to_close       DOUBLE,
    p90_hours_to_close          DOUBLE,
    share_closed_within_allowed DOUBLE,
    open_backlog                INTEGER,
    frozen_at                   TIMESTAMP NOT NULL,
    PRIMARY KEY (year_month, view, category_code)
);
"""
RETURN_COLS = ["volume", "median_hours_to_close", "p90_hours_to_close",
               "share_closed_within_allowed", "open_backlog"]


def run_sql_files(con, sql_dir: Path = settings.SQL_DIR) -> list[str]:
    done = []
    for path in sorted(Path(sql_dir).glob("[0-9][0-9]_*.sql")):
        con.execute(path.read_text(encoding="utf-8"))
        done.append(path.name)
    return done


def month_bounds(year_month: str) -> tuple[date, date]:
    y, m = map(int, year_month.split("-"))
    return date(y, m, 1), date(y, m, calendar.monthrange(y, m)[1])


def compute_return(con, year_month: str):
    start, end = month_bounds(year_month)
    frames = []
    for view in measures.VIEWS:
        by_cat = measures.measure_table(con, view, start, end, ["category_code"])
        total = measures.measure_table(con, view, start, end)
        total["category_code"] = "ALL"
        for f in (by_cat, total):
            f["view"] = view
            f["year_month"] = year_month
            frames.append(f)
    import pandas as pd
    out = pd.concat(frames, ignore_index=True)
    return out[["year_month", "view", "category_code", *RETURN_COLS]]


def publish_returns(con) -> list[str]:
    """Freeze the return for every loaded month that has none yet."""
    con.execute(RETURN_SCHEMA)
    months = [r[0] for r in con.execute(
        "SELECT DISTINCT strftime(received_at, '%Y-%m') FROM fact_complaint ORDER BY 1").fetchall()]
    frozen = {r[0] for r in con.execute("SELECT DISTINCT year_month FROM regulator_return").fetchall()}
    new = []
    for ym in months:
        if ym in frozen:
            continue
        df = compute_return(con, ym)
        df["frozen_at"] = datetime.now()
        con.register("ret_df", df)
        con.execute("INSERT INTO regulator_return BY NAME SELECT * FROM ret_df")
        con.unregister("ret_df")
        new.append(ym)
    return new


def return_drift(con):
    """Frozen figures vs figures computed now. Empty means nothing has moved."""
    import pandas as pd
    frozen = con.execute("SELECT * FROM regulator_return").df()
    if frozen.empty:
        return frozen
    now = pd.concat([compute_return(con, ym) for ym in frozen["year_month"].unique()])
    m = frozen.merge(now, on=["year_month", "view", "category_code"], suffixes=("_filed", "_now"))
    changed = pd.Series(False, index=m.index)
    for c in RETURN_COLS:
        a, b = m[f"{c}_filed"], m[f"{c}_now"]
        changed |= ~((a == b) | (a.isna() & b.isna()) | ((a - b).abs() < 1e-9))
    return m[changed]


def export_returns(con, out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for (ym,) in con.execute("SELECT DISTINCT year_month FROM regulator_return ORDER BY 1").fetchall():
        p = out_dir / f"regulator_return_{ym}.csv"
        con.execute("SELECT * FROM regulator_return WHERE year_month = ? ORDER BY view, category_code",
                    [ym]).df().to_csv(p, index=False)
        paths.append(p)
    return paths


def build(con) -> dict:
    files = run_sql_files(con)
    new = publish_returns(con)
    return {"sql_files": files, "returns_frozen": new}
