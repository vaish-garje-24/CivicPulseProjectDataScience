"""Row checks: structure, valid values and sense.

Every row ends up in exactly one of two places:
  * clean  - passed every check, personal data columns removed
  * rejects - failed a check, kept with a reason code (never dropped, never fixed)

A row gets the FIRST reason it fails, in the order of REASONS below.
"""
from __future__ import annotations

import re
from datetime import datetime

import polars as pl

from pipeline import clock, settings

REASONS = {
    "MISSING_FIELD": "complaint_id, received_at, category, zone or status is empty",
    "BAD_TIMESTAMP": "received_at or closed_at is not YYYY-MM-DD HH:MM:SS",
    "OUT_OF_MONTH": "received_at is not in the month the file is for",
    "CLOSED_BEFORE_RECEIVED": "closed_at is earlier than received_at",
    "UNKNOWN_CATEGORY": "category is not in config/standards.csv",
    "UNKNOWN_ZONE": "zone is not in config/zones.csv",
    "BAD_STATUS": "status is not OPEN/CLOSED, or disagrees with closed_at",
    "DUPLICATE_IN_FILE": "complaint_id already appeared earlier in the same file",
    "DUPLICATE_OTHER_FILE": "complaint_id is already loaded from a different file",
}

REQUIRED_COLUMNS = ["complaint_id", "received_at", "closed_at", "category", "zone",
                    "ward", "channel", "status", "incident_ref"]


class StructureError(Exception):
    """The file itself is wrong (missing columns); nothing is loaded."""


def file_month(path_name: str) -> tuple[int, int]:
    m = re.search(r"(\d{4})_(\d{2})", path_name)
    if not m:
        raise StructureError(f"cannot read the month from file name {path_name!r}")
    return int(m.group(1)), int(m.group(2))


def read_raw(path) -> pl.DataFrame:
    """Read every value as text so nothing is silently converted."""
    df = pl.read_csv(path, infer_schema=False).with_columns(pl.all().fill_null(""))
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise StructureError(f"{path}: missing columns {missing}")
    return df.with_row_index("row_number", offset=1)


def check(df: pl.DataFrame, source_file: str, categories: dict[str, str],
          zones: dict[str, str], ids_in_other_files: set[str]) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Return (clean, rejects). len(clean) + len(rejects) == len(df), always."""
    year, month = file_month(source_file)
    month_start = datetime(year, month, 1)
    month_end = datetime(year + (month == 12), month % 12 + 1, 1)
    fmt = settings.TIMESTAMP_FORMAT

    d = df.with_columns(
        pl.col(c).str.strip_chars() for c in REQUIRED_COLUMNS
    ).with_columns(
        received_ts=pl.col("received_at").str.strptime(pl.Datetime("us"), fmt, strict=False),
        closed_ts=pl.col("closed_at").str.strptime(pl.Datetime("us"), fmt, strict=False),
        status_u=pl.col("status").str.to_uppercase(),
    )
    empty = lambda c: pl.col(c).is_null() | (pl.col(c) == "")  # noqa: E731

    reason = (
        pl.when(pl.any_horizontal(empty(c) for c in ["complaint_id", "received_at", "category", "zone", "status"]))
        .then(pl.lit("MISSING_FIELD"))
        .when(pl.col("received_ts").is_null() | (~empty("closed_at") & pl.col("closed_ts").is_null()))
        .then(pl.lit("BAD_TIMESTAMP"))
        .when((pl.col("received_ts") < month_start) | (pl.col("received_ts") >= month_end))
        .then(pl.lit("OUT_OF_MONTH"))
        .when(pl.col("closed_ts") < pl.col("received_ts"))
        .then(pl.lit("CLOSED_BEFORE_RECEIVED"))
        .when(~pl.col("category").is_in(list(categories)))
        .then(pl.lit("UNKNOWN_CATEGORY"))
        .when(~pl.col("zone").is_in(list(zones)))
        .then(pl.lit("UNKNOWN_ZONE"))
        .when(~pl.col("status_u").is_in(list(settings.VALID_STATUSES))
              | ((pl.col("status_u") == "CLOSED") & pl.col("closed_ts").is_null())
              | ((pl.col("status_u") == "OPEN") & pl.col("closed_ts").is_not_null()))
        .then(pl.lit("BAD_STATUS"))
        .when(pl.col("complaint_id").is_in(list(ids_in_other_files)))
        .then(pl.lit("DUPLICATE_OTHER_FILE"))
        .otherwise(None)
    )
    d = d.with_columns(reason_code=reason)

    # Among rows that pass, a repeated complaint_id keeps the first row only.
    repeated = (d.filter(pl.col("reason_code").is_null())
                .filter(~pl.col("complaint_id").is_first_distinct())["row_number"])
    d = d.with_columns(
        reason_code=pl.when(pl.col("row_number").is_in(repeated.to_list()))
        .then(pl.lit("DUPLICATE_IN_FILE")).otherwise(pl.col("reason_code"))
    )

    rejects = d.filter(pl.col("reason_code").is_not_null()).select(
        pl.lit(source_file).alias("source_file"), "row_number", "reason_code",
        "complaint_id", "received_at", "closed_at", "category", "zone", "status",
    )

    good = d.filter(pl.col("reason_code").is_null())
    clean = good.select(
        "complaint_id",
        pl.when(pl.col("incident_ref") == "").then(None).otherwise(pl.col("incident_ref")).alias("incident_ref"),
        pl.col("received_ts").alias("received_at"),
        pl.col("closed_ts").alias("closed_at"),
        pl.col("category").replace_strict(categories).alias("category_code"),
        pl.col("zone").replace_strict(zones).alias("zone_code"),
        "ward", "channel",
        pl.col("status_u").alias("status"),
        pl.lit(source_file).alias("source_file"),
    )
    clean = clean.with_columns(
        hours_24h=pl.Series([clock.hours_24h(a, b) for a, b in zip(clean["received_at"], clean["closed_at"])],
                            dtype=pl.Float64),
        hours_working=pl.Series([clock.hours_working(a, b) for a, b in zip(clean["received_at"], clean["closed_at"])],
                                dtype=pl.Float64),
    )
    assert len(clean) + len(rejects) == len(df), "every row must be loaded or set aside"
    return clean, rejects
