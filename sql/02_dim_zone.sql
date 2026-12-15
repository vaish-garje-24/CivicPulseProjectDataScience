-- One row per service area (zone). Source: config/zones.csv.
CREATE OR REPLACE TABLE dim_zone AS
SELECT zone_code, zone_name
FROM ref_zones;
