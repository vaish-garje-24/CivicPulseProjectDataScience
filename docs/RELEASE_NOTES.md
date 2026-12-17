# Release notes

## v1.1.0 · 2026-12-17 · Measure definitions agreed with the client

Rekha Chouhan answered the measure questions on 17 Dec. What changed:

- **Clock stop (D2):** the clock stops at RESOLVED, not CLOSED. RESOLVED_DT is used from April 2026;
  before that, CLOSE_DT minus the system's three-day timer (correction `RESOLVED_FROM_CLOSE`).
- **New reason code `RESOLVED_BEFORE_OPENED`:** in the export RESOLVED_DT is always CLOSE_DT minus three
  days, and for 24,359 complaints that is earlier than registration. As the client asked, these rows are
  set aside and counted, not corrected, while she checks the values with Sunita Joshi.
  31,845 rows read = 6,831 loaded + 25,014 set aside.
- **Incidents (D4):** resolved when 90 per cent of their complaints are resolved.
- **Leak repair (D5, D13):** 48 hours until 31 March 2026, 24 hours from 1 April 2026, on the 24-hour
  clock (`config/target_changes.csv`).
- **Agreed as proposed:** working days Monday to Saturday until the holiday list arrives, Unallocated
  zone, share within time counts resolved only, contaminated water on the 24-hour clock, September +5:30.
- **On hold:** the 6-hour incident window (D3), being confirmed with Sunita Joshi.
- **Findings report:** regenerated. With these rules, Zone 11 and Zone 9 miss the leak target most often.
  Its wording now follows the figures (better or worse) instead of fixed text.
- **Tests:** 65.

## v1.0.0 · 2026-12-16 · Release 1.0 for Kshipra Jal Seva Limited

### What is in it

- **Loading and checks:** twelve monthly files, one command per month, any order, no duplicates, run log
  per load. 31,845 rows read = 30,602 loaded + 1,243 set aside with a reason code.
- **Warehouse:** documented SQL for dimensions, complaint and incident facts and the daily table;
  pandera checks on both fact tables after every build.
- **Measures, defined once:** registered, resolved, median and 90th percentile hours to resolve, share
  within time allowed, open backlog, overdue list, each as complaints and as incidents.
- **Regulator return:** monthly, by type (and by zone for internal use), frozen once filed.
- **Dashboard:** https://civicpulse-kjsl.streamlit.app (sample data online; client figures offline). Tabs:
  Overview, Monday review (weekly status, backlog trend, overdue list, filed return), Zones,
  Leak repairs, Data quality, Definitions.
- **Findings report:** `make findings`, at most six charts and three recommendations, with the direct
  answer to the client's question.
- **Release notes for the client:** `make notes` writes the run logs for all twelve months and the
  data quality note.
- **Change request (week 3):** `python -m pipeline.cli tankers` loads the tanker log and prints the
  April to June summer note. Agreed with the client on 2026-12-16; the log arrives by 19 Dec.
- **Docker:** `Dockerfile` for the pipeline and the dashboard.
- **Tests:** 58, including one per row check and per measure, review queries checked against the
  dashboard, and the frozen April return.

### Known limits

- (v1.0.0 only) The clock stopped at CLOSED until the client decided; see v1.1.0.
- Public holidays are not yet excluded: the list has not been received.
- Tankers sent per zone appear once the tanker log is loaded.
- The GitHub Actions workflow file is kept locally; adding it to GitHub needs a token with the
  `workflow` permission. Tests run with `make test`.
- The Docker image was written but not built on this machine (Docker is not installed here).
