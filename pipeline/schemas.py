"""pandera checks on the finished warehouse tables (Annexure A.1: pandera for checks).

Row checks in pipeline/validate.py decide what is loaded and what is set
aside. These schemas are the second line: after every build they prove the
tables the dashboard reads still keep the rules, and fail the build if not.
"""
from __future__ import annotations

import pandera.pandas as pa
from pandera.pandas import Check, Column

from pipeline import settings

_BASE = {
    "received_at": Column("datetime64[us]", nullable=False, coerce=True),
    "resolved_at": Column("datetime64[us]", nullable=True, coerce=True),
    "is_resolved": Column(bool),
    "category_code": Column(str, nullable=False),
    "in_measures": Column(bool),
    "zone_code": Column(str, nullable=False),
    "zone_group": Column(str, nullable=False),
    "time_to_resolve_hours": Column(float, Check.ge(0), nullable=True),
    "resolved_within_allowed": Column("boolean", nullable=True, coerce=True),
}

_RULES = [
    Check(lambda d: d["resolved_at"].isna() | (d["resolved_at"] >= d["received_at"]),
          error="closed before opened"),
    Check(lambda d: d["is_resolved"] == d["resolved_at"].notna(), error="is_resolved disagrees with resolved_at"),
    Check(lambda d: d["time_to_resolve_hours"].isna() == d["resolved_at"].isna(),
          error="time to resolve must exist exactly when the item is resolved"),
    Check(lambda d: ~d.columns.isin(settings.PII_COLUMNS).any(), element_wise=False,
          error="personal data column found outside the raw files"),
]

COMPLAINT = pa.DataFrameSchema({"complaint_id": Column(str, unique=True, nullable=False), **_BASE},
                               checks=_RULES, strict=False)
INCIDENT = pa.DataFrameSchema({"incident_id": Column(str, unique=True, nullable=False),
                               "complaints": Column(int, Check.ge(1)), **_BASE},
                              checks=_RULES, strict=False)


def check_warehouse(con) -> dict:
    """Validate both fact tables. Raises pandera.errors.SchemaError on a broken rule."""
    out = {}
    for table, schema in (("fact_complaint", COMPLAINT), ("fact_incident", INCIDENT)):
        df = con.execute(f"SELECT * FROM {table}").df()
        schema.validate(df)
        out[table] = len(df)
    return out
