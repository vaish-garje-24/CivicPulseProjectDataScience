"""One command per step.

    python -m pipeline.cli generate          # DUMMY data only, until the real files arrive
    python -m pipeline.cli ingest FILE       # load one month
    python -m pipeline.cli ingest-all        # load every file in data/raw (any order)
    python -m pipeline.cli build             # SQL tables + frozen regulator returns
    python -m pipeline.cli rebuild           # delete the warehouse and rebuild from raw files
    python -m pipeline.cli report            # run log, rejects and return drift
"""
from __future__ import annotations

import argparse
import sys

from pipeline import build, ingest, settings


def _print_run(r: dict) -> None:
    if r["status"] == "skipped":
        print(f"  {r['source_file']}: skipped (already loaded, nothing changed)")
    else:
        print(f"  {r['source_file']}: {r['status']}  read={r['rows_read']}  "
              f"loaded={r['rows_loaded']}  set_aside={r['rows_set_aside']}")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="pipeline")
    sub = p.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate")
    g.add_argument("--per-month", type=int, default=3200)
    i = sub.add_parser("ingest")
    i.add_argument("file")
    sub.add_parser("ingest-all")
    sub.add_parser("build")
    sub.add_parser("rebuild")
    sub.add_parser("report")
    a = p.parse_args(argv)

    if a.cmd == "generate":
        from pipeline import generate_dummy
        for path in generate_dummy.generate(per_month=a.per_month):
            print("  wrote", path)
        return 0

    if a.cmd == "rebuild" and settings.DB_PATH.exists():
        settings.DB_PATH.unlink()
        print(f"  deleted {settings.DB_PATH}")

    con = ingest.connect()
    if a.cmd == "ingest":
        _print_run(ingest.load_file(con, a.file))
    if a.cmd in ("ingest-all", "rebuild"):
        for r in ingest.load_all(con):
            _print_run(r)
    if a.cmd in ("build", "rebuild"):
        out = build.build(con)
        print(f"  built: {', '.join(out['sql_files'])}")
        print(f"  regulator returns frozen now: {out['returns_frozen'] or 'none (all already filed)'}")
        paths = build.export_returns(con, settings.DB_PATH.parent.parent / "returns")
        print(f"  regulator return files: {len(paths)} in {settings.DB_PATH.parent.parent / 'returns'}")
    if a.cmd == "report":
        print(con.sql("SELECT run_id, source_file, status, rows_read, rows_loaded, rows_set_aside "
                      "FROM run_log ORDER BY run_id"))
        print(con.sql("SELECT reason_code, count(*) AS rows FROM rejects GROUP BY 1 ORDER BY 2 DESC"))
        drift = build.return_drift(con)
        print("return drift:", "none" if drift.empty else f"{len(drift)} figures differ from filed returns")
    con.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
