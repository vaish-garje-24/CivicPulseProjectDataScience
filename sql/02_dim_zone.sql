-- One row per zone code as it appears in the register.
-- Zone 7 was split into 7A and 7B from April 2026; zone_group rolls them up
-- to Zone 7 so the twelve months compare like with like.
-- Complaints with no zone are reported under Unallocated (BRD rule 5).
CREATE OR REPLACE TABLE dim_zone AS
SELECT zone_code, zone_name, zone_group
FROM ref_zones;
