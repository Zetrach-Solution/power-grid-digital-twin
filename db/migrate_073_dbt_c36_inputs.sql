-- migrate_073: what dbt_runner may read for the dbt tests that take over contract C36 (the five grid feature tables of migrate_032 and the 1 km climate normals)
--
-- Written from dbt/grants.yml (the key select_by_migration, "073"); tests/unit/test_migrate_073.py fails if the two disagree.
--
-- Why. Contract C36 (the grid feature tables carry their provenance, conserve the 1 km totals, and are not doubled) becomes seven singular tests of the dbt project
-- (dbt/tests/contracts/c36_*.sql), which the gates workflow's database job runs as dbt_runner. The role could read none of what they check. This migration gives it
-- SELECT on exactly the six relations they read, and nothing else:
--   * grid.feature_dwelling_500m, grid.feature_landuse_500m, grid.feature_census_500m, grid.feature_climate_500m and grid.feature_report (migrate_032);
--   * public_data.climate_mesh_1km, the 1 km climate normals the 500 m climate table copies.
-- The other relations the tests read (grid.cell_500m, public_data.census_mesh_1km) are granted already (034, 052). All six are public data. No view is made and no table is
-- written. grid.pv_station_weight, grid.pv_weight_report and grid.v_pv_generation_station stay closed: the closing assertions check that.
--
-- Lock. The preconditions read the six relations, so this transaction holds ACCESS SHARE on them to the end; lock_timeout makes the migration fail, not queue, if a writer holds
-- one exclusively (the loader dt/grid/features.py --apply rewrites the feature tables). Apply it when no loader run is in progress.
--
-- Needs 030 (the role and USAGE on public_data), 032 (the feature tables) and 034 (USAGE on grid). It stops at its first statements if the role, a USAGE or a relation is
-- missing. It refuses to run on any server but the warehouse of record, pgdt-db on ESI (system_identifier 7715257019992313899, the pin of dbt/dbt_project.yml); the retired
-- Windows server gets no new migration.
-- Ends with assertions: SELECT on the six relations and no write on them; SELECT on exactly the relations of grid that grants.yml declares; no CREATE in grid; every granted
-- relation shows a row as the role wherever the owner sees one; no privilege on any FORBIDDEN grid or lab_data table; and still no USAGE on the no_access schemas.
--
-- No transaction control in this file, so governance/migration_engine_reads.py can rehearse it inside a rolled-back transaction, and db/apply_migrations.py runs it in one
-- transaction with its ledger row (db/migration_txn.py).
-- Reversal: REVOKE SELECT ON grid.feature_dwelling_500m, grid.feature_landuse_500m, grid.feature_census_500m, grid.feature_climate_500m, grid.feature_report,
--                  public_data.climate_mesh_1km FROM dbt_runner;
--           DELETE FROM metadata.schema_migrations WHERE version = '073';

-- 0. the refusal: only the warehouse of record
DO $$
DECLARE
  got text;
BEGIN
  SELECT system_identifier::text INTO got FROM pg_control_system();
  IF got IS DISTINCT FROM '7715257019992313899' THEN
    RAISE EXCEPTION 'migrate_073 refuses to run: this server''s system_identifier is % and pgdt-db''s is 7715257019992313899.', got;
  END IF;
END $$;

SET LOCAL lock_timeout = '10s';

-- 1. the preconditions: the role, its USAGE on grid and public_data, the six relations; then one read of each
DO $$
DECLARE
  missing text;
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dbt_runner') THEN
    RAISE EXCEPTION 'migrate_073: the role dbt_runner does not exist (migrate_030 has not been applied)';
  END IF;
  IF NOT has_schema_privilege('dbt_runner', 'public_data', 'USAGE') THEN
    RAISE EXCEPTION 'migrate_073: dbt_runner lacks USAGE on public_data (migrate_030 has not been applied)';
  END IF;
  IF NOT has_schema_privilege('dbt_runner', 'grid', 'USAGE') THEN
    RAISE EXCEPTION 'migrate_073: dbt_runner lacks USAGE on grid (migrate_034 has not been applied)';
  END IF;
  SELECT string_agg(d.s || '.' || d.t, ', ') INTO missing FROM (VALUES
    ('grid', 'feature_dwelling_500m'),
    ('grid', 'feature_landuse_500m'),
    ('grid', 'feature_census_500m'),
    ('grid', 'feature_climate_500m'),
    ('grid', 'feature_report'),
    ('public_data', 'climate_mesh_1km')) d(s, t)
   WHERE to_regclass(d.s || '.' || d.t) IS NULL;
  IF missing IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_073: these relations do not exist yet: %', missing;
  END IF;
  PERFORM 1 FROM grid.feature_dwelling_500m LIMIT 1;
  PERFORM 1 FROM grid.feature_landuse_500m LIMIT 1;
  PERFORM 1 FROM grid.feature_census_500m LIMIT 1;
  PERFORM 1 FROM grid.feature_climate_500m LIMIT 1;
  PERFORM 1 FROM grid.feature_report LIMIT 1;
  PERFORM 1 FROM public_data.climate_mesh_1km LIMIT 1;
END $$;

-- 2. what the role may read
GRANT SELECT ON grid.feature_dwelling_500m,
       grid.feature_landuse_500m,
       grid.feature_census_500m,
       grid.feature_climate_500m,
       grid.feature_report,
       public_data.climate_mesh_1km
  TO dbt_runner;

-- 3. the assertions
DO $$
DECLARE
  bad text;
  rel text;
  owner_seen boolean;
  seen boolean;
BEGIN
  SELECT string_agg(r, ', ') INTO bad FROM unnest(ARRAY['grid.feature_dwelling_500m', 'grid.feature_landuse_500m', 'grid.feature_census_500m', 'grid.feature_climate_500m', 'grid.feature_report', 'public_data.climate_mesh_1km']) r
   WHERE NOT has_table_privilege('dbt_runner', r, 'SELECT');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_073: dbt_runner cannot read: %', bad;
  END IF;

  SELECT string_agg(r, ', ') INTO bad FROM unnest(ARRAY['grid.feature_dwelling_500m', 'grid.feature_landuse_500m', 'grid.feature_census_500m', 'grid.feature_climate_500m', 'grid.feature_report', 'public_data.climate_mesh_1km']) r
   WHERE has_table_privilege('dbt_runner', r, 'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_073: dbt_runner can write: %', bad;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_class c, aclexplode(c.relacl) a
              WHERE c.oid = ANY (ARRAY['grid.feature_dwelling_500m'::regclass, 'grid.feature_landuse_500m'::regclass, 'grid.feature_census_500m'::regclass,
                                       'grid.feature_climate_500m'::regclass, 'grid.feature_report'::regclass, 'public_data.climate_mesh_1km'::regclass])
                AND a.grantee = 'dbt_runner'::regrole AND a.privilege_type <> 'SELECT') THEN
    RAISE EXCEPTION 'migrate_073: dbt_runner holds a privilege other than SELECT on a relation of this migration';
  END IF;

  -- grid: exactly the relations grants.yml declares, no CREATE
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
    ('grid', 'pv_cell_weight'),
    ('grid', 'feature_dwelling_500m'),
    ('grid', 'feature_landuse_500m'),
    ('grid', 'feature_census_500m'),
    ('grid', 'feature_climate_500m'),
    ('grid', 'feature_report'));
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_073: dbt_runner can read relations of grid that grants.yml does not declare: %', bad;
  END IF;
  IF has_schema_privilege('dbt_runner', 'grid', 'CREATE') OR has_schema_privilege('dbt_runner', 'public_data', 'CREATE') THEN
    RAISE EXCEPTION 'migrate_073: dbt_runner can create objects in grid or public_data';
  END IF;

  -- readable, not only granted: as the role each relation shows a row wherever the owner sees one
  FOREACH rel IN ARRAY ARRAY['grid.feature_dwelling_500m', 'grid.feature_landuse_500m', 'grid.feature_census_500m', 'grid.feature_climate_500m', 'grid.feature_report', 'public_data.climate_mesh_1km'] LOOP
    EXECUTE format('SELECT EXISTS (SELECT 1 FROM %s)', rel) INTO owner_seen;
    SET LOCAL ROLE dbt_runner;
    EXECUTE format('SELECT EXISTS (SELECT 1 FROM %s)', rel) INTO seen;
    RESET ROLE;
    IF owner_seen AND NOT seen THEN
      RAISE EXCEPTION 'migrate_073: dbt_runner is granted % but reads no row of it', rel;
    END IF;
  END LOOP;

  -- the firewall's grid and lab_data tables that exist are unreadable to it
  SELECT string_agg(f.t, ', ') INTO bad FROM (VALUES ('grid.pv_station_weight'), ('grid.pv_weight_report'), ('grid.v_pv_generation_station'), ('lab_data.pv1_accuracy'), ('lab_data.pv1_haihen_capacity'), ('lab_data.pv1_k_monthly'), ('lab_data.pv1_totalgen_regional'), ('lab_data.pv_estimation_run')) f(t)
   WHERE to_regclass(f.t) IS NOT NULL AND has_table_privilege('dbt_runner', to_regclass(f.t), 'SELECT');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_073: dbt_runner can read tables on the validation firewall: %', bad;
  END IF;

  -- and still no USAGE on the schemas it must not touch (a schema a migration opened by name is left out: lab_data since 047, by SELECT on three relations).
  -- A schema that does not exist grants nothing: the warehouse of record has no proprietary since the NDA data left (#728), and has_schema_privilege
  -- raises on a missing name, so the CASE asks it only of a schema that exists (#552)
  SELECT string_agg(s, ', ') INTO bad FROM (VALUES ('validation'), ('proprietary'), ('raw_data'), ('lab_data')) v(s)
   WHERE s NOT IN ('lab_data')
     AND CASE WHEN to_regnamespace(s) IS NULL THEN false
              ELSE has_schema_privilege('dbt_runner', s, 'USAGE') OR has_schema_privilege('dbt_runner', s, 'CREATE') END;
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_073: dbt_runner has a privilege on a schema it must not touch: %', bad;
  END IF;
END $$;
