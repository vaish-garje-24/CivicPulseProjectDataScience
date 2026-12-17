-- One row per valid complaint (one per COMP_NO, BRD rule 7).
-- Clock stops at RESOLVED (client, 17 Dec; D2): RESOLVED_DT from April 2026,
-- CLOSE_DT minus the three-day system timer before that. system_closed_at is CLOSE_DT.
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
    c.resolved_at,
    c.system_closed_at,
    c.resolved_at IS NOT NULL                        AS is_resolved,
    c.category_code,
    k.in_measures,
    k.clock,
    coalesce(tc.hours_allowed, k.hours_allowed)  AS hours_allowed,   -- by date where the client changed it (D5)
    c.zone_code,
    z.zone_group,
    l.locality,
    c.channel,
    c.status,
    c.hours_to_resolve                               AS time_to_resolve_hours,
    CASE WHEN c.resolved_at IS NULL OR coalesce(tc.hours_allowed, k.hours_allowed) IS NULL THEN NULL
         ELSE c.hours_to_resolve <= coalesce(tc.hours_allowed, k.hours_allowed) END AS resolved_within_allowed,
    c.corrections,
    c.source_file
FROM clean_complaints c
JOIN complaint_incident ci USING (complaint_id)
JOIN dim_category k USING (category_code)
LEFT JOIN ref_target_changes tc
       ON tc.category_code = c.category_code
      AND CAST(c.received_at AS DATE) BETWEEN tc.valid_from AND coalesce(tc.valid_to, DATE '9999-12-31')
JOIN dim_zone z USING (zone_code)
LEFT JOIN locality_names l USING (locality_key);
