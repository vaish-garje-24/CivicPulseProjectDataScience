import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pipeline import build, generate_dummy, ingest  # noqa: E402

# Synthetic files in the client's layout (the real files never enter Git).
SMALL_MONTHS = [(2026, 3), (2026, 4), (2026, 9)]


@pytest.fixture()
def raw_dir(tmp_path):
    d = tmp_path / "raw"
    generate_dummy.generate(d, per_month=250, seed=11, months=SMALL_MONTHS)
    return d


@pytest.fixture()
def con(tmp_path, raw_dir):
    c = ingest.connect(tmp_path / "test.duckdb", raw_dir)
    yield c
    c.close()


@pytest.fixture()
def built(con, raw_dir):
    ingest.load_all(con, raw_dir)
    build.build(con)
    return con
