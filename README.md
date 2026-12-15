# CivicPulse Phase 1: Data Foundation and Service Analytics

Client: **Kshipra Jal Seva Limited** · Team No 3 · Release v1.0.0

A trustworthy analytical base for the client's complaint register, an
operations dashboard, and an answer to the client's question:
*which zones repair leaks late, with numbers we can defend to the regulator?*

> **Status:** built and tested on DUMMY data shaped like a water complaint
> register (`pipeline/generate_dummy.py`). When the client's twelve monthly files
> arrive, put them in `data/raw/` as `complaints_YYYY_MM.csv`, check the column
> names in `pipeline/validate.py`, and run `make rebuild`.

## Run it

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows   (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt

make data        # dummy data only; skip when the real files are in data/raw
make rebuild     # one command: raw files -> checks -> warehouse -> regulator returns
make dashboard   # http://localhost:8501
make test
```

No `make` on Windows? Use `python -m pipeline.cli rebuild`, `python -m streamlit run dashboard/app.py`, `python -m pytest -q`.

## How it works

```
data/raw/complaints_YYYY_MM.csv          (personal data lives ONLY here)
        │  pipeline/ingest.py   – one month at a time, any order, run_log per load
        │  pipeline/validate.py – structure, valid values, sense; reason code per failed row
        ▼
clean_complaints  +  rejects (reason_code)  +  run_log
        │  sql/01..06_*.sql     – documented SQL
        ▼
dim_category · dim_zone · dim_date · fact_complaint · fact_incident · daily_summary
        │  metrics/measures.py  – every measure defined once
        ▼
dashboard/app.py   ·   regulator_return (frozen per month)   ·   findings report
```

| Folder | What is in it |
|---|---|
| `pipeline/` | loading, checks, clocks, build, CLI |
| `sql/` | warehouse tables, run in file-name order |
| `metrics/` | the measures, defined once |
| `dashboard/` | Streamlit app |
| `config/` | the client's categories (time allowed + clock) and zones |
| `docs/` | measure definitions, questions for the client, review queries |
| `tests/` | the acceptance checks |

## Acceptance points and where they are proved

| Brief says | Proof |
|---|---|
| Rows read = rows loaded + rows set aside, every file | `run_log`; `tests/test_loading.py::test_rows_read_equals_loaded_plus_set_aside` |
| Loading a month twice changes nothing | `test_loading_a_month_twice_changes_nothing` |
| Months load in any order without duplicates | `test_any_order_gives_same_result` |
| Three dashboard figures reproduced with a query | `docs/review_queries.sql` |
| No personal data outside the raw files | `test_no_personal_data_outside_raw_files` |
| Pipeline rebuilds from raw files with one command | `make rebuild`; `test_rebuild_from_raw_is_repeatable` |
| Burst main = one incident and many complaints, measures both ways | `fact_incident`; dashboard shows both; `test_burst_main_counts_once_as_incident` |
| Each complaint type has its own time allowed and clock | `config/standards.csv`; `pipeline/clock.py`; `test_working_hours_clock` |
| A month's regulator return does not change when later months load | `regulator_return` (frozen); `test_regulator_return_frozen_when_later_months_load` |

## Team workflow

Branch per task (`task/...`), pull request, one teammate reviews, then merge.
Never commit data files.
