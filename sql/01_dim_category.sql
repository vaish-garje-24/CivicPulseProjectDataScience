-- One row per complaint category.
-- Names and whether it counts in the measures: config/categories.csv.
-- Time allowed and clock: the client's targets file (R18, R19).
-- Billing is excluded from every measure (BRD 5.2, rule 4). Tanker requests
-- have no time allowed and are excluded until open point 5 is answered.
CREATE OR REPLACE TABLE dim_category AS
SELECT
    c.category_code,
    c.category_name,
    lower(c.in_measures) = 'true'     AS in_measures,
    t.hours_allowed,
    t.clock,                           -- 'WORKING' (10:00-17:30 Mon-Sat) or '24X7'
    c.note
FROM ref_categories c
LEFT JOIN ref_targets t USING (category_code);
