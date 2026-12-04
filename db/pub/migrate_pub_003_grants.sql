-- migrate_pub_003: what each role of the publication database may touch (decision 0033, design note section 2)
--
-- GENERATED from db/pub/grants.yml by db/pub/generate_pub_003.py. Do not edit it by hand: edit grants.yml and run the generator
-- (a unit test fails if the two disagree).
--
-- pub_api_ro (the member view) reads the 13 member-safe read models of schema pub and three reference tables, and has no USAGE on pub_internal;
-- pub_api_internal (the internal view) reads those and the 5 tables of pub_internal; pub_log_w inserts into the access log and reads nothing; pub_log_r reads the log.
-- Nobody holds UPDATE, DELETE, TRUNCATE, REFERENCES or TRIGGER on anything, and pub_owner is used by migrations only.
-- It stops at its first statements if migrate_pub_001 or 002 has not run, and it ends with assertions that read the privileges back from the catalogue.
-- No transaction control. Reversal: REVOKE ALL ON ALL TABLES IN SCHEMA pub, pub_internal, metadata FROM pub_api_ro, pub_api_internal, pub_log_w, pub_log_r;
--   REVOKE ALL ON SCHEMA pub, pub_internal, metadata FROM pub_api_ro, pub_api_internal, pub_log_w, pub_log_r;  DELETE FROM metadata.schema_migrations WHERE version = 'pub_003';

-- 0. the refusal and the preconditions
DO $$
DECLARE
  missing text;
BEGIN
  IF current_database() <> 'pgdt_pub' THEN
    RAISE EXCEPTION 'migrate_pub_003 refuses to run in database %: it runs only in pgdt_pub', current_database();
  END IF;
  SELECT string_agg(d.s || '.' || d.t, ', ') INTO missing FROM (VALUES ('pub', 'area'), ('pub', 'finding'), ('pub', 'frames'), ('pub', 'key_number'), ('pub', 'product_copy'), ('pub', 'service_area'), ('pub', 'station'), ('pub', 'station_headroom'), ('pub', 'station_mean'), ('pub', 'station_rank'), ('pub', 'station_series'), ('pub', 'station_typical'), ('pub', 'area_series'), ('pub_internal', 'finding'), ('pub_internal', 'headroom_flags'), ('pub_internal', 'headroom_load'), ('pub_internal', 'station_internal'), ('pub_internal', 'station_rank_strict'), ('metadata', 'build_info'), ('metadata', 'metric_catalogue'), ('metadata', 'build_definition'), ('metadata', 'table_catalog'), ('metadata', 'access_log')) d(s, t)
   WHERE to_regclass(d.s || '.' || d.t) IS NULL;
  IF missing IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_pub_003: these tables do not exist yet (apply migrate_pub_001 and 002 first): %', missing;
  END IF;
END $$;

-- 1. nothing is open by default (repeated here from migrate_pub_001 on purpose: a restored copy does not carry the public schema's privileges,
--    and re-applying this file closes it), then the grants
REVOKE ALL ON SCHEMA public FROM PUBLIC;
REVOKE ALL ON DATABASE pgdt_pub FROM PUBLIC;
GRANT CONNECT ON DATABASE pgdt_pub TO pub_api_ro, pub_api_internal, pub_log_w, pub_log_r;
GRANT USAGE ON SCHEMA pub, metadata TO pub_api_ro;
GRANT SELECT ON pub.area, pub.finding, pub.frames, pub.key_number, pub.product_copy, pub.service_area, pub.station, pub.station_headroom, pub.station_mean, pub.station_rank, pub.station_series, pub.station_typical, pub.area_series, metadata.build_info, metadata.metric_catalogue, metadata.build_definition TO pub_api_ro;
GRANT USAGE ON SCHEMA pub, metadata, pub_internal TO pub_api_internal;
GRANT SELECT ON pub.area, pub.finding, pub.frames, pub.key_number, pub.product_copy, pub.service_area, pub.station, pub.station_headroom, pub.station_mean, pub.station_rank, pub.station_series, pub.station_typical, pub.area_series, pub_internal.finding, pub_internal.headroom_flags, pub_internal.headroom_load, pub_internal.station_internal, pub_internal.station_rank_strict, metadata.build_info, metadata.metric_catalogue, metadata.build_definition TO pub_api_internal;
GRANT USAGE ON SCHEMA metadata TO pub_log_w;
GRANT INSERT ON metadata.access_log TO pub_log_w;
GRANT USAGE ON SCHEMA metadata TO pub_log_r;
GRANT SELECT ON metadata.access_log TO pub_log_r;

-- 2. the assertions: what each role holds, read back from the catalogue
CREATE FUNCTION pg_temp.pub_assert_role(r text, sel text[], ins text[], usg text[]) RETURNS void LANGUAGE plpgsql AS $f$
DECLARE
  got text[];
  want text[];
  bad text;
BEGIN
  -- SELECT (on the table or on any column of it) on exactly the declared relations, in every schema of this database
  SELECT coalesce(array_agg(n.nspname || '.' || c.relname ORDER BY (n.nspname || '.' || c.relname) COLLATE "C"), '{}') INTO got
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname IN ('pub', 'pub_internal', 'metadata', 'tenancy') AND c.relkind IN ('r', 'p', 'v', 'm', 'f') AND has_any_column_privilege(r, c.oid, 'SELECT');
  SELECT coalesce(array_agg(x ORDER BY x COLLATE "C"), '{}') INTO want FROM unnest(sel) x;
  IF got IS DISTINCT FROM want THEN
    RAISE EXCEPTION 'migrate_pub_003: % can read % but grants.yml declares %', r, got, want;
  END IF;
  -- INSERT on exactly the declared relations
  SELECT coalesce(array_agg(n.nspname || '.' || c.relname ORDER BY (n.nspname || '.' || c.relname) COLLATE "C"), '{}') INTO got
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname IN ('pub', 'pub_internal', 'metadata', 'tenancy') AND c.relkind IN ('r', 'p') AND has_any_column_privilege(r, c.oid, 'INSERT');
  SELECT coalesce(array_agg(x ORDER BY x COLLATE "C"), '{}') INTO want FROM unnest(ins) x;
  IF got IS DISTINCT FROM want THEN
    RAISE EXCEPTION 'migrate_pub_003: % can insert into % but grants.yml declares %', r, got, want;
  END IF;
  -- nothing else is writable
  SELECT string_agg(n.nspname || '.' || c.relname, ', ') INTO bad
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname IN ('pub', 'pub_internal', 'metadata', 'tenancy') AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
     AND (has_table_privilege(r, c.oid, 'UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER') OR has_any_column_privilege(r, c.oid, 'UPDATE,REFERENCES'));
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_pub_003: % can update, delete or truncate: %', r, bad;
  END IF;
  -- USAGE on exactly the declared schemas, and CREATE on none
  SELECT coalesce(array_agg(nspname ORDER BY nspname COLLATE "C"), '{}') INTO got FROM pg_namespace
   WHERE nspname IN ('pub', 'pub_internal', 'metadata', 'tenancy', 'public') AND has_schema_privilege(r, nspname, 'USAGE');
  SELECT coalesce(array_agg(x ORDER BY x COLLATE "C"), '{}') INTO want FROM unnest(usg) x;
  IF got IS DISTINCT FROM want THEN
    RAISE EXCEPTION 'migrate_pub_003: % has USAGE on % but grants.yml declares %', r, got, want;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_namespace WHERE nspname IN ('pub', 'pub_internal', 'metadata', 'tenancy', 'public') AND has_schema_privilege(r, nspname, 'CREATE')) THEN
    RAISE EXCEPTION 'migrate_pub_003: % can create objects in a schema', r;
  END IF;
END $f$;

DO $$
BEGIN
  PERFORM pg_temp.pub_assert_role('pub_api_ro', ARRAY['pub.area', 'pub.finding', 'pub.frames', 'pub.key_number', 'pub.product_copy', 'pub.service_area', 'pub.station', 'pub.station_headroom', 'pub.station_mean', 'pub.station_rank', 'pub.station_series', 'pub.station_typical', 'pub.area_series', 'metadata.build_info', 'metadata.metric_catalogue', 'metadata.build_definition']::text[], ARRAY[]::text[], ARRAY['pub', 'metadata']::text[]);
  PERFORM pg_temp.pub_assert_role('pub_api_internal', ARRAY['pub.area', 'pub.finding', 'pub.frames', 'pub.key_number', 'pub.product_copy', 'pub.service_area', 'pub.station', 'pub.station_headroom', 'pub.station_mean', 'pub.station_rank', 'pub.station_series', 'pub.station_typical', 'pub.area_series', 'pub_internal.finding', 'pub_internal.headroom_flags', 'pub_internal.headroom_load', 'pub_internal.station_internal', 'pub_internal.station_rank_strict', 'metadata.build_info', 'metadata.metric_catalogue', 'metadata.build_definition']::text[], ARRAY[]::text[], ARRAY['pub', 'metadata', 'pub_internal']::text[]);
  PERFORM pg_temp.pub_assert_role('pub_log_w', ARRAY[]::text[], ARRAY['metadata.access_log']::text[], ARRAY['metadata']::text[]);
  PERFORM pg_temp.pub_assert_role('pub_log_r', ARRAY['metadata.access_log']::text[], ARRAY[]::text[], ARRAY['metadata']::text[]);
  -- the tenancy seam is closed to every service role
  IF has_table_privilege('pub_api_ro', 'tenancy.tenant', 'SELECT') OR has_schema_privilege('pub_log_w', 'tenancy', 'USAGE') THEN
    RAISE EXCEPTION 'migrate_pub_003: a service role can reach the tenancy schema';
  END IF;
  -- the development database's schemas are absent from this database
  IF EXISTS (SELECT 1 FROM pg_namespace WHERE nspname IN ('proprietary', 'validation', 'lab_data', 'grid', 'canonical')) THEN
    RAISE EXCEPTION 'migrate_pub_003: this database holds a schema of the development database';
  END IF;
END $$;
