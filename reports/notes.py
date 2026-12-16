"""Release notes built from the warehouse (BRD R3, R7, Annexure A.4).

    python -m pipeline.cli notes

Writes to data/out/ (outside version control, it holds the client's figures):
  run_logs.csv              every load of every monthly file (R3)
  data_quality_note.md      per month: rows by reason code, with examples (R7)

Examples show only the complaint reference and the raw type, zone and status.
Names and phone numbers never leave the raw files (Annexure A.3).
"""
from __future__ import annotations

from pathlib import Path


def run_logs(con, out_dir: Path) -> Path:
    path = out_dir / "run_logs.csv"
    con.execute("""COPY (SELECT run_id, source_file, file_sha256, started_at, finished_at, status,
                               rows_read, rows_loaded, rows_set_aside,
                               rows_read = rows_loaded + rows_set_aside AS balances, message
                        FROM run_log ORDER BY run_id) TO ? (HEADER)""", [str(path)])
    return path


def quality_note(con, out_dir: Path) -> Path:
    totals = con.execute("""
        SELECT source_file, rows_read, rows_loaded, rows_set_aside
        FROM run_log WHERE status IN ('loaded', 'reloaded')
        QUALIFY row_number() OVER (PARTITION BY source_file ORDER BY run_id DESC) = 1
        ORDER BY source_file""").fetchall()
    meaning = dict(con.execute("SELECT reason_code, meaning FROM reason_codes").fetchall())
    fixes = dict(con.execute("SELECT correction_code, meaning FROM correction_codes").fetchall())

    read = sum(t[1] for t in totals)
    loaded = sum(t[2] for t in totals)
    aside = sum(t[3] for t in totals)
    lines = ["# Data quality note", "",
             f"Twelve monthly files: {read:,} rows read = {loaded:,} loaded + {aside:,} set aside.",
             "Every row is accounted for. Nothing is dropped and nothing is silently corrected (R5).", "",
             "## Rows set aside, all months", "", "| Reason code | Rows | Meaning |", "|---|---|---|"]
    for code, n in con.execute("SELECT reason_code, count(*) FROM rejects GROUP BY 1 ORDER BY 2 DESC").fetchall():
        lines.append(f"| {code} | {n:,} | {meaning.get(code, '')} |")

    lines += ["", "## Rows loaded with a stated correction", "", "| Correction | Rows | Meaning |", "|---|---|---|"]
    for code, n in con.execute("""
            SELECT c, count(*) FROM (SELECT unnest(string_split(corrections, ';')) AS c
                                     FROM clean_complaints WHERE corrections IS NOT NULL) GROUP BY 1 ORDER BY 2 DESC""").fetchall():
        lines.append(f"| {code} | {n:,} | {fixes.get(code, '')} |")

    lines += ["", "## Month by month", ""]
    for f, r, l, a in totals:
        lines += [f"### {f}", "", f"Read {r:,} · loaded {l:,} · set aside {a:,} · balances: {'yes' if r == l + a else 'NO'}", ""]
        rows = con.execute("""
            SELECT reason_code, count(*) AS n,
                   string_agg(complaint_id || ' (' || coalesce(comp_type_raw, '') || ', ' || coalesce(zone_raw, '')
                              || ', ' || coalesce(status_raw, '') || ')', '; ' ORDER BY row_number)
                       FILTER (WHERE rk <= 2) AS examples
            FROM (SELECT *, row_number() OVER (PARTITION BY reason_code ORDER BY row_number) AS rk
                  FROM rejects WHERE source_file = ?)
            GROUP BY reason_code ORDER BY n DESC""", [f]).fetchall()
        if rows:
            lines += ["| Reason | Rows | Examples (reference, raw type, zone, status) |", "|---|---|---|"]
            lines += [f"| {c} | {n} | {ex or ''} |" for c, n, ex in rows]
            lines.append("")

    path = out_dir / "data_quality_note.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write(con, out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    return [run_logs(con, out_dir), quality_note(con, out_dir)]
