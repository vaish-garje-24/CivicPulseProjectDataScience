-- Reproduce dashboard figures with plain SQL (acceptance: "three dashboard
-- figures chosen at the review are reproduced with a query", BRD 12.3).
-- Open the warehouse:  duckdb data/warehouse/civicpulse.duckdb
-- Each query matches metrics/measures.py exactly. Change the dates, type or
-- zone to match the figure chosen at the review. Billing and tanker requests
-- are never counted (in_measures = false).
-- tests/test_review_queries.py runs every query and checks it against the
-- dashboard functions, so these cannot drift from the dashboard.

-- R1. Headline: registered, resolved, median and p90 hours, share within time
--     allowed. Complaints view, all measured types, whole year.
SELECT count(*)                                            AS registered,
       count(*) FILTER (WHERE is_resolved)                   AS resolved,
       median(time_to_resolve_hours)                         AS median_hours_to_resolve,
       quantile_cont(time_to_resolve_hours, 0.9)             AS p90_hours_to_resolve,
       avg(CAST(resolved_within_allowed AS DOUBLE))          AS share_within_allowed
FROM fact_complaint
WHERE in_measures
  AND received_at >= TIMESTAMP '2025-11-01' AND received_at < TIMESTAMP '2026-11-01';

-- R2. The client's question: leaks repaired within the time allowed, by zone,
--     worst first (dashboard zone ranking, type = Leakage).
SELECT zone_group,
       count(*) FILTER (WHERE is_resolved)                   AS resolved,
       avg(CAST(resolved_within_allowed AS DOUBLE))          AS share_within_allowed,
       quantile_cont(time_to_resolve_hours, 0.9)             AS p90_hours_to_resolve
FROM fact_complaint
WHERE in_measures AND category_code = 'LEAKAGE'
  AND received_at >= TIMESTAMP '2025-11-01' AND received_at < TIMESTAMP '2026-11-01'
GROUP BY zone_group
ORDER BY share_within_allowed, p90_hours_to_resolve DESC;

-- R3. Same headline, incidents view (one burst main = one incident).
SELECT count(*)                                            AS registered,
       avg(CAST(resolved_within_allowed AS DOUBLE))          AS share_within_allowed
FROM fact_incident
WHERE in_measures
  AND received_at >= TIMESTAMP '2025-11-01' AND received_at < TIMESTAMP '2026-11-01';

-- R4. Open backlog at the end of the period: registered before the end and not
--     resolved by then.
SELECT count(*) AS open_backlog
FROM fact_complaint
WHERE in_measures
  AND received_at < TIMESTAMP '2026-11-01'
  AND (resolved_at IS NULL OR resolved_at >= TIMESTAMP '2026-11-01');

-- R5. Every file balances: rows read = rows loaded + rows set aside (R6).
SELECT source_file, rows_read, rows_loaded, rows_set_aside,
       rows_read = rows_loaded + rows_set_aside AS balances
FROM run_log WHERE status IN ('loaded', 'reloaded') ORDER BY source_file;
