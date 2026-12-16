"""Build the warehouse from the loaded complaints, then publish the regulator returns.

Order: incidents (Python, R15) -> documented SQL files (R8) -> frozen returns (R23).

Regulator return rule (R23): a month's return must not change when later
months are loaded; returns already filed cannot be restated. Each month's
return is written ONCE and never overwritten. If the figures computed today
differ from the filed ones (e.g. a corrected file was reloaded), the
difference is reported by return_drift() and the filed figures stay as they are.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pandas as pd

from metrics import measures
from pipeline import incidents, settings, schemas

RETURN_SCHEMA = """
CREATE TABLE IF NOT EXISTS regulator_return (
    year_month            VARCHAR NOT NULL,
    cut                   VARCHAR NOT NULL,   -- 'type' (regulator layout) or 'zone' (internal, R24)
    item                  VARCHAR NOT NULL,   -- category code / zone, or TOTAL
    registered            INTEGER,
    resolved_within_time  INTEGER,
    resolved_late         INTEGER,
    pending_month_end     INTEGER,
    pct_within_time       INTEGER,
    frozen_at             TIMESTAMP NOT NULL,
    PRIMARY KEY (year_month, cut, item)
);
"""
FIGURES = ["registered", "resolved_within_time", "resolved_late", "pending_month_end", "pct_within_time"]


def run_sql_files(con, sql_dir: Path = settings.SQL_DIR) -> list[str]:
    done = []
    for path in sorted(Path(sql_dir).glob("[0-9][0-9]_*.sql")):
        con.execute(path.read_text(encoding="utf-8"))
        done.append(path.name)
    return done


def compute_return(con, year_month: str) -> pd.DataFrame:
    frames = []
    for cut, by in (("type", "category_code"), ("zone", "zone_group")):
        t = measures.regulator_return(con, year_month, by).rename(columns={by: "item"})
        t.insert(0, "cut", cut)
        t.insert(0, "year_month", year_month)
        frames.append(t)
    out = pd.concat(frames, ignore_index=True)
    return out[["year_month", "cut", "item", *FIGURES]]


def loaded_months(con) -> list[str]:
    return [r[0] for r in con.execute(
        "SELECT DISTINCT year_month FROM fact_complaint ORDER BY 1").fetchall()]


def publish_returns(con) -> list[str]:
    """Freeze the return for every loaded month that has none yet."""
    con.execute(RETURN_SCHEMA)
    filed = {r[0] for r in con.execute("SELECT DISTINCT year_month FROM regulator_return").fetchall()}
    new = []
    for ym in loaded_months(con):
        if ym in filed:
            continue
        df = compute_return(con, ym)
        df["frozen_at"] = datetime.now()
        con.register("ret_df", df)
        con.execute("INSERT INTO regulator_return BY NAME SELECT * FROM ret_df")
        con.unregister("ret_df")
        new.append(ym)
    return new


def return_drift(con) -> pd.DataFrame:
    """Filed figures vs figures computed now. Empty means nothing has moved."""
    filed = con.execute("SELECT * EXCLUDE (frozen_at) FROM regulator_return").df()
    if filed.empty:
        return filed
    now = pd.concat([compute_return(con, ym) for ym in filed["year_month"].unique()])
    m = filed.merge(now, on=["year_month", "cut", "item"], how="outer", suffixes=("_filed", "_now"))
    changed = pd.Series(False, index=m.index)
    for c in FIGURES:
        a, b = m[f"{c}_filed"], m[f"{c}_now"]
        changed |= ~((a == b) | (a.isna() & b.isna()))
    return m[changed]


def export_returns(con, out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for (ym,) in con.execute("SELECT DISTINCT year_month FROM regulator_return ORDER BY 1").fetchall():
        p = out_dir / f"regulator_return_{ym}.csv"
        con.execute("SELECT * FROM regulator_return WHERE year_month = ? AND cut = 'type' ORDER BY item = 'TOTAL', item",
                    [ym]).df().to_csv(p, index=False)
        paths.append(p)
    return paths


def build(con) -> dict:
    n_incidents = incidents.build(con)
    files = run_sql_files(con)
    checked = schemas.check_warehouse(con)  # pandera: fail the build if a rule is broken
    new = publish_returns(con)
    return {"incidents": n_incidents, "sql_files": files, "checked": checked, "returns_frozen": new}
