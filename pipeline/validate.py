"""Row checks for the KJSL complaint register (BRD 7.2, R4-R6).

Every row ends up in exactly one place:
  * loaded            - passed every check
  * loaded, corrected - passed after a stated, rule-based correction (listed in
                        the `corrections` column; see docs/decision_log.md)
  * set aside         - failed a check; kept in `rejects` with a reason code.
                        Never dropped, never silently fixed.

A row gets the FIRST reason it fails, in the order of REASONS.
Personal data (CONSUMER, MOBILE) is never copied out of the raw file.
"""
from __future__ import annotations

import re
from datetime import datetime

import polars as pl

from pipeline import clock, settings

REASONS = {
    "MISSING_FIELD": "COMP_NO, REG_DT, COMP_TYPE or STATUS is empty",
    "TEST_ROW": "COMP_TYPE is TEST: not a complaint (BRD rule 6)",
    "BAD_TIMESTAMP": "REG_DT, CLOSE_DT or RESOLVED_DT is in none of the three known formats",
    "OUT_OF_MONTH": "registered outside the month the file is for (BRD rule 1)",
    "UNKNOWN_CATEGORY": "COMP_TYPE does not map to a known category (config/type_map.csv)",
    "UNKNOWN_ZONE": "ZONE is filled in but is not a known zone (config/zones.csv)",
    "CLOSED_BEFORE_OPENED": "CLOSE_DT is earlier than REG_DT",
    "RESOLVED_BEFORE_OPENED": "time resolved (RESOLVED_DT, or CLOSE_DT minus 3 days where RESOLVED_DT is absent) "
                              "is earlier than REG_DT; set aside for the client to check (D2)",
    "BAD_STATUS": "STATUS unknown, or OPEN/IN PROGRESS with a close time, or RESOLVED/CLOSED without one",
    "DUPLICATE_COPY": "exact copy of an earlier row with the same COMP_NO in this file",
    "DUPLICATE_CHANNEL": "same COMP_NO logged again through another channel: one complaint (BRD rule 7)",
    "DUPLICATE_OTHER_FILE": "COMP_NO already loaded from a different monthly file",
}

CORRECTIONS = {
    "ZONE_UNALLOCATED": "blank ZONE reported under Unallocated (BRD rule 5)",
    "ZONE_FORMAT": "zone written as Z-04 / Zone 4 / ZONE-4 standardised to ZONE 4",
    "TYPE_SPELLING": "COMP_TYPE spelling mapped to its category (config/type_map.csv)",
    "STATUS_CASE": "STATUS upper-cased",
    "TIMEZONE_SHIFT": "file exported in UTC; shifted to IST (config/file_corrections.csv)",
    "RESOLVED_FROM_CLOSE": "no RESOLVED_DT (before April 2026): time resolved taken as CLOSE_DT minus 3 days (D2)",
}

REQUIRED = ["COMP_NO", "REG_DT", "CLOSE_DT", "COMP_TYPE", "ZONE", "STATUS", "SOURCE", "LOCALITY"]
RAW_KEEP = ["COMP_NO", "REG_DT", "CLOSE_DT", "COMP_TYPE", "ZONE", "STATUS", "SOURCE", "LOCALITY"]
ZONE_RE = re.compile(r"^(?:ZONE|Z)?0*(\d{1,2})([AB]?)$")


class StructureError(Exception):
    """The file itself is wrong (missing columns); nothing is loaded."""


def file_month(name: str) -> tuple[int, int]:
    m = re.search(r"(\d{4})_(\d{2})", name)
    if not m:
        raise StructureError(f"cannot read the month from file name {name!r}")
    return int(m.group(1)), int(m.group(2))


def read_raw(path) -> pl.DataFrame:
    """Read every value as text, so nothing is converted behind our back."""
    df = pl.read_csv(path, infer_schema=False)
    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        raise StructureError(f"{path}: missing columns {missing}")
    return df.with_row_index("row_number", offset=1)


def normalise_zone(raw: str | None) -> str | None:
    """'' -> UNALLOCATED; 'Z-04' / 'Zone 4' / 'ZONE-4' -> 'ZONE 4'; junk -> None."""
    if raw is None or raw.strip() == "":
        return settings.UNALLOCATED
    key = re.sub(r"[^0-9A-Z]", "", raw.upper())
    m = ZONE_RE.match(key)
    return f"ZONE {int(m.group(1))}{m.group(2)}" if m else None


def locality_key(raw: str | None) -> str | None:
    return re.sub(r"[^a-z]", "", raw.lower()) if raw else None


def _parse_ts(col: str) -> pl.Expr:
    s = pl.col(col)
    return pl.coalesce([s.str.strptime(pl.Datetime("us"), f, strict=False) for f in settings.TIMESTAMP_FORMATS])


def check(df: pl.DataFrame, source_file: str, type_map: dict[str, str], zones: set[str],
          clocks: dict[str, str], ids_in_other_files: set[str], shift_minutes: int = 0
          ) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Return (clean, rejects). len(clean) + len(rejects) == len(df), always."""
    year, month = file_month(source_file)
    m_start = datetime(year, month, 1)
    m_end = datetime(year + (month == 12), month % 12 + 1, 1)
    shift = pl.duration(minutes=shift_minutes)

    if "RESOLVED_DT" not in df.columns:
        df = df.with_columns(RESOLVED_DT=pl.lit(None, dtype=pl.Utf8))
    d = df.with_columns(pl.col(c).str.strip_chars() for c in REQUIRED + ["RESOLVED_DT"]).with_columns(
        reg=_parse_ts("REG_DT") + shift,
        close=_parse_ts("CLOSE_DT") + shift,
        res_given=_parse_ts("RESOLVED_DT") + shift,
        type_key=pl.col("COMP_TYPE").str.to_uppercase().str.replace_all(r"\s+", " "),
        status_u=pl.col("STATUS").str.to_uppercase(),
        zone_code=pl.col("ZONE").map_elements(normalise_zone, return_dtype=pl.Utf8, skip_nulls=False),
    ).with_columns(
        category_code=pl.col("type_key").replace_strict(type_map, default=None),
    )
    empty = lambda c: pl.col(c).is_null() | (pl.col(c) == "")  # noqa: E731
    has_close = ~empty("CLOSE_DT")
    has_res = ~empty("RESOLVED_DT")
    # Clock stop = RESOLVED (client, 17 Dec). Before April 2026 there is no RESOLVED_DT,
    # so CLOSE_DT minus the system's three-day timer is used instead (D2).
    d = d.with_columns(resolved=pl.when(has_close).then(
        pl.coalesce("res_given", pl.col("close") - pl.duration(days=settings.CLOSE_TIMER_DAYS))))

    reason = (
        pl.when(pl.any_horizontal(empty(c) for c in ["COMP_NO", "REG_DT", "COMP_TYPE", "STATUS"]))
        .then(pl.lit("MISSING_FIELD"))
        .when(pl.col("type_key") == "TEST").then(pl.lit("TEST_ROW"))
        .when(pl.col("reg").is_null() | (has_close & pl.col("close").is_null())
              | (has_res & pl.col("res_given").is_null())).then(pl.lit("BAD_TIMESTAMP"))
        .when((pl.col("reg") < m_start) | (pl.col("reg") >= m_end)).then(pl.lit("OUT_OF_MONTH"))
        .when(pl.col("category_code").is_null()).then(pl.lit("UNKNOWN_CATEGORY"))
        .when(pl.col("zone_code").is_null() | ~pl.col("zone_code").is_in(list(zones))).then(pl.lit("UNKNOWN_ZONE"))
        .when(pl.col("close") < pl.col("reg")).then(pl.lit("CLOSED_BEFORE_OPENED"))
        .when(~pl.col("status_u").is_in(list(settings.OPEN_STATUSES | settings.DONE_STATUSES))
              | (pl.col("status_u").is_in(list(settings.OPEN_STATUSES)) & has_close)
              | (pl.col("status_u").is_in(list(settings.DONE_STATUSES)) & ~has_close)).then(pl.lit("BAD_STATUS"))
        .when(pl.col("resolved") < pl.col("reg")).then(pl.lit("RESOLVED_BEFORE_OPENED"))
        .when(pl.col("COMP_NO").is_in(list(ids_in_other_files))).then(pl.lit("DUPLICATE_OTHER_FILE"))
        .otherwise(None)
    )
    d = d.with_columns(reason_code=reason)

    # One complaint per COMP_NO: the first passing row is kept; later rows are copies or second channels.
    passing = d.filter(pl.col("reason_code").is_null())
    first = passing.filter(pl.col("COMP_NO").is_first_distinct()).select(
        "COMP_NO", pl.concat_str(RAW_KEEP, separator="|", ignore_nulls=True).alias("first_sig"))
    later = passing.filter(~pl.col("COMP_NO").is_first_distinct()).join(first, on="COMP_NO").select(
        "row_number",
        pl.when(pl.concat_str(RAW_KEEP, separator="|", ignore_nulls=True) == pl.col("first_sig"))
        .then(pl.lit("DUPLICATE_COPY")).otherwise(pl.lit("DUPLICATE_CHANNEL")).alias("dup_reason"))
    d = d.join(later, on="row_number", how="left").with_columns(
        reason_code=pl.coalesce("reason_code", "dup_reason")).sort("row_number")

    rejects = d.filter(pl.col("reason_code").is_not_null()).select(
        pl.lit(source_file).alias("source_file"), "row_number", "reason_code",
        pl.col("COMP_NO").alias("complaint_id"), pl.col("REG_DT").alias("reg_dt_raw"),
        pl.col("CLOSE_DT").alias("close_dt_raw"), pl.col("COMP_TYPE").alias("comp_type_raw"),
        pl.col("ZONE").alias("zone_raw"), pl.col("STATUS").alias("status_raw"),
    )

    good = d.filter(pl.col("reason_code").is_null())
    corrections = pl.concat_str([
        pl.when(empty("ZONE")).then(pl.lit("ZONE_UNALLOCATED")),
        pl.when(~empty("ZONE") & (pl.col("ZONE") != pl.col("zone_code"))).then(pl.lit("ZONE_FORMAT")),
        pl.when(pl.col("COMP_TYPE") != pl.col("category_code")).then(pl.lit("TYPE_SPELLING")),
        pl.when(pl.col("STATUS") != pl.col("status_u")).then(pl.lit("STATUS_CASE")),
        pl.lit("TIMEZONE_SHIFT") if shift_minutes else pl.lit(None, dtype=pl.Utf8),
        pl.when(has_close & ~has_res).then(pl.lit("RESOLVED_FROM_CLOSE")),
    ], separator=";", ignore_nulls=True)
    clean = good.select(
        pl.col("COMP_NO").alias("complaint_id"),
        pl.col("reg").alias("received_at"),
        pl.col("resolved").alias("resolved_at"),
        pl.col("close").alias("system_closed_at"),
        "category_code", "zone_code",
        pl.col("LOCALITY").map_elements(locality_key, return_dtype=pl.Utf8).alias("locality_key"),
        pl.col("LOCALITY").alias("locality_raw"),
        pl.col("SOURCE").alias("channel"),
        pl.col("status_u").alias("status"),
        pl.when(corrections == "").then(None).otherwise(corrections).alias("corrections"),
        pl.lit(source_file).alias("source_file"),
    )
    hours = [clock.elapsed(clocks.get(c, "24X7"), a, b)
             for c, a, b in zip(clean["category_code"], clean["received_at"], clean["resolved_at"])]
    clean = clean.with_columns(hours_to_resolve=pl.Series(hours, dtype=pl.Float64))
    assert len(clean) + len(rejects) == len(df), "every row must be loaded or set aside"
    return clean, rejects
