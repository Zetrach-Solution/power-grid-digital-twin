-- migrate_051: what dbt_runner may read of canonical for the mesh-to-city model (canonical.mesh_city_map, the comparison target of the strangler proof)
--
-- GENERATED from dbt/grants.yml (the key select_by_migration, "051") by db/generate_migrate_051.py.
-- Do not edit it by hand: edit grants.yml and run the generator (a unit test fails if the two disagree).
--
-- Why. The next dbt model, canonical.mesh_city_map, gives the city of each 1 km mesh cell, and is checked against the hand-built table of the same name, which the role could not read
-- ("permission denied"). This migration grants SELECT on exactly that table and nothing else. It is the estimating side's own mesh-to-city map, not the answer key: nothing on the
-- validation firewall's list is granted, and the closing assertions check that none of it is readable. USAGE on canonical already exists from 030, so no schema privilege is granted.
-- The table has no row-level security (checked on the development database), and the closing assertion reads it as the role, so a policy added later cannot make the grant read as
-- empty without failing a run (the lesson of 048).
--
-- Needs 030 (the role and USAGE on canonical). It stops at its first statements if the role, the USAGE or the table is missing. It refuses to run on any server but pgdt-db
-- (the same pin as migrate_030).
-- Ends with assertions: SELECT on exactly the relations of canonical that grants.yml declares, no write and no CREATE there, as the role, canonical.mesh_city_map shows a row wherever the owner sees one,
-- no privilege on any FORBIDDEN grid or lab_data table, and still no USAGE on the no_access schemas.
--
-- No transaction control in this file, so governance/migration_engine_reads.py can rehearse it inside a rolled-back transaction.
-- Reversal: REVOKE SELECT ON canonical.mesh_city_map FROM dbt_runner;
--           DELETE FROM metadata.schema_migrations WHERE version = '051';

-- 0. the refusal: only the development server
DO $$
DECLARE
  got text;
BEGIN
  SELECT system_identifier::text INTO got FROM pg_control_system();
  IF got IS DISTINCT FROM '7652183840304943142' THEN
    RAISE EXCEPTION 'migrate_051 refuses to run: this server''s system_identifier is % and pgdt-db''s is 7652183840304943142.', got;
  END IF;
END $$;

-- 1. the preconditions: the role, its USAGE on canonical and the table exist
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dbt_runner') THEN
    RAISE EXCEPTION 'migrate_051: the role dbt_runner does not exist (migrate_030 has not been applied)';
  END IF;
  IF NOT has_schema_privilege('dbt_runner', 'canonical', 'USAGE') THEN
    RAISE EXCEPTION 'migrate_051: dbt_runner has no USAGE on canonical (migrate_030 has not been applied)';
  END IF;
  IF to_regclass('canonical.mesh_city_map') IS NULL THEN
    RAISE EXCEPTION 'migrate_051: canonical.mesh_city_map does not exist yet';
  END IF;
END $$;

-- 2. what it may read
GRANT SELECT ON canonical.mesh_city_map
  TO dbt_runner;

-- 3. the assertions
DO $$
DECLARE
  bad text;
  owner_seen boolean;
  seen boolean;
BEGIN
  IF NOT has_table_privilege('dbt_runner', 'canonical.mesh_city_map', 'SELECT') THEN
    RAISE EXCEPTION 'migrate_051: dbt_runner cannot read canonical.mesh_city_map';
  END IF;

  SELECT string_agg(n.nspname || '.' || c.relname, ', ') INTO bad
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname = 'canonical' AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
     AND has_table_privilege('dbt_runner', c.oid, 'SELECT')
     AND (n.nspname, c.relname) NOT IN (VALUES
    ('canonical', 'japan_land'),
    ('canonical', 'mesh_city_map'),
    ('canonical', 'mesh_grid'),
    ('canonical', 'mesh_substation_allocation'),
    ('canonical', 'station_features'),
    ('canonical', 'substation_mesh'),
    ('canonical', 'substation_pv'),
    ('canonical', 'v_station_key_master'));
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_051: dbt_runner can read canonical relations that grants.yml does not declare: %', bad;
  END IF;

  SELECT string_agg(n.nspname || '.' || c.relname, ', ') INTO bad
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname = 'canonical' AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
     AND has_table_privilege('dbt_runner', c.oid, 'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_051: dbt_runner can write in canonical: %', bad;
  END IF;
  IF has_schema_privilege('dbt_runner', 'canonical', 'CREATE') THEN
    RAISE EXCEPTION 'migrate_051: dbt_runner can create objects in canonical';
  END IF;

  -- readable, not only granted: as the role the table shows a row wherever the owner sees one
  EXECUTE 'SELECT EXISTS (SELECT 1 FROM canonical.mesh_city_map)' INTO owner_seen;
  SET LOCAL ROLE dbt_runner;
  EXECUTE 'SELECT EXISTS (SELECT 1 FROM canonical.mesh_city_map)' INTO seen;
  RESET ROLE;
  IF owner_seen AND NOT seen THEN
    RAISE EXCEPTION 'migrate_051: dbt_runner is granted canonical.mesh_city_map but reads no row of it';
  END IF;

  -- the firewall's grid and lab_data tables that exist are unreadable to it
  SELECT string_agg(f.t, ', ') INTO bad FROM (VALUES ('grid.pv_station_weight'), ('grid.pv_weight_report'), ('grid.v_pv_generation_station'), ('lab_data.pv1_accuracy'), ('lab_data.pv1_haihen_capacity'), ('lab_data.pv1_k_monthly'), ('lab_data.pv1_totalgen_regional'), ('lab_data.pv_estimation_run')) f(t)
   WHERE to_regclass(f.t) IS NOT NULL AND has_table_privilege('dbt_runner', to_regclass(f.t), 'SELECT');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_051: dbt_runner can read tables on the validation firewall: %', bad;
  END IF;

  -- and still no USAGE on the schemas it must not touch (a schema a migration opened by name is left out: lab_data since 047, by SELECT on three relations)
  SELECT string_agg(s, ', ') INTO bad FROM (VALUES ('validation'), ('proprietary'), ('raw_data'), ('lab_data')) v(s)
   WHERE s NOT IN ('lab_data') AND (has_schema_privilege('dbt_runner', s, 'USAGE') OR has_schema_privilege('dbt_runner', s, 'CREATE'));
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_051: dbt_runner has a privilege on a schema it must not touch: %', bad;
  END IF;
END $$;
