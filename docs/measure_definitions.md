# Measure definitions (to agree with the client)

All measures are computed in one place, `metrics/measures.py`, and every one is
reported two ways:

* **Complaints**: every valid complaint counts once.
* **Incidents**: complaints with the same incident reference (a burst main)
  count once. All other complaints are their own incident. An incident opens
  at its first complaint and closes when its last complaint closes.

| Measure | Definition | Period rule |
|---|---|---|
| Volume | Count of complaints / incidents | Received in the period |
| Median time to close | Middle value of hours from received to closed | Received in period, closed only |
| 90th percentile time to close | 90% closed within this many hours | Received in period, closed only |
| Share closed within time allowed | Closed within the category's time allowed ÷ closed | Received in period, closed only |
| Open backlog | Received before period end and still open at period end | Snapshot at period end |

**Clock.** Each category has its own time allowed and clock (`config/standards.csv`):
24-hour clock counts every hour; the working-hours clock counts Monday–Friday
09:00–18:00 only (`pipeline/clock.py`).

**Regulator return.** Built monthly with the same functions, both views, by
category and in total, then **frozen**: loading later months never changes a
filed month. `pipeline.cli report` shows any drift between filed and current
figures (for example after a corrected file is reloaded).

## Open points (see questions_for_client.md)

* Share within time allowed counts closed items only. Should open items already
  past their time allowed count as failures? (Q5)
* Working hours, Saturdays and public holidays. (Q4)
