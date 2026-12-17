"""Generate SYNTHETIC files in the exact layout of the KJSL register, mess included.

The client's real files are confidential and never go into Git (Annexure A.3),
so the tests and CI run on this synthetic copy. It reproduces every problem
seen in the real export (BRD section 8): three date formats, many spellings
of each type, short and long zone forms, blank zones, mixed-case statuses,
TEST rows, copies, second-channel duplicates, close before open, a
UTC-shifted month, and burst-main clusters.
"""
from __future__ import annotations

import csv
import random
from datetime import datetime, timedelta
from pathlib import Path

from pipeline import settings

MONTHS = [(2025, 11), (2025, 12)] + [(2026, m) for m in range(1, 11)]
HEADER = ["COMP_NO", "REG_DT", "CLOSE_DT", "COMP_TYPE", "ZONE", "STATUS", "SOURCE",
          "CONSUMER", "MOBILE", "LOCALITY", "RESOLVED_DT"]
SPELLINGS = {
    "LEAKAGE": ["LEAKAGE", "Leakage", "LEAKAGE.", "Leak", "Leakage - Main Line"],
    "NO WATER": ["NO WATER", "No supply", "No Water", "NO WATER SUPPLY"],
    "LOW PRESSURE": ["LOW PRESSURE", "LOW PR.", "Low Pressure"],
    "SEWER OVERFLOW": ["SEWER OVERFLOW", "SEWERAGE OVERFLOW", "Sewer Overflow", "Chamber overflow"],
    "CONTAMINATED WATER": ["CONTAMINATED WATER"],
    "METER FAULT": ["METER FAULT"],
    "BILLING": ["BILLING"],
    "TANKER REQUEST": ["TANKER REQUEST"],
}
WEIGHTS = {"LEAKAGE": 26, "NO WATER": 21, "LOW PRESSURE": 13, "SEWER OVERFLOW": 11,
           "CONTAMINATED WATER": 5, "METER FAULT": 2, "BILLING": 9, "TANKER REQUEST": 4}
TYPICAL_HOURS = {"LEAKAGE": 14, "NO WATER": 8, "LOW PRESSURE": 20, "SEWER OVERFLOW": 6,
                 "CONTAMINATED WATER": 16, "METER FAULT": 30, "BILLING": 40, "TANKER REQUEST": 10}
ZONES = [str(i) for i in range(1, 13)]
SLOW = {"4": 1.6, "9": 1.4}
LOCALITIES = ["Dashera Maidan", "Nana kheda", "Nanakheda", "freeganj", "Freeganj", "Indore Road",
              "Mahakal Marg", "Rishi Nagar", "Dewas Road", "Vasant Vihar"]
SOURCES = ["CM HELPLINE", "APP", "ZONE OFFICE", "PHONE"]


def _fmt(ts: datetime, rng) -> str:
    k = rng.random()
    if k < 0.7:
        return ts.strftime("%d-%m-%Y %H:%M")
    if k < 0.88:
        return ts.strftime("%d/%m/%y %I:%M %p")
    return ts.strftime("%Y-%m-%dT%H:%M:%S")


def _zone(z: str, when: datetime, rng) -> str:
    if z == "7" and when >= datetime(2026, 4, 1):
        z = rng.choice(["7A", "7B"])
    k = rng.random()
    if k < 0.04:
        return ""
    if k < 0.9 or not z.isdigit():
        return f"ZONE {z}"
    return rng.choice([f"Zone {z}", f"Z-{int(z):02d}", f"ZONE-{z}"])


def _row(rng, n, reg, ctype, zone, locality, closed, utc):
    shift = timedelta(minutes=-330) if utc else timedelta(0)
    status = rng.choice(["CLOSED"] * 9 + ["RESOLVED"]) if closed else rng.choice(["OPEN", "IN PROGRESS"])
    if rng.random() < 0.08:
        status = status.lower()
    # `closed` is when the work was done. The system closes the complaint three days later (D2);
    # RESOLVED_DT is exported only from April 2026.
    resolved = (closed + shift) if closed and reg >= datetime(2026, 4, 1) else None
    system_close = closed + timedelta(days=3) + shift if closed else None
    return [f"KJ{n:06d}", _fmt(reg + shift, rng), _fmt(system_close, rng) if closed else "",
            rng.choice(SPELLINGS[ctype]), _zone(zone, reg, rng), status, rng.choice(SOURCES),
            f"{rng.choice('ARSMLJI')}. Test", f"9{rng.randint(100000000, 999999999)}", locality,
            resolved.strftime("%d-%m-%Y %H:%M") if resolved else ""]


def generate_month(year, month, n, rng, start_no, utc=False):
    start = datetime(year, month, 1)
    end = datetime(year + (month == 12), month % 12 + 1, 1)
    extract = end + timedelta(days=30)
    span = (end - start).total_seconds()
    rows, no = [], start_no
    types, w = list(WEIGHTS), list(WEIGHTS.values())
    for _ in range(n):
        reg = start + timedelta(seconds=rng.uniform(0, span))
        ctype, zone = rng.choices(types, w)[0], rng.choice(ZONES)
        hours = rng.lognormvariate(0, 0.8) * TYPICAL_HOURS[ctype] * SLOW.get(zone, 1.0)
        closed = reg + timedelta(hours=hours)
        closed = None if closed > extract or rng.random() < 0.06 else closed
        no += 1
        rows.append(_row(rng, no, reg, ctype, zone, rng.choice(LOCALITIES), closed, utc))
    # Burst mains: many leak complaints, same zone and locality, within a few hours.
    for _ in range(rng.randint(1, 3)):
        zone, loc = rng.choice(ZONES), rng.choice(LOCALITIES[2:])
        first = start + timedelta(seconds=rng.uniform(0, span - 86400))
        fixed = first + timedelta(hours=rng.uniform(5, 30))
        for _ in range(rng.randint(8, 25)):
            no += 1
            reg = first + timedelta(minutes=rng.uniform(0, 300))
            rows.append(_row(rng, no, reg, "LEAKAGE", zone, loc, max(fixed, reg + timedelta(minutes=20)), utc))
    # Damage, as seen in the real export.
    for r in rng.sample(rows, k=max(3, n // 100)):
        r[3] = "TEST"
    for r in rng.sample([r for r in rows if r[2]], k=max(3, n // 80)):
        r[2] = r[1]  # placeholder, replaced below so close < reg
        reg = _parse(r[1])
        r[2] = _fmt(reg - timedelta(hours=rng.uniform(1, 12)), rng)
    for r in rng.sample([r for r in rows if r[10]], k=min(len([r for r in rows if r[10]]), max(2, n // 100))):
        r[10] = (_parse(r[1]) - timedelta(hours=rng.uniform(1, 48))).strftime("%d-%m-%Y %H:%M")  # resolved before registered
    for r in rng.sample(rows, k=max(2, n // 120)):
        rows.append(list(r))                                     # exact copy
    for r in rng.sample(rows, k=max(2, n // 60)):
        dup = list(r)
        dup[6] = rng.choice([s for s in SOURCES if s != r[6]])  # second channel
        rows.append(dup)
    rng.shuffle(rows)
    return rows, no


def _parse(s: str) -> datetime:
    for f in settings.TIMESTAMP_FORMATS:
        try:
            return datetime.strptime(s, f)
        except ValueError:
            pass
    raise ValueError(s)


def generate(out_dir: Path = settings.RAW_DIR, per_month: int = 2400, seed: int = 7,
             months=MONTHS, utc_month=(2026, 9)) -> list[Path]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    paths, no = [], 100000
    for year, month in months:
        rows, no = generate_month(year, month, int(per_month * rng.uniform(0.85, 1.3)), rng, no,
                                  utc=(year, month) == utc_month)
        path = out_dir / f"KJSL_complaints_{year}_{month:02d}.csv"
        with path.open("w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerows([HEADER] + rows)
        paths.append(path)
    (out_dir / "KJSL_complaints_targets.csv").write_text(
        "COMP_TYPE,TIME_ALLOWED_HRS,CLOCK\nLEAKAGE,24,WORKING\nNO WATER,12,24X7\nLOW PRESSURE,48,WORKING\n"
        "SEWER OVERFLOW,8,24X7\nCONTAMINATED WATER,24,24X7\nMETER FAULT,72,WORKING\n", encoding="utf-8")
    (out_dir / ".dummy").write_text("synthetic data from pipeline/generate_dummy.py\n", encoding="utf-8")
    return paths


if __name__ == "__main__":
    for p in generate():
        print("wrote", p)
