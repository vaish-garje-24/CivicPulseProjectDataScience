-- One row per valid complaint.
-- time_to_close_hours uses the clock of the complaint's category.
-- incident_id: complaints about the same burst main share one incident;
-- every other complaint is its own incident.
CREATE OR REPLACE TABLE fact_complaint AS
SELECT
    c.complaint_id,
    coalesce(c.incident_ref, c.complaint_id)              AS incident_id,
    c.received_at,
    CAST(c.received_at AS DATE)                           AS received_date,
    c.closed_at,
    c.closed_at IS NOT NULL                               AS is_closed,
    c.category_code,
    c.zone_code,
    c.ward,
    c.channel,
    k.clock,
    k.hours_allowed,
    CASE k.clock WHEN 'working' THEN c.hours_working ELSE c.hours_24h END AS time_to_close_hours,
    CASE WHEN c.closed_at IS NULL THEN NULL
         ELSE (CASE k.clock WHEN 'working' THEN c.hours_working ELSE c.hours_24h END) <= k.hours_allowed
    END                                                   AS closed_within_allowed,
    c.source_file
FROM clean_complaints c
JOIN dim_category k USING (category_code);
