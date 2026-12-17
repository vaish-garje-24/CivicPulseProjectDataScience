"""Acceptance points 1, 2, 6, 7, 8 (BRD section 12)."""
from pipeline import build, ingest


def counts(con):
    return con.execute(
        "SELECT (SELECT count(*) FROM clean_complaints), (SELECT count(*) FROM rejects)").fetchall()[0]


def test_rows_read_equals_loaded_plus_set_aside(con, raw_dir):
    runs = ingest.load_all(con, raw_dir)
    assert len(runs) == 3
    for r in runs:
        assert r["status"] == "loaded"
        assert r["rows_read"] == r["rows_loaded"] + r["rows_set_aside"], r["source_file"]
    loaded, rejected = counts(con)
    assert loaded == sum(r["rows_loaded"] for r in runs)
    assert rejected == sum(r["rows_set_aside"] for r in runs)
    assert rejected > 0  # the synthetic files carry the same faults as the real ones


def test_loading_a_month_twice_changes_nothing(con, raw_dir):
    ingest.load_all(con, raw_dir)
    before = counts(con)
    again = ingest.load_file(con, ingest.raw_files(raw_dir)[0])
    assert again["status"] == "skipped"
    assert counts(con) == before


def test_any_order_gives_same_result(tmp_path, raw_dir):
    a = ingest.connect(tmp_path / "a.duckdb", raw_dir)
    b = ingest.connect(tmp_path / "b.duckdb", raw_dir)
    files = ingest.raw_files(raw_dir)
    for p in files:
        ingest.load_file(a, p)
    for p in reversed(files):
        ingest.load_file(b, p)
    build.build(a)
    build.build(b)
    q = "SELECT complaint_id, incident_id, received_at, resolved_at, category_code, zone_code FROM fact_complaint ORDER BY 1"
    assert a.execute(q).fetchall() == b.execute(q).fetchall()


def test_corrected_file_replaces_its_month(con, raw_dir):
    files = ingest.raw_files(raw_dir)
    ingest.load_all(con, raw_dir)
    lines = files[0].read_text(encoding="utf-8").splitlines(keepends=True)
    files[0].write_text("".join(lines[:-10]), encoding="utf-8")
    r = ingest.load_file(con, files[0])
    assert r["status"] == "reloaded"
    assert r["rows_read"] == len(lines) - 11
    n = con.execute("SELECT count(*) FROM clean_complaints WHERE source_file = ?", [files[0].name]).fetchall()[0][0]
    assert n == r["rows_loaded"]


def test_no_name_or_phone_outside_raw_files(built):
    con = built
    tables = [r[0] for r in con.execute("SELECT table_name FROM information_schema.tables").fetchall()]
    for t in tables:
        info = con.execute(
            "SELECT column_name, data_type FROM information_schema.columns WHERE table_name = ?", [t]).fetchall()
        cols = [c for c, _ in info]
        assert not {c.upper() for c in cols} & {"CONSUMER", "MOBILE"}, f"{t} has personal data columns"
        for c in [c for c, dtype in info if dtype == "VARCHAR" and not c.endswith("sha256")]:  # hex hashes
            hits = con.execute(
                f'SELECT count(*) FROM "{t}" WHERE regexp_matches(CAST("{c}" AS VARCHAR), \'(^|[^0-9])[6-9][0-9]{{9}}([^0-9]|$)\')'
            ).fetchall()[0][0]
            assert hits == 0, f"phone-like values in {t}.{c}"


def test_september_utc_file_is_shifted(built):
    shifted = built.execute(
        "SELECT count(*) FROM clean_complaints WHERE source_file LIKE '%2026_09%' AND corrections LIKE '%TIMEZONE_SHIFT%'"
    ).fetchall()[0][0]
    total = built.execute("SELECT count(*) FROM clean_complaints WHERE source_file LIKE '%2026_09%'").fetchall()[0][0]
    assert shifted == total > 0


def test_rebuild_from_raw_is_repeatable(tmp_path, raw_dir):
    results = []
    for name in ("x", "y"):
        c = ingest.connect(tmp_path / f"{name}.duckdb", raw_dir)
        ingest.load_all(c, raw_dir)
        build.build(c)
        results.append(c.execute("SELECT * EXCLUDE (frozen_at) FROM regulator_return ORDER BY ALL").fetchall())
    assert results[0] == results[1]
