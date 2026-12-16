"""Change request: tanker log loads like the register and feeds the summer note."""
from pipeline import tankers

LOG = """Dispatch Date,Zone,No of Tankers
05-04-2026,ZONE 4,3
06/04/2026,Z-04,2
2026-05-10,Zone 9,1
,ZONE 2,1
31-02-2026,ZONE 1,1
10-05-2026,ZONE 99,2
11-05-2026,ZONE 3,zero
"""


def test_tanker_log_balances_and_sets_aside_with_reasons(built, tmp_path):
    f = tmp_path / "KJSL_tanker_log.csv"
    f.write_text(LOG, encoding="utf-8")
    run = tankers.load_file(built, f)
    assert run["rows_read"] == 7 == run["rows_loaded"] + run["rows_set_aside"]
    assert run["rows_loaded"] == 3
    reasons = sorted(r[0] for r in built.execute("SELECT reason_code FROM tanker_rejects").fetchall())
    assert reasons == ["BAD_COUNT", "BAD_DATE", "MISSING_FIELD", "UNKNOWN_ZONE"]


def test_reloading_the_tanker_log_does_not_double_count(built, tmp_path):
    f = tmp_path / "KJSL_tanker_log.csv"
    f.write_text(LOG, encoding="utf-8")
    tankers.load_file(built, f)
    tankers.load_file(built, f)
    assert built.execute("SELECT sum(tankers) FROM fact_tanker").fetchone()[0] == 6


def test_summer_note_joins_tankers_to_no_water_complaints(built, tmp_path):
    f = tmp_path / "KJSL_tanker_log.csv"
    f.write_text(LOG, encoding="utf-8")
    tankers.load_file(built, f)
    note = tankers.summer_note(built).set_index("zone_group")
    assert note.loc["Zone 4", "tankers_sent"] == 5
    want = built.execute("""SELECT count(*) FROM fact_complaint WHERE in_measures AND category_code='NO WATER'
                            AND zone_group='Zone 4' AND received_at >= '2026-04-01' AND received_at < '2026-07-01'""").fetchone()[0]
    assert note.loc["Zone 4", "no_water_complaints"] == want
