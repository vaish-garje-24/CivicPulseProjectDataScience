# Design document · CivicPulse Phase 1 (Release 1.0)

Client: Kshipra Jal Seva Limited (KJSL). Requirements: KJSL BRD v1.0 (LV/DEL/BRD/2026-121).
This page says how each requirement is met. Rules that are not word for word in the BRD are
in `decision_log.md`; measure wording is in `measure_definitions.md`.

## 1. Flow

```
data/raw/*.csv  (client exports, never edited, never in Git; the only place names and phones exist)
   │ pipeline/ingest.py    one file per command, any order; sha256 per file; run_log row per load   R1-R3
   │ pipeline/validate.py  structure, values, sense; one reason code per failed row; corrections   R4-R7
   ▼                       stated on the row
clean_complaints · rejects · run_log · reason_codes · correction_codes
   │ pipeline/incidents.py same type + zone + locality within 6 h of the first complaint           R15-R17
   │ sql/01..06_*.sql      documented SQL, run in file-name order                                    R8-R9
   ▼
dim_category · dim_zone · dim_date · fact_complaint · fact_incident · daily_summary
   │ pipeline/schemas.py   pandera checks on both fact tables; a broken rule fails the build
   │ pipeline/build.py     regulator return per month, frozen on first build                        R22-R24
   ▼
metrics/measures.py  every measure defined once                                                     R10-R14, R20
   ├─ dashboard/app.py         Streamlit, on a web address                                          R25-R28
   ├─ reports/findings.py      findings report: ≤6 charts, 3 recommendations                        R29-R30
   ├─ reports/notes.py         run logs + data quality note                                         R3, R7
   └─ pipeline/tankers.py      change request: tanker log + summer note
```

One command rebuilds everything from the raw files: `make rebuild` (or `python -m pipeline.cli rebuild`,
or the Docker image). Next month's file loads with `python -m pipeline.cli ingest FILE`, no code change.

## 2. Tables

| Table | Grain | Built by | Notes |
|---|---|---|---|
| run_log | one load of one file | ingest.py | file, sha256, rows read / loaded / set aside, time |
| rejects | one set-aside row | validate.py | reason code + raw fields, no personal data |
| clean_complaints | one complaint (one COMP_NO) | validate.py | corrections column lists each stated fix |
| dim_category | complaint type | 01_dim_category.sql | time allowed, clock, in_measures |
| dim_zone | zone code | 02_dim_zone.sql | zone_group joins 7, 7A, 7B; Unallocated for blanks |
| dim_date | day | 03_dim_date.sql | working day flag, Monday to Saturday (holidays are applied in the clock) |
| fact_complaint | one complaint | 04_fact_complaint.sql | hours to resolve on its clock, within allowed |
| fact_incident | one incident | 05_fact_incident.sql | resolved when 90 per cent of its complaints are resolved (D4) |
| daily_summary | day × type × zone | 06_daily_summary.sql | opened, closed, open at end of day, oldest open |
| regulator_return | month × cut × item | build.py | frozen; drift reported, never restated |
| fact_tanker, tanker_rejects, tanker_run_log | one dispatch row | tankers.py | change request |

## 3. Row checks (reason codes)

First failing check wins. Every row is loaded, loaded with a stated correction, or set aside (BRD 8).

| Code | Check |
|---|---|
| MISSING_FIELD | COMP_NO, REG_DT, COMP_TYPE or STATUS empty |
| TEST_ROW | COMP_TYPE is TEST (rule 6) |
| BAD_TIMESTAMP | REG_DT, CLOSE_DT or RESOLVED_DT in none of the 3 known formats |
| OUT_OF_MONTH | registered outside the file's month (rule 1) |
| UNKNOWN_CATEGORY | type not in config/type_map.csv |
| UNKNOWN_ZONE | zone filled in but unknown |
| CLOSED_BEFORE_OPENED | CLOSE_DT earlier than REG_DT |
| RESOLVED_BEFORE_OPENED | time resolved (RESOLVED_DT, or CLOSE_DT minus 3 days) earlier than REG_DT; client to check (D2) |
| BAD_STATUS | status unknown, or open with a close time, or closed without one |
| DUPLICATE_COPY | exact copy of a row already in the file |
| DUPLICATE_CHANNEL | same COMP_NO through a second channel (rule 7) |
| DUPLICATE_OTHER_FILE | COMP_NO already loaded from another month |

Stated corrections: ZONE_UNALLOCATED, ZONE_FORMAT, TYPE_SPELLING, STATUS_CASE, TIMEZONE_SHIFT (September 2026 file, D8).

## 4. Clocks

24-hour clock: every hour counts. Working-hours clock: 10:00 to 17:30, Monday to Saturday (rule 3),
public holidays skipped once `config/holidays.csv` is filled (R21). Clock per type comes from the
client's targets file (D13). Code: `pipeline/clock.py`.

## 5. Measurable targets (BRD section 10)

| Expectation | Target | Met by |
|---|---|---|
| Readable on a projector, no explaining | large KPI tiles, plain labels, one answer box | dashboard |
| Any figure within 2 seconds of a filter change (R27) | warehouse is one DuckDB file; all measures are single queries | dashboard |
| Numbers explainable row by row | every rejected row kept with reason; every correction on the row | rejects, corrections |
| Next month loads without code change | file name pattern + rules in config | ingest.py |
| Rebuilt from raw in front of the client | one command | `make rebuild` |

## 6. Risks

| Risk | Handling |
|---|---|
| Most resolved times fall before registration | Set aside with a reason code and counted (D2); the client is checking the values. Measures rest on the rows that pass until then |
| Holiday list not received | hours slightly overstated on working clock; stated as a limit in the findings |
| Personal data leaking | PII columns never copied; tests and pandera check every table |
| Later corrected file changes a filed month | filed return frozen; drift reported |
| Tanker log layout unknown | loader accepts common column names; unknown rows set aside with a reason |
