# Measure definitions (for agreement with the client)

All measures are computed in one place, `metrics/measures.py` (R10), and every
one is shown two ways (R16):

* **Complaints**: every valid complaint counts once (the regulator's view).
* **Incidents**: complaints of the same type, zone and locality registered
  within 6 hours of the first one count once (the board's view, R15, D3).
  An incident opens at its first complaint and is resolved when its last
  complaint is resolved (R17, D4).

Billing complaints and tanker requests are left out of every measure (D9, D7).

| Measure | Definition | Period rule | BRD |
|---|---|---|---|
| Registered | Count of complaints / incidents | Registered in the period | R11 |
| Resolved | Of those, how many have a CLOSE_DT | Registered in the period | R11 |
| Median time to resolve | Middle value of hours from REG_DT to CLOSE_DT | Registered in the period, resolved only | R12 |
| 90th percentile time to resolve | 90% were resolved within this many hours | Registered in the period, resolved only | R12 |
| Share within time allowed | Resolved within the type's time allowed ÷ resolved | Registered in the period, resolved only | R13 |
| Open backlog | Registered before the end of the period and not resolved by then | Snapshot at period end | R14 |
| Overdue list | Open complaints past their time allowed, oldest first, by zone | Snapshot at period end | R20 |

**Clock (R18, R19, D12, D13).** Each type has its own time allowed and clock
from the targets file. The 24-hour clock counts every hour. The working-hours
clock counts 10:00 to 17:30, Monday to Saturday, and skips public holidays.

| Type | Time allowed | Clock |
|---|---|---|
| Sewer overflow | 8 h | 24-hour |
| No water | 12 h | 24-hour |
| Contaminated water | 24 h | 24-hour (see question Q3) |
| Leakage | 24 h | Working hours |
| Low pressure | 48 h | Working hours |
| Meter fault | 72 h | Working hours |

**Rounding (rule 8).** Percentages to one decimal place; the regulator return
uses whole numbers.

**Regulator return (R22, R23).** Built monthly with the same functions, by
type, then **frozen**: loading later months never changes a filed month.
`python -m pipeline.cli report` shows any drift between filed and current
figures.

## Waiting for the client

See `questions_for_client.md`. Until answered, the proposed rules in
`decision_log.md` apply.
