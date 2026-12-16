# Decision log

Every rule the pipeline applies that is not written word for word in the BRD
(KJSL BRD v1.0) is recorded here, with its reason. Code and SQL cite these
numbers. Status: **Proposed** = our working rule, waiting for the client's
confirmation; **Agreed** = confirmed by the client (date and who).

| No. | Decision | Reason | BRD ref | Status |
|---|---|---|---|---|
| D1 | A complaint belongs to the month it was registered (REG_DT). A row registered outside its file's month is set aside (`OUT_OF_MONTH`). | BRD rule 1 | Rule 1 | Agreed (BRD) |
| D2 | The clock stops at **CLOSE_DT**, not RESOLVED_DT. | RESOLVED_DT exists only from April 2026, so it cannot give one definition across all twelve months. CLOSE_DT is filled in every month. | Open point 1 | Proposed |
| D3 | An incident = complaints of the same type, zone and locality registered within **6 hours of the incident's first complaint**. Complaints with no locality are their own incident. | R15; window agreed 23 Nov. "Within 6 hours" is measured from the first complaint so an incident cannot grow without end. | R15 | Proposed (anchor point) |
| D4 | An incident is resolved when its **last** complaint is resolved. | R17 as written; Sunita Joshi has doubts. | Open point 2 | Proposed |
| D5 | The time allowed is the one in the targets file, used for all twelve months. | No earlier targets were supplied. | Open point 3 | Proposed |
| D6 | Complaints with a blank zone (including non-consumers) are reported under **Unallocated**, not dropped or guessed. | BRD rule 5. We do not assign a zone from locality text. | Rule 5, open point 4 | Proposed |
| D7 | **Tanker requests** are kept in the data but left out of every measure. | They have no time allowed in the targets file. | Open point 5 | Proposed |
| D8 | The **September 2026** file is shifted **+5:30** (UTC to IST). | Its mean registration hour is 6.7 against 11.3 in every other month; every other check passes. | Open point 6 | Proposed |
| D9 | Billing complaints are identified by type and left out of every measure. | Agreed with RC on 23 Nov. | 5.2, rule 4 | Agreed (BRD) |
| D10 | The same COMP_NO logged through two channels is one complaint; the later copy is set aside (`DUPLICATE_CHANNEL`). | BRD rule 7 | Rule 7 | Agreed (BRD) |
| D11 | Zone 7 is reported as one group, **Zone 7 (7, 7A, 7B)**, so the twelve months compare like with like. | Zone 7 was split into 7A and 7B from April 2026. | 14 (zone names) | Agreed (Rekha Chouhan, 2026-12-16, change request reply) |
| D12 | Working hours are 10:00 to 17:30, Monday to Saturday. Public holidays are not working time. | BRD rule 3, R21. The holiday list (`config/holidays.csv`) is **empty** until the client sends it. | Rule 3, R21 | Agreed (hours); holidays pending |
| D13 | The clock for each type comes from the targets file's CLOCK column. | The targets file puts **Contaminated water on the 24-hour clock**, but R19 names only sewer overflow and no water. We follow the targets file until the client confirms. | R18, R19 | Proposed |
| D14 | "Share within time allowed" counts **resolved** items only. Open items past their time allowed appear in the overdue list and backlog, not in this share. | Matches the regulator layout, which reports "resolved within time" and "resolved late" separately from "pending". | R13, R22 | Proposed |
| D15 | Spelling variants of a locality (for example "Nana kheda" and "Nanakheda") share one key; the most common spelling is shown. | LOCALITY is free text (BRD section 8). | R15 | Proposed |
| D16 | Change request (week 3): a summer preparedness note for April to June, no-water complaints by zone and tankers sent by zone, from a separate tanker log. The log counts tankers actually dispatched; the register's 1,203 "tanker request" rows stay out of the tanker count. The regulator return does not change. | Rekha Chouhan's request and reply in the Team Workspace, 2026-12-16. Log due by 19 Dec; if late, the note follows as an addendum and must include the three zones with the most no-water complaints. | Change request | Agreed (Rekha Chouhan, 2026-12-16) |
