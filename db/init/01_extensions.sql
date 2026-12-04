-- ===========================================================================
-- 01_extensions.sql: enable the extensions
-- Runs automatically as the postgres superuser on the first start.
-- ===========================================================================

-- PostGIS: spatial data (coordinates, polygons, spatial joins, CRS transforms)
-- e.g. the spatial join from mesh to transformer, Voronoi partitions, projection with ST_Transform
CREATE EXTENSION IF NOT EXISTS postgis;

-- raster is not needed for now; enable it later for satellite imagery or VIIRS night lights:
-- CREATE EXTENSION IF NOT EXISTS postgis_raster;

-- pgcrypto: column-level encryption (for sensitive fields such as large-customer names and customer ids)
-- e.g. pgp_sym_encrypt('customer name', :key) / pgp_sym_decrypt(...)
CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- pg_trgm: fuzzy search and partial-match indexes on text that includes Japanese
-- e.g. fuzzy search on substation names
CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- ---------------------------------------------------------------------------
-- [If TimescaleDB is added later]
-- The official postgis image does not include TimescaleDB.
-- When the time series grow (beyond about 100 million rows) and aggregation slows,
-- switch the image in docker-compose.yml to timescale/timescaledb-ha:pg16,
-- enable the line below and turn estimated_demand / utility_flow into hypertables.
--   CREATE EXTENSION IF NOT EXISTS timescaledb;
-- (The switch needs a dump and restore. See docs/architecture.md.)
-- ---------------------------------------------------------------------------

\echo 'Extensions enabled: postgis, pgcrypto, pg_trgm'
