-- migrate_034: what dbt_runner may read of the grid (IWA-123, decision 0007 point 5; the grid tables of migrations 031 to 033)
--
-- GENERATED from dbt/grants.yml (the keys usage_by_migration and select_by_migration, "034") by db/generate_migrate_034.py.
-- Do not edit it by hand: edit grants.yml and run the generator (a unit test fails if the two disagree).
--
-- Why. migrate_030 created the role dbt_runner before the grid tables existed, so it could not grant them. This migration grants
-- USAGE on the schema grid and SELECT on exactly the 9 grid tables dbt declares, and on nothing else in it: not the owner's
-- factorised PV store (grid.pv_station_weight, grid.pv_weight_report, grid.v_pv_generation_station: FORBIDDEN, decision 0013), not
-- the five empty feature tables of 032 (they are granted when they are loaded), and nothing in lab_data.
--
-- Needs 030 (the role), 031 and 033 (the tables it grants, grid.pv_cell_weight comes from 033). It stops at its first
-- statements if the role or any declared table is missing, so it cannot run in a window that lacks one of them.
-- It refuses to run on any server but pgdt-db (the same pin as migrate_030).
-- Ends with assertions: SELECT on exactly the declared grid tables and no other relation of grid, no write and no CREATE in grid, no
-- privilege on any FORBIDDEN grid or lab_data table, and still no USAGE on the no_access schemas.
--
-- No transaction control in this file, so governance/migration_engine_reads.py can rehearse it inside a rolled-back
-- transaction: the engine reads nothing it creates.
-- Reversal: REVOKE SELECT ON ALL TABLES IN SCHEMA grid FROM dbt_runner;  REVOKE USAGE ON SCHEMA grid FROM dbt_runner;
--           DELETE FROM metadata.schema_migrations WHERE version = '034';

-- 0. the refusal: only the development server
DO $$
DECLARE
  got text;
BEGIN
  SELECT system_identifier::text INTO got FROM pg_control_system();
  IF got IS DISTINCT FROM '7652183840304943142' THEN
    RAISE EXCEPTION 'migrate_034 refuses to run: this server''s system_identifier is % and pgdt-db''s is 7652183840304943142.', got;
  END IF;
END $$;

-- 1. the preconditions: the role and every table it is to read exist (a window without 030, 031 or 033 stops here)
DO $$
DECLARE
  missing text;
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dbt_runner') THEN
    RAISE EXCEPTION 'migrate_034: the role dbt_runner does not exist (migrate_030 has not been applied)';
  END IF;
  SELECT string_agg(d.s || '.' || d.t, ', ') INTO missing FROM (VALUES
    ('grid', 'cell_500m'),
    ('grid', 'crosswalk_substation'),
    ('grid', 'crosswalk_municipality'),
    ('grid', 'crosswalk_utility_area'),
    ('grid', 'pv_capacity_cell'),
    ('grid', 'substation_pv_area_weighted'),
    ('grid', 'pv_rollup_report'),
    ('grid', 'pv_rollup_movement'),
    ('grid', 'pv_cell_weight')) d(s, t)
   WHERE to_regclass(d.s || '.' || d.t) IS NULL;
  IF missing IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_034: these tables do not exist yet (apply 026/027, 031 and 033 first): %', missing;
  END IF;
END $$;

-- 2. what it may read of the grid
GRANT USAGE ON SCHEMA grid TO dbt_runner;
GRANT SELECT ON grid.cell_500m,
       grid.crosswalk_substation,
       grid.crosswalk_municipality,
       grid.crosswalk_utility_area,
       grid.pv_capacity_cell,
       grid.substation_pv_area_weighted,
       grid.pv_rollup_report,
       grid.pv_rollup_movement,
       grid.pv_cell_weight
  TO dbt_runner;

-- 3. the assertions
DO $$
DECLARE
  declared int := 9;
  bad text;
  k int;
BEGIN
  SELECT count(*) INTO k FROM (VALUES
    ('grid', 'cell_500m'),
    ('grid', 'crosswalk_substation'),
    ('grid', 'crosswalk_municipality'),
    ('grid', 'crosswalk_utility_area'),
    ('grid', 'pv_capacity_cell'),
    ('grid', 'substation_pv_area_weighted'),
    ('grid', 'pv_rollup_report'),
    ('grid', 'pv_rollup_movement'),
    ('grid', 'pv_cell_weight')) d(s, t)
   WHERE has_table_privilege('dbt_runner', to_regclass(d.s || '.' || d.t), 'SELECT');
  IF k <> declared THEN
    RAISE EXCEPTION 'migrate_034: dbt_runner can read % of the % declared grid tables', k, declared;
  END IF;

  SELECT string_agg(n.nspname || '.' || c.relname, ', ') INTO bad
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname = 'grid' AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
     AND has_table_privilege('dbt_runner', c.oid, 'SELECT')
     AND (n.nspname, c.relname) NOT IN (VALUES
    ('grid', 'cell_500m'),
    ('grid', 'crosswalk_substation'),
    ('grid', 'crosswalk_municipality'),
    ('grid', 'crosswalk_utility_area'),
    ('grid', 'pv_capacity_cell'),
    ('grid', 'substation_pv_area_weighted'),
    ('grid', 'pv_rollup_report'),
    ('grid', 'pv_rollup_movement'),
    ('grid', 'pv_cell_weight'));
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_034: dbt_runner can read grid tables that grants.yml does not declare: %', bad;
  END IF;

  SELECT string_agg(n.nspname || '.' || c.relname, ', ') INTO bad
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname = 'grid' AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
     AND has_table_privilege('dbt_runner', c.oid, 'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_034: dbt_runner can write in grid: %', bad;
  END IF;
  IF has_schema_privilege('dbt_runner', 'grid', 'CREATE') THEN
    RAISE EXCEPTION 'migrate_034: dbt_runner can create objects in grid';
  END IF;

  -- the firewall's grid and lab_data tables that exist are unreadable to it
  SELECT string_agg(f.t, ', ') INTO bad FROM (VALUES ('grid.pv_station_weight'), ('grid.pv_weight_report'), ('grid.v_pv_generation_station'), ('lab_data.pv1_accuracy'), ('lab_data.pv1_haihen_capacity'), ('lab_data.pv1_k_monthly'), ('lab_data.pv1_totalgen_regional'), ('lab_data.pv_estimation_run')) f(t)
   WHERE to_regclass(f.t) IS NOT NULL AND has_table_privilege('dbt_runner', to_regclass(f.t), 'SELECT');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_034: dbt_runner can read tables on the validation firewall: %', bad;
  END IF;

  -- and still no USAGE on the schemas it must not touch
  SELECT string_agg(s, ', ') INTO bad FROM (VALUES ('validation'), ('proprietary'), ('raw_data'), ('lab_data')) v(s)
   WHERE has_schema_privilege('dbt_runner', s, 'USAGE') OR has_schema_privilege('dbt_runner', s, 'CREATE');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_034: dbt_runner has a privilege on a schema it must not touch: %', bad;
  END IF;
END $$;
