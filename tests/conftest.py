import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pipeline import build, generate_dummy, ingest  # noqa: E402

SMALL_MONTHS = [(2026, 1), (2026, 2), (2026, 3)]


@pytest.fixture()
def raw_dir(tmp_path):
    d = tmp_path / "raw"
    generate_dummy.generate(d, per_month=300, seed=11, months=SMALL_MONTHS)
    return d


@pytest.fixture()
def con(tmp_path):
    c = ingest.connect(tmp_path / "test.duckdb")
    yield c
    c.close()


@pytest.fixture()
def built(con, raw_dir):
    ingest.load_all(con, raw_dir)
    build.build(con)
    return con
