"""Paths and constants shared by the whole pipeline.

Paths can be overridden with environment variables so tests can run on a
temporary folder without touching the real warehouse.
"""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

RAW_DIR = Path(os.environ.get("CIVICPULSE_RAW", ROOT / "data" / "raw"))
DB_PATH = Path(os.environ.get("CIVICPULSE_DB", ROOT / "data" / "warehouse" / "civicpulse.duckdb"))
CONFIG_DIR = ROOT / "config"
SQL_DIR = ROOT / "sql"

# Monthly files are named complaints_YYYY_MM.csv
FILE_PATTERN = "complaints_*.csv"
TIMESTAMP_FORMAT = "%Y-%m-%d %H:%M:%S"

# Working-hours clock (open question Q4 for the client: holidays, Saturdays).
WORKDAYS = {0, 1, 2, 3, 4}  # Monday..Friday
WORK_START_HOUR = 9
WORK_END_HOUR = 18

# Columns that hold personal data. They exist only in the raw files and are
# never written to any warehouse table.
PII_COLUMNS = ["customer_name", "customer_phone", "address", "description"]

VALID_STATUSES = {"OPEN", "CLOSED"}
