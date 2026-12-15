-- One row per incident (client's rule: a burst main is ONE incident as well as
-- many complaints). An incident opens with its first complaint and is closed
-- only when all its complaints are closed.
-- Multi-complaint incidents are on the 24h clock (burst mains), so the elapsed
-- time is first received -> last closed. Single-complaint incidents keep the
-- complaint's own time on its own clock.
CREATE OR REPLACE TABLE fact_incident AS
WITH g AS (
    SELECT
        incident_id,
        arg_min(category_code, received_at)          AS category_code,
        arg_min(zone_code, received_at)              AS zone_code,
        min(received_at)                             AS received_at,
        CASE WHEN bool_and(is_closed) THEN max(closed_at) END AS closed_at,
        count(*)                                     AS complaints,
        max(time_to_close_hours)                     AS single_time_to_close
    FROM fact_complaint
    GROUP BY incident_id
)
SELECT
    g.incident_id,
    g.received_at,
    CAST(g.received_at AS DATE)                      AS received_date,
    g.closed_at,
    g.closed_at IS NOT NULL                          AS is_closed,
    g.category_code,
    g.zone_code,
    g.complaints,
    k.clock,
    k.hours_allowed,
    CASE WHEN g.closed_at IS NULL THEN NULL
         WHEN g.complaints = 1 THEN g.single_time_to_close
         ELSE date_diff('second', g.received_at, g.closed_at) / 3600.0
    END                                              AS time_to_close_hours,
    CASE WHEN g.closed_at IS NULL THEN NULL
         WHEN g.complaints = 1 THEN g.single_time_to_close <= k.hours_allowed
         ELSE date_diff('second', g.received_at, g.closed_at) / 3600.0 <= k.hours_allowed
    END                                              AS closed_within_allowed
FROM g
JOIN dim_category k USING (category_code);
