-- One row per valid complaint (one per COMP_NO, BRD rule 7).
-- Clock stops at CLOSE_DT (decision D2: RESOLVED_DT is not usable).
-- Locality: spelling variants (Nana kheda / Nanakheda) share one key; the
-- most common spelling is shown.
CREATE OR REPLACE TABLE fact_complaint AS
WITH locality_names AS (
    SELECT locality_key, mode(locality_raw) AS locality
    FROM clean_complaints GROUP BY locality_key
)
SELECT
    c.complaint_id,
    ci.incident_id,
    c.received_at,
    CAST(c.received_at AS DATE)                    AS received_date,
    strftime(c.received_at, '%Y-%m')               AS year_month,
    c.closed_at,
    c.closed_at IS NOT NULL                        AS is_closed,
    c.category_code,
    k.in_measures,
    k.clock,
    k.hours_allowed,
    c.zone_code,
    z.zone_group,
    l.locality,
    c.channel,
    c.status,
    c.hours_to_close                               AS time_to_close_hours,
    CASE WHEN c.closed_at IS NULL OR k.hours_allowed IS NULL THEN NULL
         ELSE c.hours_to_close <= k.hours_allowed END AS closed_within_allowed,
    c.corrections,
    c.source_file
FROM clean_complaints c
JOIN complaint_incident ci USING (complaint_id)
JOIN dim_category k USING (category_code)
JOIN dim_zone z USING (zone_code)
LEFT JOIN locality_names l USING (locality_key);
