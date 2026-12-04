-- migrate_050: what dbt_runner may read for the japan_land and mesh_grid models (public_data.admin_boundaries, canonical.japan_land, canonical.mesh_grid)
--
-- GENERATED from dbt/grants.yml (the key select_by_migration, "050") by db/generate_migrate_050.py.
-- Do not edit it by hand: edit grants.yml and run the generator (a unit test fails if the two disagree).
--
-- Why. The next two dbt models are checked against hand-built tables of the same names, which the role could not read ("permission denied"): japan_land, built from the
-- administrative boundaries, and mesh_grid, the national 1 km grid, built from the same boundaries. This migration grants SELECT on exactly the three relations above and
-- nothing else. They are the estimating side's own geometry, not the answer key: nothing on the validation firewall's list is granted, and the closing assertions check that
-- none of it is readable. USAGE on public_data and canonical already exists from 030, so no schema privilege is granted. None of the three has row-level security (checked
-- on the development database), and the closing assertion reads each as the role, so a policy added later cannot make a grant read as empty without failing a run (the lesson of 048).
-- public_data.mesh_population is not needed by either model and is not granted.
--
-- Needs 030 (the role and USAGE on both schemas). It stops at its first statements if the role, a USAGE or a relation is missing. It refuses to run on any server but pgdt-db
-- (the same pin as migrate_030).
-- Ends with assertions: SELECT on exactly the relations of public_data and canonical that grants.yml declares, no write and no CREATE there, as the role each of the three shows
-- a row wherever the owner sees one, no privilege on any FORBIDDEN grid or lab_data table, and still no USAGE on the no_access schemas.
--
-- No transaction control in this file, so governance/migration_engine_reads.py can rehearse it inside a rolled-back transaction.
-- Reversal: REVOKE SELECT ON public_data.admin_boundaries, canonical.japan_land, canonical.mesh_grid FROM dbt_runner;
--           DELETE FROM metadata.schema_migrations WHERE version = '050';

-- 0. the refusal: only the development server
DO $$
DECLARE
  got text;
BEGIN
  SELECT system_identifier::text INTO got FROM pg_control_system();
  IF got IS DISTINCT FROM '7652183840304943142' THEN
    RAISE EXCEPTION 'migrate_050 refuses to run: this server''s system_identifier is % and pgdt-db''s is 7652183840304943142.', got;
  END IF;
END $$;

-- 1. the preconditions: the role, its USAGE on both schemas and the three relations exist
DO $$
DECLARE
  missing text;
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dbt_runner') THEN
    RAISE EXCEPTION 'migrate_050: the role dbt_runner does not exist (migrate_030 has not been applied)';
  END IF;
  IF NOT has_schema_privilege('dbt_runner', 'public_data', 'USAGE') OR NOT has_schema_privilege('dbt_runner', 'canonical', 'USAGE') THEN
    RAISE EXCEPTION 'migrate_050: dbt_runner lacks USAGE on public_data or canonical (migrate_030 has not been applied)';
  END IF;
  SELECT string_agg(d.s || '.' || d.t, ', ') INTO missing FROM (VALUES
    ('public_data', 'admin_boundaries'),
    ('canonical', 'japan_land'),
    ('canonical', 'mesh_grid')) d(s, t)
   WHERE to_regclass(d.s || '.' || d.t) IS NULL;
  IF missing IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_050: these relations do not exist yet: %', missing;
  END IF;
END $$;

-- 2. what it may read
GRANT SELECT ON public_data.admin_boundaries,
       canonical.japan_land,
       canonical.mesh_grid
  TO dbt_runner;

-- 3. the assertions
DO $$
DECLARE
  bad text;
  rel text;
  owner_seen boolean;
  seen boolean;
BEGIN
  SELECT string_agg(r, ', ') INTO bad FROM unnest(ARRAY['public_data.admin_boundaries', 'canonical.japan_land', 'canonical.mesh_grid']) r
   WHERE NOT has_table_privilege('dbt_runner', r, 'SELECT');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_050: dbt_runner cannot read: %', bad;
  END IF;

  SELECT string_agg(n.nspname || '.' || c.relname, ', ') INTO bad
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname = 'public_data' AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
     AND has_table_privilege('dbt_runner', c.oid, 'SELECT')
     AND (n.nspname, c.relname) NOT IN (VALUES
    ('public_data', 'admin_boundaries'),
    ('public_data', 'flow_estimation_input'),
    ('public_data', 'pv_com_mesh_1km'),
    ('public_data', 'pv_mesh_1km'));
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_050: dbt_runner can read public_data relations that grants.yml does not declare: %', bad;
  END IF;

  SELECT string_agg(n.nspname || '.' || c.relname, ', ') INTO bad
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname = 'canonical' AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
     AND has_table_privilege('dbt_runner', c.oid, 'SELECT')
     AND (n.nspname, c.relname) NOT IN (VALUES
    ('canonical', 'japan_land'),
    ('canonical', 'mesh_grid'),
    ('canonical', 'mesh_substation_allocation'),
    ('canonical', 'station_features'),
    ('canonical', 'substation_mesh'),
    ('canonical', 'substation_pv'),
    ('canonical', 'v_station_key_master'));
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_050: dbt_runner can read canonical relations that grants.yml does not declare: %', bad;
  END IF;

  SELECT string_agg(n.nspname || '.' || c.relname, ', ') INTO bad
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname IN ('public_data', 'canonical') AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
     AND has_table_privilege('dbt_runner', c.oid, 'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_050: dbt_runner can write in public_data or canonical: %', bad;
  END IF;
  IF has_schema_privilege('dbt_runner', 'public_data', 'CREATE') OR has_schema_privilege('dbt_runner', 'canonical', 'CREATE') THEN
    RAISE EXCEPTION 'migrate_050: dbt_runner can create objects in public_data or canonical';
  END IF;

  -- readable, not only granted: as the role each relation shows a row wherever the owner sees one
  FOREACH rel IN ARRAY ARRAY['public_data.admin_boundaries', 'canonical.japan_land', 'canonical.mesh_grid'] LOOP
    EXECUTE format('SELECT EXISTS (SELECT 1 FROM %s)', rel) INTO owner_seen;
    SET LOCAL ROLE dbt_runner;
    EXECUTE format('SELECT EXISTS (SELECT 1 FROM %s)', rel) INTO seen;
    RESET ROLE;
    IF owner_seen AND NOT seen THEN
      RAISE EXCEPTION 'migrate_050: dbt_runner is granted % but reads no row of it', rel;
    END IF;
  END LOOP;

  -- the firewall's grid and lab_data tables that exist are unreadable to it
  SELECT string_agg(f.t, ', ') INTO bad FROM (VALUES ('grid.pv_station_weight'), ('grid.pv_weight_report'), ('grid.v_pv_generation_station'), ('lab_data.pv1_accuracy'), ('lab_data.pv1_haihen_capacity'), ('lab_data.pv1_k_monthly'), ('lab_data.pv1_totalgen_regional'), ('lab_data.pv_estimation_run')) f(t)
   WHERE to_regclass(f.t) IS NOT NULL AND has_table_privilege('dbt_runner', to_regclass(f.t), 'SELECT');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_050: dbt_runner can read tables on the validation firewall: %', bad;
  END IF;

  -- and still no USAGE on the schemas it must not touch (a schema a migration opened by name is left out: lab_data since 047, by SELECT on three relations)
  SELECT string_agg(s, ', ') INTO bad FROM (VALUES ('validation'), ('proprietary'), ('raw_data'), ('lab_data')) v(s)
   WHERE s NOT IN ('lab_data') AND (has_schema_privilege('dbt_runner', s, 'USAGE') OR has_schema_privilege('dbt_runner', s, 'CREATE'));
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_050: dbt_runner has a privilege on a schema it must not touch: %', bad;
  END IF;
END $$;
