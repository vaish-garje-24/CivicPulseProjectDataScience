-- One row per incident (R15-R17): a burst main is one incident and many complaints.
-- Resolved when 90 per cent of its complaints are resolved (client, 17 Dec; D4);
-- time runs from the first registration to the resolution that reaches 90 per cent,
-- on the category's clock (incident_hours, computed in pipeline/incidents.py
-- because the working-hours clock is not SQL).
CREATE OR REPLACE TABLE fact_incident AS
SELECT
    f.incident_id,
    min(f.received_at)                                   AS received_at,
    CAST(min(f.received_at) AS DATE)                     AS received_date,
    strftime(min(f.received_at), '%Y-%m')                AS year_month,
    any_value(h.resolved_at)                             AS resolved_at,
    any_value(h.resolved_at) IS NOT NULL                 AS is_resolved,
    any_value(f.category_code)                           AS category_code,
    any_value(f.in_measures)                             AS in_measures,
    any_value(f.clock)                                   AS clock,
    any_value(f.hours_allowed)                           AS hours_allowed,
    any_value(f.zone_code)                               AS zone_code,
    any_value(f.zone_group)                              AS zone_group,
    any_value(f.locality)                                AS locality,
    count(*)                                             AS complaints,
    any_value(h.hours_to_resolve)                          AS time_to_resolve_hours,
    CASE WHEN any_value(h.resolved_at) IS NULL OR any_value(f.hours_allowed) IS NULL THEN NULL
         ELSE any_value(h.hours_to_resolve) <= any_value(f.hours_allowed) END AS resolved_within_allowed
FROM fact_complaint f
JOIN incident_hours h USING (incident_id)
GROUP BY f.incident_id;
