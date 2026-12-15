-- One row per complaint type, with the time allowed and which clock it runs on.
-- Source: config/standards.csv (the client's service standards).
CREATE OR REPLACE TABLE dim_category AS
SELECT
    category_code,
    category_name,
    CAST(hours_allowed AS DOUBLE) AS hours_allowed,
    clock                                   -- '24h' or 'working'
FROM ref_standards;
