"""Elapsed time on the two clocks the client uses.

24h clock: plain elapsed hours.
Working clock: only hours inside the working day on working days count.
"""
from __future__ import annotations

from datetime import datetime, time, timedelta

from pipeline import settings


def hours_24h(start: datetime | None, end: datetime | None) -> float | None:
    if start is None or end is None:
        return None
    return max((end - start).total_seconds(), 0) / 3600


def hours_working(start: datetime | None, end: datetime | None,
                  workdays=settings.WORKDAYS,
                  open_hour: int = settings.WORK_START_HOUR,
                  close_hour: int = settings.WORK_END_HOUR) -> float | None:
    if start is None or end is None:
        return None
    if end <= start:
        return 0.0
    total = 0.0
    day = start.date()
    while day <= end.date():
        if day.weekday() in workdays:
            day_open = datetime.combine(day, time(open_hour))
            day_close = datetime.combine(day, time(close_hour))
            s, e = max(start, day_open), min(end, day_close)
            if e > s:
                total += (e - s).total_seconds()
        day += timedelta(days=1)
    return total / 3600
