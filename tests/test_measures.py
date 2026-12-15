from datetime import date, datetime

import pytest

from metrics import measures
from pipeline import build, clock, ingest


def test_working_hours_clock():
    mon_9 = datetime(2026, 3, 2, 9, 0)       # Monday
    assert clock.hours_working(mon_9, datetime(2026, 3, 2, 18, 0)) == 9
    # Friday 17:00 -> Monday 10:00 = 1h Friday + 1h Monday
    assert clock.hours_working(datetime(2026, 3, 6, 17, 0), datetime(2026, 3, 9, 10, 0)) == 2
    # received at night counts from opening time
    assert clock.hours_working(datetime(2026, 3, 2, 22, 0), datetime(2026, 3, 3, 9, 30)) == 0.5
    assert clock.hours_24h(mon_9, datetime(2026, 3, 3, 9, 0)) == 24


def test_burst_main_counts_once_as_incident(built):
    con = built
    row = con.execute(
        "SELECT count(*), count(DISTINCT incident_id) FROM fact_complaint WHERE category_code = 'BURST_MAIN'"
    ).fetchall()[0]
    complaints, incidents = row
    assert complaints > incidents > 0
    assert con.execute(
        "SELECT count(*) FROM fact_incident WHERE category_code = 'BURST_MAIN'").fetchall()[0][0] == incidents


def test_both_views_report_all_measures(built):
    for view in measures.VIEWS:
        s = measures.summary(built, view, date(2026, 1, 1), date(2026, 3, 31))
        assert set(s) == set(measures.MEASURES) | {"open_backlog"}
        assert s["volume"] > 0
        assert 0 <= s["share_closed_within_allowed"] <= 1
        assert s["median_hours_to_close"] <= s["p90_hours_to_close"]


def test_volume_matches_a_plain_query(built):
    s = measures.summary(built, "complaint", date(2026, 2, 1), date(2026, 2, 28), categories=["LEAK"])
    plain = built.execute(
        "SELECT count(*) FROM fact_complaint WHERE category_code='LEAK' "
        "AND received_at >= '2026-02-01' AND received_at < '2026-03-01'").fetchall()[0][0]
    assert s["volume"] == plain


def test_zone_ranking_is_worst_first(built):
    r = measures.zone_ranking(built, "complaint", date(2026, 1, 1), date(2026, 3, 31))
    shares = r["share_closed_within_allowed"].dropna().tolist()
    assert shares == sorted(shares)


def test_regulator_return_frozen_when_later_months_load(tmp_path, raw_dir):
    con = ingest.connect(tmp_path / "freeze.duckdb")
    files = ingest.raw_files(raw_dir)
    ingest.load_file(con, files[0])
    build.build(con)
    q = "SELECT * EXCLUDE (frozen_at) FROM regulator_return WHERE year_month = '2026-01' ORDER BY view, category_code"
    first = con.execute(q).fetchall()
    for p in files[1:]:
        ingest.load_file(con, p)
    build.build(con)
    assert con.execute(q).fetchall() == first
    assert build.return_drift(con).empty


def test_bad_view_rejected(built):
    with pytest.raises(ValueError):
        measures.summary(built, "zones", date(2026, 1, 1), date(2026, 1, 31))
