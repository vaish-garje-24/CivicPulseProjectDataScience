-- One row per day x zone x category: counts the dashboard trends are built on.
CREATE OR REPLACE TABLE daily_summary AS
WITH received AS (
    SELECT received_date AS date, zone_code, category_code,
           count(*)                         AS complaints_received,
           count(DISTINCT incident_id)      AS incidents_received
    FROM fact_complaint GROUP BY ALL
), closed AS (
    SELECT CAST(closed_at AS DATE) AS date, zone_code, category_code,
           count(*)                                         AS complaints_closed,
           count(*) FILTER (WHERE closed_within_allowed)    AS complaints_closed_within_allowed
    FROM fact_complaint WHERE is_closed GROUP BY ALL
)
SELECT
    coalesce(r.date, c.date)                   AS date,
    coalesce(r.zone_code, c.zone_code)         AS zone_code,
    coalesce(r.category_code, c.category_code) AS category_code,
    coalesce(r.complaints_received, 0)         AS complaints_received,
    coalesce(r.incidents_received, 0)          AS incidents_received,
    coalesce(c.complaints_closed, 0)           AS complaints_closed,
    coalesce(c.complaints_closed_within_allowed, 0) AS complaints_closed_within_allowed
FROM received r
FULL OUTER JOIN closed c USING (date, zone_code, category_code)
ORDER BY 1, 2, 3;
