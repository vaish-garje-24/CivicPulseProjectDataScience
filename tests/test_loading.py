"""Acceptance points from the brief about loading and checking."""
from pipeline import build, ingest, settings


def counts(con):
    return con.execute(
        "SELECT (SELECT count(*) FROM clean_complaints), (SELECT count(*) FROM rejects)").fetchall()[0]


def test_rows_read_equals_loaded_plus_set_aside(con, raw_dir):
    runs = ingest.load_all(con, raw_dir)
    assert runs
    for r in runs:
        assert r["status"] == "loaded"
        assert r["rows_read"] == r["rows_loaded"] + r["rows_set_aside"], r["source_file"]
    # and the tables agree with the run log
    loaded, rejected = counts(con)
    assert loaded == sum(r["rows_loaded"] for r in runs)
    assert rejected == sum(r["rows_set_aside"] for r in runs)


def test_every_reject_has_a_known_reason(con, raw_dir):
    ingest.load_all(con, raw_dir)
    unknown = con.execute(
        "SELECT count(*) FROM rejects WHERE reason_code NOT IN (SELECT reason_code FROM reason_codes)"
    ).fetchall()[0][0]
    assert unknown == 0
    assert con.execute("SELECT count(*) FROM rejects").fetchall()[0][0] > 0  # dummy data has bad rows


def test_loading_a_month_twice_changes_nothing(con, raw_dir):
    ingest.load_all(con, raw_dir)
    before = counts(con)
    again = ingest.load_file(con, ingest.raw_files(raw_dir)[0])
    assert again["status"] == "skipped"
    assert counts(con) == before


def test_any_order_gives_same_result(tmp_path, raw_dir):
    a = ingest.connect(tmp_path / "a.duckdb")
    b = ingest.connect(tmp_path / "b.duckdb")
    files = ingest.raw_files(raw_dir)
    for p in files:
        ingest.load_file(a, p)
    for p in reversed(files):
        ingest.load_file(b, p)
    q = "SELECT complaint_id, received_at, closed_at, category_code, zone_code FROM clean_complaints ORDER BY 1"
    assert a.execute(q).fetchall() == b.execute(q).fetchall()
    assert counts(a) == counts(b)


def test_corrected_file_replaces_its_month(con, raw_dir):
    files = ingest.raw_files(raw_dir)
    ingest.load_all(con, raw_dir)
    lines = files[0].read_text(encoding="utf-8").splitlines(keepends=True)
    files[0].write_text("".join(lines[:-10]), encoding="utf-8")  # drop last 10 rows
    r = ingest.load_file(con, files[0])
    assert r["status"] == "reloaded"
    assert r["rows_read"] == len(lines) - 11
    n = con.execute("SELECT count(*) FROM clean_complaints WHERE source_file = ?",
                    [files[0].name]).fetchall()[0][0]
    assert n == r["rows_loaded"]


def test_no_personal_data_outside_raw_files(built):
    con = built
    tables = [r[0] for r in con.execute("SELECT table_name FROM information_schema.tables").fetchall()]
    for t in tables:
        cols = [r[0] for r in con.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name = ?", [t]).fetchall()]
        assert not set(cols) & set(settings.PII_COLUMNS), f"{t} has personal data columns"
        for c in cols:
            hits = con.execute(
                f'SELECT count(*) FROM "{t}" WHERE regexp_matches(CAST("{c}" AS VARCHAR), \'^9[0-9]{{9}}$\')'
            ).fetchall()[0][0]
            assert hits == 0, f"phone-like values in {t}.{c}"


def test_rebuild_from_raw_is_repeatable(tmp_path, raw_dir):
    results = []
    for name in ("x", "y"):
        c = ingest.connect(tmp_path / f"{name}.duckdb")
        ingest.load_all(c, raw_dir)
        build.build(c)
        results.append(c.execute(
            "SELECT year_month, view, category_code, volume, open_backlog FROM regulator_return ORDER BY 1,2,3"
        ).fetchall())
    assert results[0] == results[1]
