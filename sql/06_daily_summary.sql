-- R9 / R11 / R14: per day, category and zone: complaints opened, closed, and
-- still open at the end of the day (with the age of the oldest open one).
-- Includes every category; filter on in_measures for the measures.
CREATE OR REPLACE TABLE daily_summary AS
WITH grid AS (
    SELECT d.date, z.zone_code, k.category_code
    FROM dim_date d, (SELECT DISTINCT zone_code FROM fact_complaint) z,
         (SELECT DISTINCT category_code FROM fact_complaint) k
), opened AS (
    SELECT received_date AS date, zone_code, category_code, count(*) AS opened
    FROM fact_complaint GROUP BY ALL
), closed AS (
    SELECT CAST(resolved_at AS DATE) AS date, zone_code, category_code, count(*) AS closed
    FROM fact_complaint WHERE is_resolved GROUP BY ALL
), open_eod AS (
    SELECT d.date, f.zone_code, f.category_code,
           count(*) AS open_end_of_day,
           max(date_diff('hour', f.received_at, d.date + INTERVAL 1 DAY)) / 24.0 AS oldest_open_days
    FROM dim_date d
    JOIN fact_complaint f
      ON f.received_at < d.date + INTERVAL 1 DAY
     AND (f.resolved_at IS NULL OR f.resolved_at >= d.date + INTERVAL 1 DAY)
    GROUP BY ALL
)
SELECT g.date, g.zone_code, z.zone_group, g.category_code, k.in_measures,
       coalesce(o.opened, 0)          AS opened,
       coalesce(c.closed, 0)          AS closed,
       coalesce(e.open_end_of_day, 0) AS open_end_of_day,
       e.oldest_open_days
FROM grid g
JOIN dim_zone z USING (zone_code)
JOIN dim_category k USING (category_code)
LEFT JOIN opened o USING (date, zone_code, category_code)
LEFT JOIN closed c USING (date, zone_code, category_code)
LEFT JOIN open_eod e USING (date, zone_code, category_code)
WHERE coalesce(o.opened, 0) + coalesce(c.closed, 0) + coalesce(e.open_end_of_day, 0) > 0;
