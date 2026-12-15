"""Elapsed time on the client's two clocks (R19).

24X7 clock: plain elapsed hours (sewer overflow, no water, contaminated water).
WORKING clock: only 10:00-17:30, Monday to Saturday, not on public holidays.
"""
from __future__ import annotations

import csv
from datetime import date, datetime, timedelta
from functools import lru_cache

from pipeline import settings


@lru_cache(maxsize=1)
def holidays() -> frozenset[date]:
    path = settings.CONFIG_DIR / "holidays.csv"
    if not path.exists():
        return frozenset()
    with path.open(encoding="utf-8") as f:
        return frozenset(date.fromisoformat(r["date"]) for r in csv.DictReader(f) if r.get("date"))


def hours_24h(start: datetime | None, end: datetime | None) -> float | None:
    if start is None or end is None:
        return None
    return max((end - start).total_seconds(), 0) / 3600


def hours_working(start: datetime | None, end: datetime | None,
                  workdays=settings.WORKDAYS, day_start=settings.WORK_START,
                  day_end=settings.WORK_END, holiday_set=None) -> float | None:
    if start is None or end is None:
        return None
    if end <= start:
        return 0.0
    off = holidays() if holiday_set is None else holiday_set
    total = 0.0
    day = start.date()
    while day <= end.date():
        if day.weekday() in workdays and day not in off:
            s = max(start, datetime.combine(day, day_start))
            e = min(end, datetime.combine(day, day_end))
            if e > s:
                total += (e - s).total_seconds()
        day += timedelta(days=1)
    return total / 3600


def elapsed(clock: str, start, end) -> float | None:
    return hours_working(start, end) if clock == "WORKING" else hours_24h(start, end)
