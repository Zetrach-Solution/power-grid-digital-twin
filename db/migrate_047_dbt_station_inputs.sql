-- migrate_047: what dbt_runner may read to build the station features (the estimate, the register and the register-key bridge, master rows only)
--
-- GENERATED from dbt/grants.yml (the keys usage_by_migration, select_by_migration, views_by_migration and no_access_opened_by_migration, "047") by
-- db/generate_migrate_047.py. Do not edit it by hand: edit grants.yml and run the generator (a unit test fails if the two disagree).
--
-- Why. The station features are built from the estimate (lab_data.estimated_demand_fy2024 and its _v5r version), the register (lab_data.substation_master) and the
-- bridge between the engine's station ids and the register's keys (validation.station_key_map). The role could read none of them. This migration gives it
-- exactly those, and the bridge only through a view:
--   * USAGE on lab_data, and SELECT on 3 relations of it: estimated_demand_fy2024, estimated_demand_fy2024_v5r, substation_master. Nothing else in lab_data.
--   * canonical.v_station_key_master: the bridge's rows of kind = 'master', and only the columns utility, src_name, key (the engine station id, the register key and the utility). The bridge also holds the
--     answer key's own keys (kind = 'truth'); the role never sees such a row, and has no privilege on validation.station_key_map itself or on the schema validation.
--     The view is owned by the superuser and is a security_barrier view, so a function in a query on it cannot be evaluated on a row the filter removed.
--     It lives in canonical, where the role already has USAGE; nothing in this repository writes it (the views are made by migrations, which C23 does not read),
--     and a path that reads validation from canonical is the one dt/foundation already has (build_station_features.py reads the bridge into canonical).
-- Cleared by the Validator on issue 1585: kind = 'master' rows, key columns only, no column derived from a truth row, SELECT on the view and never on the table,
-- and the view pinned so a later edit cannot widen it (the assertions below, and tests/unit/test_migrate_047.py).
--
-- canonical.station_features is the hand-built table the strangler proof compares dbt_dev.station_features with: a read-only comparison target, as canonical.substation_pv is.
--
-- Needs 030 (the role and USAGE on canonical), the bridge, the three lab_data relations and canonical.station_features. It stops at its first statements if one is missing or if the view
-- already exists (it never replaces a view). It refuses to run on any server but pgdt-db (the same pin as migrate_030).
-- Ends with assertions: the view's column list, its filter, its security barrier and its one grant; the role reads exactly the declared relations of lab_data and
-- canonical; no write and no CREATE; nothing on validation.station_key_map; none of the FORBIDDEN grid or lab_data tables; and still no USAGE on validation, proprietary, raw_data.
--
-- No transaction control in this file, so governance/migration_engine_reads.py can rehearse it inside a rolled-back
-- transaction: the engine reads nothing it creates.
-- Reversal: REVOKE SELECT ON lab_data.estimated_demand_fy2024, lab_data.estimated_demand_fy2024_v5r, lab_data.substation_master, canonical.station_features, canonical.v_station_key_master FROM dbt_runner;
--           REVOKE USAGE ON SCHEMA lab_data FROM dbt_runner;
--           DROP VIEW canonical.v_station_key_master;
--           DELETE FROM metadata.schema_migrations WHERE version = '047';

-- 0. the refusal: only the development server
DO $$
DECLARE
  got text;
BEGIN
  SELECT system_identifier::text INTO got FROM pg_control_system();
  IF got IS DISTINCT FROM '7652183840304943142' THEN
    RAISE EXCEPTION 'migrate_047 refuses to run: this server''s system_identifier is % and pgdt-db''s is 7652183840304943142.', got;
  END IF;
END $$;

-- 1. the preconditions: the role, its USAGE on canonical, the bridge with its four columns, the relations of lab_data; and the view does not exist yet
DO $$
DECLARE
  missing text;
  cols text;
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dbt_runner') THEN
    RAISE EXCEPTION 'migrate_047: the role dbt_runner does not exist (migrate_030 has not been applied)';
  END IF;
  IF NOT has_schema_privilege('dbt_runner', 'canonical', 'USAGE') THEN
    RAISE EXCEPTION 'migrate_047: dbt_runner has no USAGE on canonical (migrate_030 has not been applied)';
  END IF;
  SELECT string_agg(a.attname, ',' ORDER BY a.attnum) INTO cols
    FROM pg_attribute a WHERE a.attrelid = to_regclass('validation.station_key_map') AND a.attnum > 0 AND NOT a.attisdropped;
  IF cols IS DISTINCT FROM 'utility,kind,src_name,key' THEN
    RAISE EXCEPTION 'migrate_047: validation.station_key_map does not have the columns this view is written for (utility, kind, src_name, key): %', cols;
  END IF;
  SELECT string_agg(d.t, ', ') INTO missing FROM (VALUES
    ('estimated_demand_fy2024'),
    ('estimated_demand_fy2024_v5r'),
    ('substation_master')) d(t)
   WHERE to_regclass('lab_data.' || d.t) IS NULL;
  IF missing IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_047: these relations of lab_data do not exist: %', missing;
  END IF;
  SELECT string_agg(t, ', ') INTO missing FROM (VALUES ('canonical.station_features')) d(t) WHERE to_regclass(d.t) IS NULL;
  IF missing IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_047: these comparison targets do not exist: %', missing;
  END IF;
  IF to_regclass('canonical.v_station_key_master') IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_047: canonical.v_station_key_master already exists; this migration never replaces it';
  END IF;
END $$;

-- 2. the view, and what the role may read
CREATE VIEW canonical.v_station_key_master WITH (security_barrier = true) AS
  SELECT utility, src_name, key
    FROM validation.station_key_map
   WHERE kind = 'master';

COMMENT ON VIEW canonical.v_station_key_master IS
  'The register''s master station keys (utility, engine station id src_name, register key), from validation.station_key_map with every row of any other kind left out. What dbt_runner reads in place of the bridge. Pinned by migrate_047 and tests/unit/test_migrate_047.py.';

GRANT USAGE ON SCHEMA lab_data TO dbt_runner;

GRANT SELECT ON lab_data.estimated_demand_fy2024,
       lab_data.estimated_demand_fy2024_v5r,
       lab_data.substation_master,
       canonical.station_features,
       canonical.v_station_key_master
  TO dbt_runner;

-- 3. the assertions
DO $$
DECLARE
  declared int := 5;
  bad text;
  k int;
  def text;
BEGIN
  -- the view: its columns, its filter, its barrier
  SELECT string_agg(a.attname, ',' ORDER BY a.attnum) INTO bad
    FROM pg_attribute a WHERE a.attrelid = 'canonical.v_station_key_master'::regclass AND a.attnum > 0 AND NOT a.attisdropped;
  IF bad IS DISTINCT FROM 'utility,src_name,key' THEN
    RAISE EXCEPTION 'migrate_047: canonical.v_station_key_master has the columns %, not utility,src_name,key', bad;
  END IF;
  def := btrim(regexp_replace(pg_get_viewdef('canonical.v_station_key_master'::regclass), '[[:space:]]+', ' ', 'g'));
  IF def !~ $re$^SELECT (station_key_map\.)?utility, (station_key_map\.)?src_name, (station_key_map\.)?"?key"? FROM validation\.station_key_map WHERE \(?(station_key_map\.)?kind = 'master'(::[a-z ]+)?\)?;\Z$re$ THEN
    RAISE EXCEPTION 'migrate_047: canonical.v_station_key_master is not "SELECT utility, src_name, key FROM validation.station_key_map WHERE kind = ''master''": %', def;
  END IF;
  IF NOT coalesce((SELECT 'security_barrier=true' = ANY (c.reloptions) FROM pg_class c WHERE c.oid = 'canonical.v_station_key_master'::regclass), false) THEN
    RAISE EXCEPTION 'migrate_047: canonical.v_station_key_master is not a security_barrier view';
  END IF;
  IF (SELECT count(*) FROM canonical.v_station_key_master) <> (SELECT count(*) FROM validation.station_key_map WHERE kind = 'master') THEN
    RAISE EXCEPTION 'migrate_047: canonical.v_station_key_master does not hold exactly the master rows of validation.station_key_map';
  END IF;

  -- its one grant: dbt_runner has SELECT and nothing else on it, and no one has it through PUBLIC
  SELECT string_agg(a.privilege_type, ',' ORDER BY a.privilege_type) INTO bad
    FROM pg_class c, aclexplode(c.relacl) a WHERE c.oid = 'canonical.v_station_key_master'::regclass AND a.grantee = 'dbt_runner'::regrole;
  IF bad IS DISTINCT FROM 'SELECT' THEN
    RAISE EXCEPTION 'migrate_047: dbt_runner holds % on canonical.v_station_key_master, not SELECT alone', bad;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_class c, aclexplode(c.relacl) a WHERE c.oid = 'canonical.v_station_key_master'::regclass AND a.grantee = 0) THEN
    RAISE EXCEPTION 'migrate_047: canonical.v_station_key_master is granted to PUBLIC';
  END IF;

  -- the bridge itself and its schema stay closed
  IF has_table_privilege('dbt_runner', 'validation.station_key_map', 'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER') THEN
    RAISE EXCEPTION 'migrate_047: dbt_runner holds a privilege on validation.station_key_map itself';
  END IF;
  SELECT string_agg(n.nspname || '.' || c.relname, ', ') INTO bad
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname = 'validation' AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
     AND has_table_privilege('dbt_runner', c.oid, 'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_047: dbt_runner holds a privilege on a relation of validation: %', bad;
  END IF;

  -- the declared relations are readable, and only they, in lab_data and in canonical
  SELECT count(*) INTO k FROM (VALUES
    ('lab_data', 'estimated_demand_fy2024'),
    ('lab_data', 'estimated_demand_fy2024_v5r'),
    ('lab_data', 'substation_master'),
    ('canonical', 'station_features'),
    ('canonical', 'v_station_key_master')) d(s, t)
   WHERE has_table_privilege('dbt_runner', to_regclass(d.s || '.' || d.t), 'SELECT');
  IF k <> declared THEN
    RAISE EXCEPTION 'migrate_047: dbt_runner can read % of the % relations this migration declares', k, declared;
  END IF;

  SELECT string_agg(n.nspname || '.' || c.relname, ', ') INTO bad
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname = 'lab_data' AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
     AND has_table_privilege('dbt_runner', c.oid, 'SELECT')
     AND c.relname NOT IN (VALUES
    ('estimated_demand_fy2024'),
    ('estimated_demand_fy2024_v5r'),
    ('substation_master'));
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_047: dbt_runner can read lab_data relations that grants.yml does not declare: %', bad;
  END IF;

  SELECT string_agg(n.nspname || '.' || c.relname, ', ') INTO bad
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname = 'canonical' AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
     AND has_table_privilege('dbt_runner', c.oid, 'SELECT')
     AND (n.nspname, c.relname) NOT IN (VALUES
    ('canonical', 'mesh_substation_allocation'),
    ('canonical', 'substation_pv'),
    ('canonical', 'station_features'),
    ('canonical', 'v_station_key_master'));
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_047: dbt_runner can read canonical relations that grants.yml does not declare: %', bad;
  END IF;

  -- no write and no CREATE, anywhere it can now read
  SELECT string_agg(n.nspname || '.' || c.relname, ', ') INTO bad
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname IN ('lab_data', 'canonical') AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
     AND has_table_privilege('dbt_runner', c.oid, 'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_047: dbt_runner can write in lab_data or canonical: %', bad;
  END IF;
  IF has_schema_privilege('dbt_runner', 'lab_data', 'CREATE') OR has_schema_privilege('dbt_runner', 'canonical', 'CREATE') THEN
    RAISE EXCEPTION 'migrate_047: dbt_runner can create objects in lab_data or canonical';
  END IF;

  -- the firewall's grid and lab_data tables that exist are unreadable to it
  SELECT string_agg(f.t, ', ') INTO bad FROM (VALUES ('grid.pv_station_weight'), ('grid.pv_weight_report'), ('grid.v_pv_generation_station'), ('lab_data.pv1_accuracy'), ('lab_data.pv1_haihen_capacity'), ('lab_data.pv1_k_monthly'), ('lab_data.pv1_totalgen_regional'), ('lab_data.pv_estimation_run')) f(t)
   WHERE to_regclass(f.t) IS NOT NULL AND has_table_privilege('dbt_runner', to_regclass(f.t), 'SELECT');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_047: dbt_runner can read tables on the validation firewall: %', bad;
  END IF;

  -- and still no USAGE on the schemas it must not touch
  SELECT string_agg(s, ', ') INTO bad FROM (VALUES ('validation'), ('proprietary'), ('raw_data')) v(s)
   WHERE has_schema_privilege('dbt_runner', s, 'USAGE') OR has_schema_privilege('dbt_runner', s, 'CREATE');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_047: dbt_runner has a privilege on a schema it must not touch: %', bad;
  END IF;
END $$;
