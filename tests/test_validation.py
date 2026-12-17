"""One test per validation rule and per correction (Annexure A.4)."""
import polars as pl
import pytest

from pipeline import validate

TYPE_MAP = {"LEAKAGE": "LEAKAGE", "LEAK": "LEAKAGE", "NO WATER": "NO WATER", "BILLING": "BILLING"}
ZONES = {"ZONE 4", "ZONE 7A", "UNALLOCATED"}
CLOCKS = {"LEAKAGE": "WORKING", "NO WATER": "24X7"}
FILE = "KJSL_complaints_2026_03.csv"
GOOD = dict(COMP_NO="KJ1", REG_DT="14-03-2026 08:12", CLOSE_DT="18-03-2026 17:40", COMP_TYPE="LEAKAGE",
            ZONE="ZONE 4", STATUS="CLOSED", SOURCE="PHONE", CONSUMER="A. Name", MOBILE="9000000000",
            LOCALITY="Freeganj", RESOLVED_DT=None)


def run(*rows, other_ids=(), shift=0, file=FILE):
    df = pl.DataFrame([{**GOOD, **r} for r in rows], schema={k: pl.Utf8 for k in GOOD}).with_row_index("row_number", 1)
    return validate.check(df, file, TYPE_MAP, ZONES, CLOCKS, set(other_ids), shift)


def reason(**row):
    clean, rejects = run(row)
    return rejects["reason_code"][0] if len(rejects) else None


def test_good_row_loads():
    clean, rejects = run({})
    assert len(clean) == 1 and len(rejects) == 0


@pytest.mark.parametrize("row,code", [
    ({"COMP_NO": ""}, "MISSING_FIELD"),
    ({"REG_DT": None}, "MISSING_FIELD"),
    ({"COMP_TYPE": "TEST"}, "TEST_ROW"),
    ({"REG_DT": "March 14 2026"}, "BAD_TIMESTAMP"),
    ({"CLOSE_DT": "15.03.2026"}, "BAD_TIMESTAMP"),
    ({"REG_DT": "14-02-2026 08:12", "CLOSE_DT": "15-02-2026 08:12"}, "OUT_OF_MONTH"),
    ({"COMP_TYPE": "STREET LIGHT"}, "UNKNOWN_CATEGORY"),
    ({"ZONE": "ZONE 99"}, "UNKNOWN_ZONE"),
    ({"CLOSE_DT": "13-03-2026 22:10"}, "CLOSED_BEFORE_OPENED"),
    ({"STATUS": "OPEN"}, "BAD_STATUS"),
    ({"STATUS": "CLOSED", "CLOSE_DT": None}, "BAD_STATUS"),
    ({"STATUS": "PENDING"}, "BAD_STATUS"),
    ({"CLOSE_DT": "15-03-2026 17:40"}, "RESOLVED_BEFORE_OPENED"),
    ({"CLOSE_DT": "20-03-2026 17:40", "RESOLVED_DT": "13-03-2026 10:00"},
     "RESOLVED_BEFORE_OPENED"),
    ({"CLOSE_DT": "20-03-2026 17:40", "RESOLVED_DT": "17.03.2026"},
     "BAD_TIMESTAMP"),
])
def test_each_rule_sets_the_row_aside(row, code):
    assert reason(**row) == code


def test_duplicate_copy_and_second_channel():
    clean, rejects = run({}, {}, {"SOURCE": "APP"})
    assert len(clean) == 1
    assert sorted(rejects["reason_code"]) == ["DUPLICATE_CHANNEL", "DUPLICATE_COPY"]


def test_duplicate_from_other_file():
    assert run({}, other_ids={"KJ1"})[1]["reason_code"][0] == "DUPLICATE_OTHER_FILE"


def test_three_timestamp_formats_parse_the_same():
    clean, _ = run({"COMP_NO": "a", "REG_DT": "14-03-2026 09:00"},
                   {"COMP_NO": "b", "REG_DT": "14/03/26 09:00 AM"},
                   {"COMP_NO": "c", "REG_DT": "2026-03-14T09:00:00"})
    assert clean["received_at"].n_unique() == 1


@pytest.mark.parametrize("raw,code", [("Z-04", "ZONE 4"), ("Zone 4", "ZONE 4"), ("ZONE-4", "ZONE 4"),
                                      ("zone 7a", "ZONE 7A"), ("", "UNALLOCATED"), (None, "UNALLOCATED")])
def test_zone_forms(raw, code):
    assert validate.normalise_zone(raw) == code


def test_blank_zone_loads_as_unallocated_with_stated_correction():
    clean, rejects = run({"ZONE": None})
    assert len(rejects) == 0
    assert clean["zone_code"][0] == "UNALLOCATED"
    assert "ZONE_UNALLOCATED" in clean["corrections"][0]


def test_spelling_and_case_corrections_are_stated():
    clean, _ = run({"COMP_TYPE": "Leak", "STATUS": "closed"})
    assert clean["category_code"][0] == "LEAKAGE"
    assert set(clean["corrections"][0].split(";")) >= {"TYPE_SPELLING", "STATUS_CASE"}


def test_timezone_shift_is_applied_and_stated():
    clean, _ = run({"REG_DT": "14-03-2026 03:30", "CLOSE_DT": "17-03-2026 04:30"}, shift=330)
    assert clean["received_at"][0].hour == 9
    assert "TIMEZONE_SHIFT" in clean["corrections"][0]


def test_personal_data_is_not_copied():
    clean, rejects = run({}, {"COMP_TYPE": "TEST", "COMP_NO": "KJ2"})
    for frame in (clean, rejects):
        assert not {"CONSUMER", "MOBILE"} & set(frame.columns)
        assert "9000000000" not in str(frame.to_dicts())


def test_every_row_is_accounted_for():
    rows = [{}, {"COMP_TYPE": "TEST", "COMP_NO": "2"}, {"COMP_NO": "3", "ZONE": None}, {}]
    clean, rejects = run(*rows)
    assert len(clean) + len(rejects) == 4


def test_clock_stops_at_resolved_dt_when_given():
    clean, rejects = run({"REG_DT": "14-04-2026 08:12", "CLOSE_DT": "20-04-2026 17:40",
                          "RESOLVED_DT": "15-04-2026 09:00"}, file="KJSL_complaints_2026_04.csv")
    assert len(rejects) == 0
    assert str(clean["resolved_at"][0]) == "2026-04-15 09:00:00"
    assert str(clean["system_closed_at"][0]) == "2026-04-20 17:40:00"
    assert "RESOLVED_FROM_CLOSE" not in (clean["corrections"][0] or "")


def test_before_april_resolved_is_close_minus_three_days_and_stated():
    clean, _ = run({})
    assert str(clean["resolved_at"][0]) == "2026-03-15 17:40:00"
    assert "RESOLVED_FROM_CLOSE" in clean["corrections"][0]
