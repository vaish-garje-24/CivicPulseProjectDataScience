-- Reproduce dashboard figures with plain SQL (acceptance: "three dashboard
-- figures chosen at the review are reproduced with a query").
-- Open the warehouse:  duckdb data/warehouse/civicpulse.duckdb
-- Change the dates / filters to match the figure chosen at the review.

-- 1. Volume, complaints view, leaks, whole year
SELECT count(*) AS volume
FROM fact_complaint
WHERE category_code = 'LEAK'
  AND received_at >= DATE '2025-11-01' AND received_at < DATE '2026-11-01';

-- 2. Median and 90th percentile hours to close, incidents view, all categories
SELECT median(time_to_close_hours)                AS median_hours,
       quantile_cont(time_to_close_hours, 0.9)    AS p90_hours
FROM fact_incident
WHERE received_at >= DATE '2025-11-01' AND received_at < DATE '2026-11-01';

-- 3. Share of leaks closed within time allowed, by zone, worst first
SELECT z.zone_name,
       count(*)                                         AS volume,
       avg(CAST(f.closed_within_allowed AS DOUBLE))     AS share_within_allowed
FROM fact_complaint f JOIN dim_zone z USING (zone_code)
WHERE f.category_code = 'LEAK'
  AND f.received_at >= DATE '2025-11-01' AND f.received_at < DATE '2026-11-01'
GROUP BY z.zone_name
ORDER BY share_within_allowed;

-- 4. Open backlog at the end of the period (complaints view)
SELECT count(*) AS open_backlog
FROM fact_complaint
WHERE received_at < DATE '2026-11-01'
  AND (closed_at IS NULL OR closed_at >= DATE '2026-11-01');

-- 5. Every file balances: rows read = rows loaded + rows set aside
SELECT source_file, rows_read, rows_loaded, rows_set_aside,
       rows_read = rows_loaded + rows_set_aside AS balances
FROM run_log WHERE status IN ('loaded', 'reloaded') ORDER BY source_file;
