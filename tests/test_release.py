"""Release checks: review queries match the dashboard, pandera schemas, notes and findings."""
import math
import re
from datetime import date
from pathlib import Path

import pandas as pd
import pandera.errors
import pytest

from metrics import measures
from pipeline import schemas

ROOT = Path(__file__).resolve().parents[1]
START, END = date(2025, 11, 1), date(2026, 10, 31)


def review_queries() -> dict[str, str]:
    text = (ROOT / "docs" / "review_queries.sql").read_text(encoding="utf-8")
    parts = re.split(r"^-- (R\d)\.", text, flags=re.M)[1:]
    return {parts[i]: parts[i + 1].split("\n", 1)[1] for i in range(0, len(parts), 2)}


def close(a, b):
    return (pd.isna(a) and pd.isna(b)) or math.isclose(float(a), float(b), rel_tol=1e-9)


def test_review_query_headline_matches_dashboard(built):
    got = built.execute(review_queries()["R1"]).df().iloc[0]
    want = measures.summary(built, "complaint", START, END)
    for k in ("registered", "resolved", "median_hours_to_resolve", "p90_hours_to_resolve", "share_within_allowed"):
        assert close(got[k], want[k]), k


def test_review_query_leak_ranking_matches_dashboard(built):
    got = built.execute(review_queries()["R2"]).df()
    want = measures.zone_ranking(built, "complaint", START, END, categories=["LEAKAGE"])
    # Zones with equal figures may swap places, so compare zone by zone.
    m = got.merge(want, on="zone_group", suffixes=("_sql", "_dash"))
    assert len(m) == len(got) == len(want)
    for _, r in m.iterrows():
        assert close(r["share_within_allowed_sql"], r["share_within_allowed_dash"]), r["zone_group"]
        assert close(r["resolved_sql"], r["resolved_dash"]), r["zone_group"]
    assert got["share_within_allowed"].iloc[0] == want["share_within_allowed"].min()


def test_review_query_incidents_and_backlog_match_dashboard(built):
    q = review_queries()
    inc = built.execute(q["R3"]).df().iloc[0]
    want = measures.summary(built, "incident", START, END)
    assert close(inc["registered"], want["registered"])
    assert close(inc["share_within_allowed"], want["share_within_allowed"])
    backlog = built.execute(q["R4"]).df().iloc[0]["open_backlog"]
    assert backlog == measures.summary(built, "complaint", START, END)["open_backlog"]


def test_pandera_passes_on_a_good_build(built):
    out = schemas.check_warehouse(built)
    assert out["fact_complaint"] > 0 and out["fact_incident"] > 0


def test_pandera_catches_a_closed_before_opened_row(built):
    df = built.execute("SELECT * FROM fact_complaint").df()
    df.loc[df["is_resolved"].idxmax(), "resolved_at"] = df["received_at"].min() - pd.Timedelta(days=1)
    with pytest.raises(pandera.errors.SchemaError):
        schemas.COMPLAINT.validate(df)


def test_notes_balance_and_hold_no_personal_data(built, tmp_path):
    from reports import notes
    run_logs, note = notes.write(built, tmp_path)
    logs = pd.read_csv(run_logs)
    assert logs["balances"].all()
    text = note.read_text(encoding="utf-8")
    assert "Every row is accounted for" in text
    phones = re.findall(r"\b[6-9]\d{9}\b", text + run_logs.read_text(encoding="utf-8"))
    assert phones == []


def test_findings_report_has_answer_three_recommendations_and_at_most_six_charts(built, tmp_path):
    from reports import findings
    html = findings.write(built, tmp_path).read_text(encoding="utf-8")
    assert "The answer" in html
    assert html.count("<li><b>") == 3
    assert 0 < html.count("vegaEmbed(") <= 6
