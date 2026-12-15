-- One row per incident (R15-R17): a burst main is one incident and many complaints.
-- Resolved when its last complaint is resolved; time runs from the first
-- registration to the last closure on the category's clock (incident_hours,
-- computed in pipeline/incidents.py because the working-hours clock is not SQL).
CREATE OR REPLACE TABLE fact_incident AS
SELECT
    f.incident_id,
    min(f.received_at)                                   AS received_at,
    CAST(min(f.received_at) AS DATE)                     AS received_date,
    strftime(min(f.received_at), '%Y-%m')                AS year_month,
    CASE WHEN bool_and(f.is_closed) THEN max(f.closed_at) END AS closed_at,
    bool_and(f.is_closed)                                AS is_closed,
    any_value(f.category_code)                           AS category_code,
    any_value(f.in_measures)                             AS in_measures,
    any_value(f.clock)                                   AS clock,
    any_value(f.hours_allowed)                           AS hours_allowed,
    any_value(f.zone_code)                               AS zone_code,
    any_value(f.zone_group)                              AS zone_group,
    any_value(f.locality)                                AS locality,
    count(*)                                             AS complaints,
    any_value(h.hours_to_close)                          AS time_to_close_hours,
    CASE WHEN NOT bool_and(f.is_closed) OR any_value(f.hours_allowed) IS NULL THEN NULL
         ELSE any_value(h.hours_to_close) <= any_value(f.hours_allowed) END AS closed_within_allowed
FROM fact_complaint f
JOIN incident_hours h USING (incident_id)
GROUP BY f.incident_id;
