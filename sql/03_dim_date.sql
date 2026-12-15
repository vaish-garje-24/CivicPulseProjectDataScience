-- One row per calendar day covered by the data.
CREATE OR REPLACE TABLE dim_date AS
WITH bounds AS (
    SELECT CAST(min(received_at) AS DATE) AS first_day,
           CAST(greatest(max(received_at), max(closed_at)) AS DATE) AS last_day
    FROM clean_complaints
)
SELECT
    CAST(d AS DATE)                    AS date,
    year(d)                            AS year,
    month(d)                           AS month,
    strftime(d, '%Y-%m')               AS year_month,
    isodow(d)                          AS iso_weekday,   -- 1 = Monday
    isodow(d) <= 5                     AS is_weekday
FROM bounds, range(first_day, last_day + INTERVAL 1 DAY, INTERVAL 1 DAY) AS t(d);
