-- migrate_pub_006: the two headroom tables a signed-in member may read move from schema pub_internal to schema pub (decision 0038 point 2)
--
-- Hand-written. Decision 0038 point 2 lets a signed-in member see the load side of headroom, the basis marker and the full reason. The wall of this database is the
-- schema (Lead ruling 2026-10-22, kept by the Lead on 2026-10-28): whatever pub_api_ro reads is in schema pub, and pub_api_ro still has no USAGE on pub_internal.
-- So the two tables the member view now reads move:
--     pub_internal.headroom_load   ->  pub.headroom_load    (load headroom of z1 stations with a value; the same columns as before)
--     pub_internal.headroom_flags  ->  pub.headroom_flags   (the basis marker and the full reason, both kinds; the same columns as before)
-- ALTER TABLE ... SET SCHEMA changes the catalogue entry only: no row is rewritten, the primary keys, checks and TOAST settings come with the table, and pub_api_internal
-- keeps its SELECT. pub_api_ro gets SELECT on exactly these two. Both tables hold nothing that singles out a held-back station beyond what decision 0038 opens: neither
-- carries the validation tier, the series basis, the engine layer or an eligibility flag (those stay in pub_internal.station_internal, which does not move). Nothing
-- from the schemas that hold truth, NDA or Zenrin data is involved: they do not exist in this database.
-- The catalogue row of each table changes from lab to public, citing the decision. migrate_pub_003 is not edited: it was written for the state before this move
-- and stays byte-identical (db/pub/grants.yml `moved` records this; db/pub/generate_pub_003.py renders 003 from the earlier state).
-- It ends with assertions that read the privileges and the schemas back from the catalogue, for both API roles, and stops if anything differs.
-- No transaction control in this file: db/pub/apply_pub.py runs it with psql -1 together with its schema_migrations record.
-- Reversal (before pub_api_ro's reads are relied on): REVOKE SELECT ON pub.headroom_load, pub.headroom_flags FROM pub_api_ro;
--   SET ROLE pub_owner; ALTER TABLE pub.headroom_load SET SCHEMA pub_internal; ALTER TABLE pub.headroom_flags SET SCHEMA pub_internal; RESET ROLE;
--   UPDATE metadata.table_catalog SET schema_name = 'pub_internal', sensitivity = 'lab', source = 'migrate_pub_002' WHERE schema_name = 'pub' AND table_name IN ('headroom_load', 'headroom_flags');
--   DELETE FROM metadata.schema_migrations WHERE version = 'pub_006';

-- 0. the refusal and the preconditions
DO $$
BEGIN
  IF current_database() <> 'pgdt_pub' THEN
    RAISE EXCEPTION 'migrate_pub_006 refuses to run in database %: it runs only in pgdt_pub', current_database();
  END IF;
  IF to_regclass('pub_internal.headroom_load') IS NULL OR to_regclass('pub_internal.headroom_flags') IS NULL THEN
    RAISE EXCEPTION 'migrate_pub_006: pub_internal.headroom_load or pub_internal.headroom_flags does not exist (migrate_pub_002 has not been applied, or this file has)';
  END IF;
  IF to_regclass('pub.headroom_load') IS NOT NULL OR to_regclass('pub.headroom_flags') IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_pub_006: pub.headroom_load or pub.headroom_flags already exists';
  END IF;
  IF to_regclass('metadata.table_catalog') IS NULL THEN
    RAISE EXCEPTION 'migrate_pub_006: metadata.table_catalog does not exist (migrate_pub_001 has not been applied)';
  END IF;
  IF NOT has_table_privilege('pub_api_internal', 'pub_internal.headroom_load', 'SELECT') THEN
    RAISE EXCEPTION 'migrate_pub_006: migrate_pub_003 has not been applied (pub_api_internal cannot read pub_internal.headroom_load)';
  END IF;
END $$;

-- 1. the move
SET ROLE pub_owner;

ALTER TABLE pub_internal.headroom_load  SET SCHEMA pub;
ALTER TABLE pub_internal.headroom_flags SET SCHEMA pub;

RESET ROLE;

-- 2. the member role reads exactly these two more; the internal role kept its grants with the tables
GRANT SELECT ON pub.headroom_load, pub.headroom_flags TO pub_api_ro;

-- 3. the classification: served to members since decision 0038 point 2
UPDATE metadata.table_catalog
   SET schema_name = 'pub',
       sensitivity = 'public',
       description = 'member-safe read model, served to the member and internal views (decision 0038 point 2: a signed-in member sees the load side of headroom, the basis marker and the full reason)',
       source      = 'migrate_pub_006'
 WHERE schema_name = 'pub_internal' AND table_name IN ('headroom_load', 'headroom_flags');

-- 4. the assertions, read back from the catalogue
DO $$
DECLARE
  got  text[];
  want text[];
BEGIN
  IF (SELECT count(*) FROM metadata.table_catalog WHERE schema_name = 'pub' AND table_name IN ('headroom_load', 'headroom_flags') AND sensitivity = 'public' AND source = 'migrate_pub_006') <> 2
     OR EXISTS (SELECT 1 FROM metadata.table_catalog WHERE schema_name = 'pub_internal' AND table_name IN ('headroom_load', 'headroom_flags')) THEN
    RAISE EXCEPTION 'migrate_pub_006: the catalogue rows of the two tables are not (pub, public) only';
  END IF;
  IF to_regclass('pub_internal.headroom_load') IS NOT NULL OR to_regclass('pub_internal.headroom_flags') IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_pub_006: a headroom table is still in pub_internal';
  END IF;
  -- the member role: SELECT (on a table or any column) on exactly the end-state list of db/pub/grants.yml, and no USAGE on pub_internal
  SELECT coalesce(array_agg(n.nspname || '.' || c.relname ORDER BY (n.nspname || '.' || c.relname) COLLATE "C"), '{}') INTO got
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname IN ('pub', 'pub_internal', 'metadata', 'tenancy') AND c.relkind IN ('r', 'p', 'v', 'm', 'f') AND has_any_column_privilege('pub_api_ro', c.oid, 'SELECT');
  SELECT coalesce(array_agg(x ORDER BY x COLLATE "C"), '{}') INTO want FROM unnest(ARRAY[
    'pub.area', 'pub.finding', 'pub.frames', 'pub.headroom_flags', 'pub.headroom_load', 'pub.key_number', 'pub.product_copy', 'pub.service_area', 'pub.station',
    'pub.station_headroom', 'pub.station_mean', 'pub.station_rank', 'pub.station_series', 'pub.station_typical', 'pub.area_series',
    'metadata.build_info', 'metadata.metric_catalogue', 'metadata.build_definition']::text[]) x;
  IF got IS DISTINCT FROM want THEN
    RAISE EXCEPTION 'migrate_pub_006: pub_api_ro can read % but grants.yml declares %', got, want;
  END IF;
  IF has_schema_privilege('pub_api_ro', 'pub_internal', 'USAGE') THEN
    RAISE EXCEPTION 'migrate_pub_006: pub_api_ro has USAGE on pub_internal';
  END IF;
  -- the internal role: the same, plus the three tables that stay in pub_internal
  SELECT coalesce(array_agg(n.nspname || '.' || c.relname ORDER BY (n.nspname || '.' || c.relname) COLLATE "C"), '{}') INTO got
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname IN ('pub', 'pub_internal', 'metadata', 'tenancy') AND c.relkind IN ('r', 'p', 'v', 'm', 'f') AND has_any_column_privilege('pub_api_internal', c.oid, 'SELECT');
  SELECT coalesce(array_agg(x ORDER BY x COLLATE "C"), '{}') INTO want FROM unnest(ARRAY[
    'pub.area', 'pub.finding', 'pub.frames', 'pub.headroom_flags', 'pub.headroom_load', 'pub.key_number', 'pub.product_copy', 'pub.service_area', 'pub.station',
    'pub.station_headroom', 'pub.station_mean', 'pub.station_rank', 'pub.station_series', 'pub.station_typical', 'pub.area_series',
    'pub_internal.finding', 'pub_internal.station_internal', 'pub_internal.station_rank_strict',
    'metadata.build_info', 'metadata.metric_catalogue', 'metadata.build_definition']::text[]) x;
  IF got IS DISTINCT FROM want THEN
    RAISE EXCEPTION 'migrate_pub_006: pub_api_internal can read % but grants.yml declares %', got, want;
  END IF;
  -- nobody gained a write: neither API role can update, delete or truncate anything
  IF EXISTS (SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
              WHERE n.nspname IN ('pub', 'pub_internal') AND c.relkind IN ('r', 'p')
                AND (has_table_privilege('pub_api_ro', c.oid, 'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER')
                  OR has_table_privilege('pub_api_internal', c.oid, 'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER'))) THEN
    RAISE EXCEPTION 'migrate_pub_006: an API role can write to a table of pub or pub_internal';
  END IF;
  -- the moved tables carry nothing from the validation tier
  IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = 'pub' AND table_name IN ('headroom_load', 'headroom_flags')
                AND column_name IN ('validation_tier', 'series_basis', 'ineligible_reason', 'rank_eligible_strict', 'load_eligible', 'layer')) THEN
    RAISE EXCEPTION 'migrate_pub_006: a moved table carries a column of the validation tier or the engine layer';
  END IF;
END $$;
