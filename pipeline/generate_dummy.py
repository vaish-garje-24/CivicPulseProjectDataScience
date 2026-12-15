"""Generate DUMMY monthly complaint files that look like the client's register.

This exists only so the pipeline, tests and dashboard can be built before the
real files arrive. Delete data/raw/*.csv and drop the real files in their
place when they do; the column names below must then be checked against the
real register (see docs/questions_for_client.md).

Each file holds the complaints received in one calendar month. It includes a
small share of deliberately broken rows so the checks have something to catch,
and personal data columns so we can prove they never leave the raw files.
"""
from __future__ import annotations

import csv
import random
from datetime import datetime, timedelta
from pathlib import Path

from pipeline import settings

MONTHS = [(2025, 11), (2025, 12)] + [(2026, m) for m in range(1, 11)]

CATEGORIES = {
    # name: (share of complaints, typical hours to close)
    "Leak": (0.24, 30),
    "No supply": (0.16, 14),
    "Low pressure": (0.14, 30),
    "Water quality": (0.08, 16),
    "Meter fault": (0.10, 60),
    "Billing query": (0.16, 40),
    "New connection": (0.04, 110),
}
ZONES = ["Mahakal", "Freeganj", "Nanakheda", "Madhav Nagar", "Dewas Gate",
         "Kshipra Vihar", "Rishi Nagar", "Bherugarh"]
# Some zones repair slowly, so the client question has a real answer.
ZONE_SPEED = {"Nanakheda": 1.7, "Bherugarh": 1.45, "Dewas Gate": 1.2}
CHANNELS = ["Phone", "WhatsApp", "Web", "Walk-in", "App"]
FIRST = ["Aarav", "Diya", "Rohan", "Isha", "Kabir", "Meera", "Arjun", "Sana", "Vikram", "Pooja"]
LAST = ["Sharma", "Patel", "Joshi", "Verma", "Khan", "Yadav", "Jain", "Mishra"]
HEADER = ["complaint_id", "received_at", "closed_at", "category", "zone", "ward",
          "channel", "status", "incident_ref", "customer_name", "customer_phone",
          "address", "description"]
FMT = settings.TIMESTAMP_FORMAT


def _person(rng: random.Random) -> tuple[str, str, str]:
    name = f"{rng.choice(FIRST)} {rng.choice(LAST)}"
    phone = f"9{rng.randint(100000000, 999999999)}"
    address = f"{rng.randint(1, 300)}, Lane {rng.randint(1, 40)}"
    return name, phone, address


def _close_time(rng, received, typical_hours, zone, extract_at):
    hours = rng.lognormvariate(0, 0.7) * typical_hours * ZONE_SPEED.get(zone, 1.0)
    closed = received + timedelta(hours=hours)
    return None if closed > extract_at else closed


def generate_month(year: int, month: int, n: int, rng: random.Random) -> list[list[str]]:
    start = datetime(year, month, 1)
    end = datetime(year + (month == 12), month % 12 + 1, 1)
    # Each monthly extract is taken 10 days after month end; later work is unknown.
    extract_at = end + timedelta(days=10)
    span = (end - start).total_seconds()
    rows: list[list[str]] = []
    seq = 0

    def add(received, category, zone, closed, incident_ref=""):
        nonlocal seq
        seq += 1
        name, phone, address = _person(rng)
        rows.append([
            f"KJS-{year}{month:02d}-{seq:05d}", received.strftime(FMT),
            closed.strftime(FMT) if closed else "", category, zone,
            f"W{rng.randint(1, 24):02d}", rng.choice(CHANNELS),
            "CLOSED" if closed else "OPEN", incident_ref, name, phone, address,
            f"{category} reported near {address}",
        ])

    # Ordinary complaints: one complaint is one incident.
    cats = list(CATEGORIES)
    weights = [CATEGORIES[c][0] for c in cats]
    for _ in range(n):
        received = start + timedelta(seconds=rng.uniform(0, span))
        cat = rng.choices(cats, weights)[0]
        zone = rng.choice(ZONES)
        add(received, cat, zone, _close_time(rng, received, CATEGORIES[cat][1], zone, extract_at))

    # Burst mains: one incident, many complaints, all closed when the main is fixed.
    for b in range(rng.randint(18, 30)):
        zone = rng.choice(ZONES)
        first = start + timedelta(seconds=rng.uniform(0, span))
        fixed = _close_time(rng, first, 9, zone, extract_at)
        ref = f"BM-{year}{month:02d}-{b + 1:03d}"
        for _ in range(rng.randint(4, 35)):
            received = first + timedelta(minutes=rng.uniform(0, 240))
            closed = fixed if fixed and fixed > received else (None if not fixed else received + timedelta(minutes=30))
            add(received, "Burst main", zone, closed, ref)

    rows.sort(key=lambda r: r[1])
    _break_some_rows(rows, rng, start)
    return rows


def _break_some_rows(rows, rng, start):
    """Damage about 2% of rows in the ways real registers go wrong."""
    for row in rng.sample(rows, k=max(8, len(rows) // 50)):
        kind = rng.randrange(7)
        if kind == 0:
            row[1] = ""                                   # missing received time
        elif kind == 1:
            row[1] = row[1].replace("-", "/")             # bad timestamp format
        elif kind == 2 and row[2]:
            row[2] = (datetime.strptime(row[1], FMT) - timedelta(hours=3)).strftime(FMT)
        elif kind == 3:
            row[3] = "Sewage"                             # not a water category
        elif kind == 4:
            row[4] = "Zone 99"                            # unknown area
        elif kind == 5:
            row[7] = "CLOSED" if not row[2] else "OPEN"   # status contradicts closed time
        else:
            row[1] = (start - timedelta(days=3)).strftime(FMT)  # belongs to another month
    # Exact duplicate rows (sent twice by the source system).
    for row in rng.sample(rows, k=5):
        rows.append(list(row))


def generate(out_dir: Path = settings.RAW_DIR, per_month: int = 3200, seed: int = 7,
             months=MONTHS) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    paths = []
    for year, month in months:
        n = int(per_month * rng.uniform(0.85, 1.2))
        path = out_dir / f"complaints_{year}_{month:02d}.csv"
        with path.open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(HEADER)
            w.writerows(generate_month(year, month, n, rng))
        paths.append(path)
    # Marker so the dashboard can label the figures as sample data.
    (out_dir / ".dummy").write_text("generated by pipeline/generate_dummy.py\n", encoding="utf-8")
    return paths


if __name__ == "__main__":
    for p in generate():
        print("wrote", p)
