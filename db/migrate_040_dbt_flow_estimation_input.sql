-- migrate_040: what dbt_runner may read of the estimating side's input view (the dbt source public_data.flow_estimation_input)
--
-- GENERATED from dbt/grants.yml (the key select_by_migration, "040") by db/generate_migrate_040.py.
-- Do not edit it by hand: edit grants.yml and run the generator (a unit test fails if the two disagree).
--
-- Why. dbt declares public_data.flow_estimation_input as a source (catalogue lineage), and migrate_030 could not grant it: it was not declared
-- then. This migration grants SELECT on exactly the 1 relation dbt now declares there and nothing else. USAGE on public_data already exists from 030,
-- so no schema privilege is granted. The view is the estimating side's own input (decision 0003, migrate_028), not the answer key: nothing on the
-- validation firewall's list is granted, and the closing assertions check that none of it is readable.
--
-- Needs 030 (the role and USAGE on public_data) and the view from migrate_004 and migrate_028. It stops at its first statements if the role, the
-- USAGE or the view is missing, so it cannot run in a window that lacks one of them.
-- It refuses to run on any server but pgdt-db (the same pin as migrate_030).
-- Ends with assertions: SELECT on exactly the relations of public_data that grants.yml declares, no write and no CREATE there, no privilege on any
-- FORBIDDEN grid or lab_data table, and still no USAGE on the no_access schemas.
--
-- No transaction control in this file, so governance/migration_engine_reads.py can rehearse it inside a rolled-back
-- transaction: the engine reads nothing it creates.
-- Reversal: REVOKE SELECT ON public_data.flow_estimation_input FROM dbt_runner;
--           DELETE FROM metadata.schema_migrations WHERE version = '040';

-- 0. the refusal: only the development server
DO $$
DECLARE
  got text;
BEGIN
  SELECT system_identifier::text INTO got FROM pg_control_system();
  IF got IS DISTINCT FROM '7652183840304943142' THEN
    RAISE EXCEPTION 'migrate_040 refuses to run: this server''s system_identifier is % and pgdt-db''s is 7652183840304943142.', got;
  END IF;
END $$;

-- 1. the preconditions: the role, its USAGE on public_data and every relation it is to read exist (a window without 030 or the view stops here)
DO $$
DECLARE
  missing text;
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dbt_runner') THEN
    RAISE EXCEPTION 'migrate_040: the role dbt_runner does not exist (migrate_030 has not been applied)';
  END IF;
  IF NOT has_schema_privilege('dbt_runner', 'public_data', 'USAGE') THEN
    RAISE EXCEPTION 'migrate_040: dbt_runner has no USAGE on public_data (migrate_030 has not been applied)';
  END IF;
  SELECT string_agg(d.s || '.' || d.t, ', ') INTO missing FROM (VALUES
    ('public_data', 'flow_estimation_input')) d(s, t)
   WHERE to_regclass(d.s || '.' || d.t) IS NULL;
  IF missing IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_040: these relations do not exist yet (apply 004 and 028 first): %', missing;
  END IF;
END $$;

-- 2. what it may read
GRANT SELECT ON public_data.flow_estimation_input
  TO dbt_runner;

-- 3. the assertions
DO $$
DECLARE
  declared int := 1;
  bad text;
  k int;
BEGIN
  SELECT count(*) INTO k FROM (VALUES
    ('public_data', 'flow_estimation_input')) d(s, t)
   WHERE has_table_privilege('dbt_runner', to_regclass(d.s || '.' || d.t), 'SELECT');
  IF k <> declared THEN
    RAISE EXCEPTION 'migrate_040: dbt_runner can read % of the % declared relations', k, declared;
  END IF;

  SELECT string_agg(n.nspname || '.' || c.relname, ', ') INTO bad
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname = 'public_data' AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
     AND has_table_privilege('dbt_runner', c.oid, 'SELECT')
     AND (n.nspname, c.relname) NOT IN (VALUES
    ('public_data', 'pv_mesh_1km'),
    ('public_data', 'pv_com_mesh_1km'),
    ('public_data', 'flow_estimation_input'));
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_040: dbt_runner can read public_data relations that grants.yml does not declare: %', bad;
  END IF;

  SELECT string_agg(n.nspname || '.' || c.relname, ', ') INTO bad
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname = 'public_data' AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
     AND has_table_privilege('dbt_runner', c.oid, 'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_040: dbt_runner can write in public_data: %', bad;
  END IF;
  IF has_schema_privilege('dbt_runner', 'public_data', 'CREATE') THEN
    RAISE EXCEPTION 'migrate_040: dbt_runner can create objects in public_data';
  END IF;

  -- the firewall's grid and lab_data tables that exist are unreadable to it
  SELECT string_agg(f.t, ', ') INTO bad FROM (VALUES ('grid.pv_station_weight'), ('grid.pv_weight_report'), ('grid.v_pv_generation_station'), ('lab_data.pv1_accuracy'), ('lab_data.pv1_haihen_capacity'), ('lab_data.pv1_k_monthly'), ('lab_data.pv1_totalgen_regional'), ('lab_data.pv_estimation_run')) f(t)
   WHERE to_regclass(f.t) IS NOT NULL AND has_table_privilege('dbt_runner', to_regclass(f.t), 'SELECT');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_040: dbt_runner can read tables on the validation firewall: %', bad;
  END IF;

  -- and still no USAGE on the schemas it must not touch
  SELECT string_agg(s, ', ') INTO bad FROM (VALUES ('validation'), ('proprietary'), ('raw_data'), ('lab_data')) v(s)
   WHERE has_schema_privilege('dbt_runner', s, 'USAGE') OR has_schema_privilege('dbt_runner', s, 'CREATE');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_040: dbt_runner has a privilege on a schema it must not touch: %', bad;
  END IF;
END $$;
