"""One test per measure, the clocks, incidents and the frozen return (A.4, section 12)."""
from datetime import date, datetime

import polars as pl
import pytest

from metrics import measures
from pipeline import build, clock, incidents, ingest

MAR = (date(2026, 3, 1), date(2026, 3, 31))


def test_working_clock_is_10_to_1730_mon_to_sat():
    mon = datetime(2026, 3, 2, 10, 0)
    assert clock.hours_working(mon, datetime(2026, 3, 2, 17, 30), holiday_set=frozenset()) == 7.5
    # Saturday counts, Sunday does not: Sat 17:00 -> Mon 10:30 = 0.5 + 0.5
    assert clock.hours_working(datetime(2026, 3, 7, 17, 0), datetime(2026, 3, 9, 10, 30), holiday_set=frozenset()) == 1.0
    # registered at night: clock starts at 10:00
    assert clock.hours_working(datetime(2026, 3, 2, 22, 0), datetime(2026, 3, 3, 11, 0), holiday_set=frozenset()) == 1.0
    # a public holiday is not working time (R21)
    assert clock.hours_working(mon, datetime(2026, 3, 3, 17, 30), holiday_set=frozenset({date(2026, 3, 3)})) == 7.5
    assert clock.hours_24h(mon, datetime(2026, 3, 3, 10, 0)) == 24


def test_incident_rule_same_type_zone_locality_within_6_hours():
    t = lambda h: datetime(2026, 3, 1, 0, 0) + (datetime(2026, 1, 1, h) - datetime(2026, 1, 1))  # noqa: E731
    df = pl.DataFrame({
        "complaint_id": ["a", "b", "c", "d", "e"],
        "received_at": [t(8), t(10), t(13), t(15), t(9)],
        "category_code": ["LEAKAGE"] * 4 + ["NO WATER"],
        "zone_code": ["ZONE 4"] * 5,
        "locality_key": ["freeganj"] * 5,
    })
    got = dict(incidents.assign(df).iter_rows())
    assert got["a"] == got["b"] == got["c"]       # within 6 h of the first (08:00)
    assert got["d"] != got["a"]                   # 15:00 is 7 h after the first: new incident
    assert got["e"] not in (got["a"], got["d"])   # different type


def test_burst_main_counts_once_as_incident(built):
    row = built.execute("SELECT max(complaints) FROM fact_incident").fetchall()[0][0]
    assert row >= 8  # the synthetic burst mains


def test_both_views_report_every_measure(built):
    for view in measures.VIEWS:
        s = measures.summary(built, view, *MAR)
        assert set(s) == set(measures.MEASURES) | {"open_backlog"}
        assert s["registered"] >= s["resolved"] > 0
        assert 0 <= s["share_within_allowed"] <= 1
        assert s["median_hours_to_resolve"] <= s["p90_hours_to_resolve"]
    c = measures.summary(built, "complaint", *MAR)
    i = measures.summary(built, "incident", *MAR)
    assert i["registered"] < c["registered"]


def test_registered_matches_a_plain_query(built):
    s = measures.summary(built, "complaint", *MAR, categories=["LEAKAGE"])
    plain = built.execute("SELECT count(*) FROM fact_complaint WHERE category_code='LEAKAGE' AND in_measures "
                          "AND received_at >= '2026-03-01' AND received_at < '2026-04-01'").fetchall()[0][0]
    assert s["registered"] == plain


def test_billing_and_tanker_are_left_out(built):
    s = measures.summary(built, "complaint", *MAR, categories=["BILLING"])
    assert s["registered"] == 0
    loaded = built.execute("SELECT count(*) FROM fact_complaint WHERE category_code = 'BILLING'").fetchall()[0][0]
    assert loaded > 0  # identified and kept, just not measured


def test_median_and_p90_match_plain_sql(built):
    s = measures.summary(built, "complaint", *MAR)
    med, p90 = built.execute(
        "SELECT median(time_to_resolve_hours), quantile_cont(time_to_resolve_hours, 0.9) FROM fact_complaint "
        "WHERE in_measures AND received_at >= '2026-03-01' AND received_at < '2026-04-01'").fetchall()[0]
    assert s["median_hours_to_resolve"] == pytest.approx(med)
    assert s["p90_hours_to_resolve"] == pytest.approx(p90)


def test_open_backlog_is_a_snapshot(built):
    s = measures.summary(built, "complaint", *MAR)
    plain = built.execute(
        "SELECT count(*) FROM fact_complaint WHERE in_measures AND received_at < '2026-04-01' "
        "AND (resolved_at IS NULL OR resolved_at >= '2026-04-01')").fetchall()[0][0]
    assert s["open_backlog"] == plain


def test_zone_ranking_is_worst_first(built):
    r = measures.zone_ranking(built, "complaint", *MAR)
    shares = r["share_within_allowed"].dropna().tolist()
    assert shares == sorted(shares)


def test_overdue_list_is_open_and_past_time_allowed(built):
    od = measures.overdue_list(built, datetime(2026, 4, 1))
    assert (od["age_hours"] > od["hours_allowed"]).all()
    assert od["received_at"].is_monotonic_increasing
    assert not {"CONSUMER", "MOBILE"} & set(od.columns)


def test_regulator_return_adds_up(built):
    t = measures.regulator_return(built, "2026-03")
    body = t[t["category_code"] != "TOTAL"]
    assert (body["resolved_within_time"] + body["resolved_late"] + body["pending_month_end"] == body["registered"]).all()
    total = t[t["category_code"] == "TOTAL"].iloc[0]
    assert total["registered"] == body["registered"].sum()
    assert t["pct_within_time"].dropna().apply(float.is_integer).all()


def test_weekly_status_balances(built):
    w = measures.weekly_status(built, date(2026, 3, 9))
    assert (w["brought_forward"] + w["registered"] - w["resolved"] == w["pending"]).all()


def test_april_return_unchanged_after_later_months_load(tmp_path, raw_dir):
    con = ingest.connect(tmp_path / "freeze.duckdb", raw_dir)
    files = ingest.raw_files(raw_dir)
    april = [p for p in files if "2026_04" in p.name][0]
    ingest.load_file(con, april)
    build.build(con)
    q = "SELECT * EXCLUDE (frozen_at) FROM regulator_return WHERE year_month = '2026-04' ORDER BY ALL"
    first = con.execute(q).fetchall()
    for p in files:
        if p != april:
            ingest.load_file(con, p)
    build.build(con)
    assert con.execute(q).fetchall() == first
    assert build.return_drift(con).empty


def test_bad_view_rejected(built):
    with pytest.raises(ValueError):
        measures.summary(built, "zones", *MAR)


def test_leak_time_allowed_changes_on_1_april(built):
    """Client, 17 Dec (D5, D13): leak repair 48 h until 31 March 2026, 24 h after, on the 24-hour clock."""
    rows = dict(built.execute("""
        SELECT received_at >= TIMESTAMP '2026-04-01', any_value(hours_allowed) FROM fact_complaint
        WHERE category_code = 'LEAKAGE' GROUP BY 1""").fetchall())
    assert rows == {False: 48.0, True: 24.0}
    assert built.execute("SELECT clock FROM dim_category WHERE category_code = 'LEAKAGE'").fetchone()[0] == "24X7"
