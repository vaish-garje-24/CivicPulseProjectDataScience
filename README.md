# CivicPulse Phase 1: Data Foundation and Service Analytics

Client: **Kshipra Jal Seva Limited** · Team No 3 · Release v1.0.0

A trustworthy analytical base for the client's complaint register, an
operations dashboard, and an answer to the client's question:
*which zones repair leaks late, with numbers we can defend to the regulator?*

> **Status:** built on the client's real register (KJSL BRD v1.0): twelve monthly
> files, Nov 2025 to Oct 2026. 31,845 rows read = 6,831 loaded + 25,014 set aside
> with a reason code. 24,359 of those have a resolved time before registration; the client
> asked for them to be set aside while she checks them (D2, 17 Dec). Put the files in `data/raw/` as
> `KJSL_complaints_YYYY_MM.csv` (with `KJSL_complaints_targets.csv`) and run `make rebuild`.

## Run it

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows   (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt

make rebuild     # one command: raw files -> checks -> warehouse -> pandera checks -> regulator returns
make dashboard   # http://localhost:8501
make test        # 65 tests
make notes       # run logs + data quality note      -> data/out/
make findings    # findings report for management    -> data/out/findings/
python -m pipeline.cli tankers   # change request: tanker log + summer note
```

No `make` on Windows? Use `python -m pipeline.cli rebuild` (or `notes`, `findings`, `tankers`),
`python -m streamlit run dashboard/app.py`, `python -m pytest -q`.

With Docker (the client's files are mounted, never copied into the image):

```bash
docker build -t civicpulse .
docker run --rm -v "$PWD/data:/app/data" civicpulse python -m pipeline.cli rebuild
docker run --rm -p 8501:8501 -v "$PWD/data:/app/data" civicpulse
```

Everything under `data/` (raw files, warehouse, returns, notes, findings) stays out of Git:
it holds the client's figures and, in the raw files, personal data.

**Live dashboard:** https://civicpulse-kjsl.streamlit.app (synthetic sample data; the client's
figures are shown offline only).

## How it works

```
data/raw/KJSL_complaints_YYYY_MM.csv         (personal data lives ONLY here)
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
| `reports/` | findings report, run logs and data quality note, built from the warehouse |
| `docs/` | design, decision log, measure definitions, questions for the client, review queries, release notes |
| `tests/` | the acceptance checks |

## Acceptance points (BRD section 12) and where they are proved

| BRD acceptance point | Proof |
|---|---|
| 1. Twelve files load, rows read = loaded + set aside, 31,845 in all | `run_log`, `make notes`; `test_rows_read_equals_loaded_plus_set_aside`, `test_every_row_is_accounted_for` |
| 2. Loading any month twice changes nothing | `test_loading_a_month_twice_changes_nothing`, `test_any_order_gives_same_result` |
| 3. Three figures reproduced by a query in front of the client | `docs/review_queries.sql`; `test_review_query_*` check each query against the dashboard |
| 4. Complaints and incidents for a burst-main day agree with a hand count | `fact_incident`; `test_burst_main_counts_once_as_incident`, `test_incident_rule_same_type_zone_locality_within_6_hours` |
| 5. Regulator figures for a month match a hand calculation | `regulator_return`; `test_regulator_return_adds_up` |
| 6. The April 2026 return is the same before and after October loads | `test_april_return_unchanged_after_later_months_load` |
| 7. No name or phone number outside the raw files | `test_no_name_or_phone_outside_raw_files`, `test_personal_data_is_not_copied`, pandera schema check on every build |
| 8. Rebuilds from the raw files with one command | `make rebuild` or Docker; `test_rebuild_from_raw_is_repeatable` |
| 9. The client's question answered with numbers they can check | `make findings` |
| 10. The client's walkthrough | dashboard: date, type and zone filters, zone ranking, daily and backlog trends, overdue list |

## Team workflow

Branch per task (`task/...`), pull request, one teammate reviews, then merge.
Never commit data files.
