"""Paths, file names and the business rules agreed with the client.

Paths can be overridden with environment variables so tests run on a
temporary folder without touching the real warehouse.
Every rule below cites the BRD (KJSL BRD v1.0) or docs/decision_log.md.
"""
import os
from datetime import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

RAW_DIR = Path(os.environ.get("CIVICPULSE_RAW", ROOT / "data" / "raw"))
DB_PATH = Path(os.environ.get("CIVICPULSE_DB", ROOT / "data" / "warehouse" / "civicpulse.duckdb"))
CONFIG_DIR = ROOT / "config"
SQL_DIR = ROOT / "sql"

# Monthly exports: KJSL_complaints_YYYY_MM.csv. Targets: KJSL_complaints_targets.csv
FILE_PATTERN = "*complaints_20[0-9][0-9]_[0-9][0-9].csv"
TARGETS_PATTERN = "*targets*.csv"

# The three timestamp formats seen in the register (BRD section 8).
TIMESTAMP_FORMATS = ["%d-%m-%Y %H:%M", "%d/%m/%y %I:%M %p", "%Y-%m-%dT%H:%M:%S"]

# Working hours: 10:00 to 17:30, Monday to Saturday (BRD rule 3). Holidays: config/holidays.csv (R21).
WORKDAYS = {0, 1, 2, 3, 4, 5}
WORK_START = time(10, 0)
WORK_END = time(17, 30)

# Incidents: same type, same zone, same locality, within 6 hours of the first complaint (R15).
INCIDENT_WINDOW_HOURS = 6

# Columns holding personal data (Annexure A.3). They never leave the raw files.
PII_COLUMNS = ["CONSUMER", "MOBILE", "consumer", "mobile", "customer_name", "customer_phone"]

OPEN_STATUSES = {"OPEN", "IN PROGRESS"}

# The clock stops at RESOLVED (client, 17 Dec). CLOSED is the system's timer, three days later (D2).
CLOSE_TIMER_DAYS = 3

# An incident is resolved when this share of its complaints is resolved (client, 17 Dec; D4).
INCIDENT_RESOLVED_SHARE = 0.9
DONE_STATUSES = {"RESOLVED", "CLOSED"}
UNALLOCATED = "UNALLOCATED"
