-- migrate_065: what dbt_runner may read for the checks of the decision layer that move from governance/check_contracts.py into dbt tests (canonical.hosting_capacity and two views)
--
-- Written from dbt/grants.yml (the keys select_by_migration and views_by_migration, "065"); tests/unit/test_migrate_065.py fails if the two disagree.
--
-- Why. Contracts C3, C5 and C9 and the drift check of #1945 become singular tests of the dbt project (dbt/tests/), which the Airflow DAG pgdt_dbt runs as dbt_runner. The role
-- could read none of what they check: the decision layer's demand (canonical.demand), the run register (lab_data.estimation_run) and the headroom table (canonical.hosting_capacity).
-- This migration gives it exactly what those tests read, and nothing else:
--   * SELECT on canonical.hosting_capacity, the headroom screen per station (public published capacities and a screen over the estimate's own station features), read whole;
--   * canonical.v_demand_values: every row of canonical.demand with four columns, node_id, run_id, ts and demand_mw. Not valid_tier and not confidence: those say which stations
--     have a station-level answer key (sync_canonical.py derives them from the validation outputs), the same fact validation.truth_completeness is on the firewall's list for,
--     and no dbt model or test may read it (contract C4, which needs it, stays in governance/check_contracts.py);
--   * canonical.v_estimation_run_published: every row of lab_data.estimation_run with two columns, run_id and is_published. Not params, metrics or notes: the register also holds
--     figures the validation side writes (t2_capture_pct, from an examiner statistic), and the role reads none of them.
-- Each view is owned by the superuser and is a security_barrier view (the pattern of 047's canonical.v_station_key_master and 052's views). The role gets SELECT on each and no
-- privilege on canonical.demand or lab_data.estimation_run themselves, so the views are the only way in. Nothing on the validation firewall's list is granted: the closing assertions
-- check that none of it is readable. Nothing here writes a table.
--
-- Lock. The preconditions read the three relations, so this transaction holds ACCESS SHARE on them to the end; lock_timeout makes the migration fail, not queue, if a writer holds
-- one exclusively (dt/foundation/hc_engine.py truncates canonical.hosting_capacity). Apply it when no persist, projection or headroom run is in progress.
--
-- Needs 030 (the role and USAGE on canonical) and the three source relations. It stops at its first statements if the role, the USAGE, a relation or a column a view is written for
-- is missing, or if either view already exists (it never replaces a view). It refuses to run on any server but pgdt-db (the same pin as migrate_030).
-- Ends with assertions: each view's column list, text, barrier, row count and one grant; SELECT on exactly the relations of canonical that grants.yml declares; none on
-- canonical.demand or lab_data.estimation_run; no write and no CREATE in canonical; every granted relation shows a row as the role wherever the owner sees one; no privilege on any
-- FORBIDDEN grid or lab_data table; and still no USAGE on the no_access schemas.
--
-- No transaction control in this file, so governance/migration_engine_reads.py can rehearse it inside a rolled-back transaction, and db/apply_migrations.py runs it in one
-- transaction with its ledger row (db/migration_txn.py).
-- Reversal: REVOKE SELECT ON canonical.hosting_capacity, canonical.v_demand_values, canonical.v_estimation_run_published FROM dbt_runner;
--           DROP VIEW canonical.v_demand_values, canonical.v_estimation_run_published;
--           DELETE FROM metadata.schema_migrations WHERE version = '065';

-- 0. the refusal: only the development server
DO $$
DECLARE
  got text;
BEGIN
  SELECT system_identifier::text INTO got FROM pg_control_system();
  IF got IS DISTINCT FROM '7652183840304943142' THEN
    RAISE EXCEPTION 'migrate_065 refuses to run: this server''s system_identifier is % and pgdt-db''s is 7652183840304943142.', got;
  END IF;
END $$;

SET LOCAL lock_timeout = '10s';

-- 1. the preconditions: the role, its USAGE on canonical, the three relations and the columns each view is written for; neither view exists yet; then one read of each
DO $$
DECLARE
  missing text;
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dbt_runner') THEN
    RAISE EXCEPTION 'migrate_065: the role dbt_runner does not exist (migrate_030 has not been applied)';
  END IF;
  IF NOT has_schema_privilege('dbt_runner', 'canonical', 'USAGE') THEN
    RAISE EXCEPTION 'migrate_065: dbt_runner lacks USAGE on canonical (migrate_030 has not been applied)';
  END IF;
  SELECT string_agg(d.s || '.' || d.t, ', ') INTO missing FROM (VALUES
    ('canonical', 'hosting_capacity'),
    ('canonical', 'demand'),
    ('lab_data', 'estimation_run')) d(s, t)
   WHERE to_regclass(d.s || '.' || d.t) IS NULL;
  IF missing IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_065: these relations do not exist yet: %', missing;
  END IF;
  SELECT string_agg(c.col, ', ') INTO missing FROM unnest(ARRAY['node_id', 'run_id', 'ts', 'demand_mw']) c(col)
   WHERE NOT EXISTS (SELECT 1 FROM pg_attribute a WHERE a.attrelid = to_regclass('canonical.demand') AND a.attname = c.col AND a.attnum > 0 AND NOT a.attisdropped);
  IF missing IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_065: canonical.demand does not have the columns the view canonical.v_demand_values is written for (node_id, run_id, ts, demand_mw): % missing', missing;
  END IF;
  SELECT string_agg(c.col, ', ') INTO missing FROM unnest(ARRAY['run_id', 'is_published']) c(col)
   WHERE NOT EXISTS (SELECT 1 FROM pg_attribute a WHERE a.attrelid = to_regclass('lab_data.estimation_run') AND a.attname = c.col AND a.attnum > 0 AND NOT a.attisdropped);
  IF missing IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_065: lab_data.estimation_run does not have the columns the view canonical.v_estimation_run_published is written for (run_id, is_published): % missing', missing;
  END IF;
  IF to_regclass('canonical.v_demand_values') IS NOT NULL OR to_regclass('canonical.v_estimation_run_published') IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_065: a view of this migration already exists; this migration never replaces a view';
  END IF;
  PERFORM 1 FROM canonical.hosting_capacity LIMIT 1;
  PERFORM 1 FROM canonical.demand LIMIT 1;
  PERFORM 1 FROM lab_data.estimation_run LIMIT 1;
END $$;

-- 2. the views, and what the role may read
CREATE VIEW canonical.v_demand_values WITH (security_barrier = true) AS
  SELECT node_id, run_id, ts, demand_mw
    FROM canonical.demand;

COMMENT ON VIEW canonical.v_demand_values IS
  'Every row of canonical.demand, columns node_id, run_id, ts, demand_mw: no valid_tier and no confidence. What dbt_runner reads for the dbt tests of the decision layer, in place of the table, which it cannot reach. Pinned by migrate_065 and tests/unit/test_migrate_065.py.';

CREATE VIEW canonical.v_estimation_run_published WITH (security_barrier = true) AS
  SELECT run_id, is_published
    FROM lab_data.estimation_run;

COMMENT ON VIEW canonical.v_estimation_run_published IS
  'Every row of lab_data.estimation_run, columns run_id, is_published. What dbt_runner reads for the dbt test of the published flag, in place of the table, which it cannot reach. Pinned by migrate_065 and tests/unit/test_migrate_065.py.';

GRANT SELECT ON canonical.hosting_capacity,
       canonical.v_demand_values,
       canonical.v_estimation_run_published
  TO dbt_runner;

-- 3. the assertions
DO $$
DECLARE
  bad text;
  rel text;
  def text;
  owner_seen boolean;
  seen boolean;
BEGIN
  SELECT string_agg(r, ', ') INTO bad FROM unnest(ARRAY['canonical.hosting_capacity', 'canonical.v_demand_values', 'canonical.v_estimation_run_published']) r
   WHERE NOT has_table_privilege('dbt_runner', r, 'SELECT');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_065: dbt_runner cannot read: %', bad;
  END IF;

  -- canonical.v_demand_values: its columns, its text, its barrier, its rows, its one grant
  SELECT string_agg(a.attname, ',' ORDER BY a.attnum) INTO bad
    FROM pg_attribute a WHERE a.attrelid = 'canonical.v_demand_values'::regclass AND a.attnum > 0 AND NOT a.attisdropped;
  IF bad IS DISTINCT FROM 'node_id,run_id,ts,demand_mw' THEN
    RAISE EXCEPTION 'migrate_065: canonical.v_demand_values has the columns %, not node_id,run_id,ts,demand_mw', bad;
  END IF;
  def := btrim(regexp_replace(pg_get_viewdef('canonical.v_demand_values'::regclass), '[[:space:]]+', ' ', 'g'));
  IF def !~ $re$^SELECT (demand\.)?"?node_id"?, (demand\.)?"?run_id"?, (demand\.)?"?ts"?, (demand\.)?"?demand_mw"? FROM canonical\.demand;\Z$re$ THEN
    RAISE EXCEPTION 'migrate_065: canonical.v_demand_values is not "SELECT node_id, run_id, ts, demand_mw FROM canonical.demand": %', def;
  END IF;
  IF NOT coalesce((SELECT 'security_barrier=true' = ANY (c.reloptions) FROM pg_class c WHERE c.oid = 'canonical.v_demand_values'::regclass), false) THEN
    RAISE EXCEPTION 'migrate_065: canonical.v_demand_values is not a security_barrier view';
  END IF;
  IF (SELECT count(*) FROM canonical.v_demand_values) <> (SELECT count(*) FROM canonical.demand) THEN
    RAISE EXCEPTION 'migrate_065: canonical.v_demand_values does not hold every row of canonical.demand';
  END IF;
  SELECT string_agg(a.privilege_type, ',' ORDER BY a.privilege_type) INTO bad
    FROM pg_class c, aclexplode(c.relacl) a WHERE c.oid = 'canonical.v_demand_values'::regclass AND a.grantee = 'dbt_runner'::regrole;
  IF bad IS DISTINCT FROM 'SELECT' THEN
    RAISE EXCEPTION 'migrate_065: dbt_runner holds % on canonical.v_demand_values, not SELECT alone', bad;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_class c, aclexplode(c.relacl) a WHERE c.oid = 'canonical.v_demand_values'::regclass AND a.grantee = 0) THEN
    RAISE EXCEPTION 'migrate_065: canonical.v_demand_values is granted to PUBLIC';
  END IF;

  -- canonical.v_estimation_run_published: its columns, its text, its barrier, its rows, its one grant
  SELECT string_agg(a.attname, ',' ORDER BY a.attnum) INTO bad
    FROM pg_attribute a WHERE a.attrelid = 'canonical.v_estimation_run_published'::regclass AND a.attnum > 0 AND NOT a.attisdropped;
  IF bad IS DISTINCT FROM 'run_id,is_published' THEN
    RAISE EXCEPTION 'migrate_065: canonical.v_estimation_run_published has the columns %, not run_id,is_published', bad;
  END IF;
  def := btrim(regexp_replace(pg_get_viewdef('canonical.v_estimation_run_published'::regclass), '[[:space:]]+', ' ', 'g'));
  IF def !~ $re$^SELECT (estimation_run\.)?"?run_id"?, (estimation_run\.)?"?is_published"? FROM lab_data\.estimation_run;\Z$re$ THEN
    RAISE EXCEPTION 'migrate_065: canonical.v_estimation_run_published is not "SELECT run_id, is_published FROM lab_data.estimation_run": %', def;
  END IF;
  IF NOT coalesce((SELECT 'security_barrier=true' = ANY (c.reloptions) FROM pg_class c WHERE c.oid = 'canonical.v_estimation_run_published'::regclass), false) THEN
    RAISE EXCEPTION 'migrate_065: canonical.v_estimation_run_published is not a security_barrier view';
  END IF;
  IF (SELECT count(*) FROM canonical.v_estimation_run_published) <> (SELECT count(*) FROM lab_data.estimation_run) THEN
    RAISE EXCEPTION 'migrate_065: canonical.v_estimation_run_published does not hold every row of lab_data.estimation_run';
  END IF;
  SELECT string_agg(a.privilege_type, ',' ORDER BY a.privilege_type) INTO bad
    FROM pg_class c, aclexplode(c.relacl) a WHERE c.oid = 'canonical.v_estimation_run_published'::regclass AND a.grantee = 'dbt_runner'::regrole;
  IF bad IS DISTINCT FROM 'SELECT' THEN
    RAISE EXCEPTION 'migrate_065: dbt_runner holds % on canonical.v_estimation_run_published, not SELECT alone', bad;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_class c, aclexplode(c.relacl) a WHERE c.oid = 'canonical.v_estimation_run_published'::regclass AND a.grantee = 0) THEN
    RAISE EXCEPTION 'migrate_065: canonical.v_estimation_run_published is granted to PUBLIC';
  END IF;

  -- the two tables behind the views stay closed: the views are the only way in
  SELECT string_agg(r, ', ') INTO bad FROM unnest(ARRAY['canonical.demand', 'lab_data.estimation_run']) r
   WHERE has_table_privilege('dbt_runner', r, 'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER')
      OR has_any_column_privilege('dbt_runner', r, 'SELECT');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_065: dbt_runner holds a privilege on a table behind a view of this migration: %', bad;
  END IF;

  SELECT string_agg(n.nspname || '.' || c.relname, ', ') INTO bad
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname = 'canonical' AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
     AND has_table_privilege('dbt_runner', c.oid, 'SELECT')
     AND (n.nspname, c.relname) NOT IN (VALUES
    ('canonical', 'hosting_capacity'),
    ('canonical', 'japan_land'),
    ('canonical', 'mesh_city_map'),
    ('canonical', 'mesh_grid'),
    ('canonical', 'mesh_substation_allocation'),
    ('canonical', 'station_features'),
    ('canonical', 'substation_mesh'),
    ('canonical', 'substation_pv'),
    ('canonical', 'v_demand_values'),
    ('canonical', 'v_estimation_run_published'),
    ('canonical', 'v_fit_city_xwalk'),
    ('canonical', 'v_fit_pv_city_solar'),
    ('canonical', 'v_station_key_master'));
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_065: dbt_runner can read canonical relations that grants.yml does not declare: %', bad;
  END IF;

  SELECT string_agg(n.nspname || '.' || c.relname, ', ') INTO bad
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname = 'canonical' AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
     AND has_table_privilege('dbt_runner', c.oid, 'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_065: dbt_runner can write in canonical: %', bad;
  END IF;
  IF has_schema_privilege('dbt_runner', 'canonical', 'CREATE') THEN
    RAISE EXCEPTION 'migrate_065: dbt_runner can create objects in canonical';
  END IF;

  -- readable, not only granted: as the role each relation shows a row wherever the owner sees one
  FOREACH rel IN ARRAY ARRAY['canonical.hosting_capacity', 'canonical.v_demand_values', 'canonical.v_estimation_run_published'] LOOP
    EXECUTE format('SELECT EXISTS (SELECT 1 FROM %s)', rel) INTO owner_seen;
    SET LOCAL ROLE dbt_runner;
    EXECUTE format('SELECT EXISTS (SELECT 1 FROM %s)', rel) INTO seen;
    RESET ROLE;
    IF owner_seen AND NOT seen THEN
      RAISE EXCEPTION 'migrate_065: dbt_runner is granted % but reads no row of it', rel;
    END IF;
  END LOOP;

  -- the firewall's grid and lab_data tables that exist are unreadable to it
  SELECT string_agg(f.t, ', ') INTO bad FROM (VALUES ('grid.pv_station_weight'), ('grid.pv_weight_report'), ('grid.v_pv_generation_station'), ('lab_data.pv1_accuracy'), ('lab_data.pv1_haihen_capacity'), ('lab_data.pv1_k_monthly'), ('lab_data.pv1_totalgen_regional'), ('lab_data.pv_estimation_run')) f(t)
   WHERE to_regclass(f.t) IS NOT NULL AND has_table_privilege('dbt_runner', to_regclass(f.t), 'SELECT');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_065: dbt_runner can read tables on the validation firewall: %', bad;
  END IF;

  -- and still no USAGE on the schemas it must not touch (a schema a migration opened by name is left out: lab_data since 047, by SELECT on three relations)
  SELECT string_agg(s, ', ') INTO bad FROM (VALUES ('validation'), ('proprietary'), ('raw_data'), ('lab_data')) v(s)
   WHERE s NOT IN ('lab_data') AND (has_schema_privilege('dbt_runner', s, 'USAGE') OR has_schema_privilege('dbt_runner', s, 'CREATE'));
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_065: dbt_runner has a privilege on a schema it must not touch: %', bad;
  END IF;
END $$;
