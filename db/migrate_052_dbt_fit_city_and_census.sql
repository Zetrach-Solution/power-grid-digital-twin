-- migrate_052: what dbt_runner may read to rebuild the feed-in-tariff city totals and the residential PV allocation (public_data.fit_b_city, public_data.census_mesh_1km, public_data.census_dwelling_mesh_1km and two views over staging)
--
-- GENERATED from dbt/grants.yml (the keys select_by_migration and views_by_migration, "052") by db/generate_migrate_052.py.
-- Do not edit it by hand: edit grants.yml and run the generator (a unit test fails if the two disagree).
--
-- Why. The next dbt models rebuild the rest of dt/foundation/build_pv_mesh_dasymetric.py: the feed-in-tariff totals by city (staging.fit_pv_city_solar), then the allocation of
-- residential PV to 1 km cells (public_data.pv_mesh_1km). The role could read none of their inputs. This migration gives it exactly these, and nothing else:
--   * SELECT on three plain tables of public_data: fit_b_city, census_mesh_1km and census_dwelling_mesh_1km (public statistics: the feed-in-tariff certifications by municipality and
--     the e-Stat census counts on the 1 km mesh). None has row-level security (checked on the development database), and the closing assertion reads each as the role.
--   * canonical.v_fit_city_xwalk and canonical.v_fit_pv_city_solar: views over staging.fit_city_xwalk (the crosswalk from the feed-in-tariff name to the municipality, which has no
--     generator anywhere, IWA-94) and staging.fit_pv_city_solar (the comparison target of the strangler proof for the model of the same name). Each carries every row and every
--     column of its table, with no filter and no join. They are owned by the superuser and are security_barrier views. The role gets SELECT on each view and never any privilege
--     on the schema staging or on a table of it, so no schema is opened: the views are the only way in (the pattern of 047's canonical.v_station_key_master).
-- Nothing on the validation firewall's list is granted: the closing assertions check that none of it is readable. public_data.pv_mesh_1km, which the role already reads, is not
-- touched, and nothing here writes any table.
--
-- Needs 030 (the role and USAGE on both schemas) and the five source relations. It stops at its first statements if the role, a USAGE, a table or a staging column list is
-- missing, or if either view already exists (it never replaces a view). It refuses to run on any server but pgdt-db (the same pin as migrate_030).
-- Ends with assertions: each view's column list, text, barrier, row count and one grant; SELECT on exactly the relations of public_data and canonical that grants.yml declares;
-- no write and no CREATE there; every declared relation shows a row as the role wherever the owner sees one; no privilege on staging or on any table of it; no privilege on any
-- FORBIDDEN grid or lab_data table; and still no USAGE on the no_access schemas.
--
-- No transaction control in this file, so governance/migration_engine_reads.py can rehearse it inside a rolled-back transaction.
-- Reversal: REVOKE SELECT ON public_data.fit_b_city, public_data.census_mesh_1km, public_data.census_dwelling_mesh_1km, canonical.v_fit_city_xwalk, canonical.v_fit_pv_city_solar FROM dbt_runner;
--           DROP VIEW canonical.v_fit_city_xwalk, canonical.v_fit_pv_city_solar;
--           DELETE FROM metadata.schema_migrations WHERE version = '052';

-- 0. the refusal: only the development server
DO $$
DECLARE
  got text;
BEGIN
  SELECT system_identifier::text INTO got FROM pg_control_system();
  IF got IS DISTINCT FROM '7652183840304943142' THEN
    RAISE EXCEPTION 'migrate_052 refuses to run: this server''s system_identifier is % and pgdt-db''s is 7652183840304943142.', got;
  END IF;
END $$;

-- 1. the preconditions: the role, its USAGE on both schemas, the tables and the staging sources with their columns; and neither view exists yet
DO $$
DECLARE
  missing text;
  cols text;
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dbt_runner') THEN
    RAISE EXCEPTION 'migrate_052: the role dbt_runner does not exist (migrate_030 has not been applied)';
  END IF;
  IF NOT has_schema_privilege('dbt_runner', 'public_data', 'USAGE') OR NOT has_schema_privilege('dbt_runner', 'canonical', 'USAGE') THEN
    RAISE EXCEPTION 'migrate_052: dbt_runner lacks USAGE on public_data or canonical (migrate_030 has not been applied)';
  END IF;
  SELECT string_agg(d.s || '.' || d.t, ', ') INTO missing FROM (VALUES
    ('public_data', 'fit_b_city'),
    ('public_data', 'census_mesh_1km'),
    ('public_data', 'census_dwelling_mesh_1km'),
    ('staging', 'fit_city_xwalk'),
    ('staging', 'fit_pv_city_solar')) d(s, t)
   WHERE to_regclass(d.s || '.' || d.t) IS NULL;
  IF missing IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_052: these relations do not exist yet: %', missing;
  END IF;
  SELECT string_agg(a.attname, ',' ORDER BY a.attnum) INTO cols
    FROM pg_attribute a WHERE a.attrelid = to_regclass('staging.fit_city_xwalk') AND a.attnum > 0 AND NOT a.attisdropped;
  IF cols IS DISTINCT FROM 'fit_name,pref_name,city_name,rule' THEN
    RAISE EXCEPTION 'migrate_052: staging.fit_city_xwalk does not have the columns the view canonical.v_fit_city_xwalk is written for (fit_name, pref_name, city_name, rule): %', cols;
  END IF;
  SELECT string_agg(a.attname, ',' ORDER BY a.attnum) INTO cols
    FROM pg_attribute a WHERE a.attrelid = to_regclass('staging.fit_pv_city_solar') AND a.attnum > 0 AND NOT a.attisdropped;
  IF cols IS DISTINCT FROM 'city_key,res_kw,com_kw,res_cnt,com_cnt' THEN
    RAISE EXCEPTION 'migrate_052: staging.fit_pv_city_solar does not have the columns the view canonical.v_fit_pv_city_solar is written for (city_key, res_kw, com_kw, res_cnt, com_cnt): %', cols;
  END IF;
  IF to_regclass('canonical.v_fit_city_xwalk') IS NOT NULL OR to_regclass('canonical.v_fit_pv_city_solar') IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_052: a view of this migration already exists; this migration never replaces a view';
  END IF;
END $$;

-- 2. the views, and what the role may read
CREATE VIEW canonical.v_fit_city_xwalk WITH (security_barrier = true) AS
  SELECT fit_name, pref_name, city_name, rule
    FROM staging.fit_city_xwalk;

COMMENT ON VIEW canonical.v_fit_city_xwalk IS
  'Every row of staging.fit_city_xwalk, columns fit_name, pref_name, city_name, rule. What dbt_runner reads in place of the staging table, which it cannot reach. Pinned by migrate_052 and tests/unit/test_migrate_052.py.';

CREATE VIEW canonical.v_fit_pv_city_solar WITH (security_barrier = true) AS
  SELECT city_key, res_kw, com_kw, res_cnt, com_cnt
    FROM staging.fit_pv_city_solar;

COMMENT ON VIEW canonical.v_fit_pv_city_solar IS
  'Every row of staging.fit_pv_city_solar, columns city_key, res_kw, com_kw, res_cnt, com_cnt. What dbt_runner reads in place of the staging table, which it cannot reach. Pinned by migrate_052 and tests/unit/test_migrate_052.py.';

GRANT SELECT ON public_data.fit_b_city,
       public_data.census_mesh_1km,
       public_data.census_dwelling_mesh_1km,
       canonical.v_fit_city_xwalk,
       canonical.v_fit_pv_city_solar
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
  SELECT string_agg(r, ', ') INTO bad FROM unnest(ARRAY['public_data.fit_b_city', 'public_data.census_mesh_1km', 'public_data.census_dwelling_mesh_1km', 'canonical.v_fit_city_xwalk', 'canonical.v_fit_pv_city_solar']) r
   WHERE NOT has_table_privilege('dbt_runner', r, 'SELECT');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_052: dbt_runner cannot read: %', bad;
  END IF;

  -- canonical.v_fit_city_xwalk: its columns, its text, its barrier, its rows, its one grant
  SELECT string_agg(a.attname, ',' ORDER BY a.attnum) INTO bad
    FROM pg_attribute a WHERE a.attrelid = 'canonical.v_fit_city_xwalk'::regclass AND a.attnum > 0 AND NOT a.attisdropped;
  IF bad IS DISTINCT FROM 'fit_name,pref_name,city_name,rule' THEN
    RAISE EXCEPTION 'migrate_052: canonical.v_fit_city_xwalk has the columns %, not fit_name,pref_name,city_name,rule', bad;
  END IF;
  def := btrim(regexp_replace(pg_get_viewdef('canonical.v_fit_city_xwalk'::regclass), '[[:space:]]+', ' ', 'g'));
  IF def !~ $re$^SELECT (fit_city_xwalk\.)?"?fit_name"?, (fit_city_xwalk\.)?"?pref_name"?, (fit_city_xwalk\.)?"?city_name"?, (fit_city_xwalk\.)?"?rule"? FROM staging\.fit_city_xwalk;\Z$re$ THEN
    RAISE EXCEPTION 'migrate_052: canonical.v_fit_city_xwalk is not "SELECT fit_name, pref_name, city_name, rule FROM staging.fit_city_xwalk": %', def;
  END IF;
  IF NOT coalesce((SELECT 'security_barrier=true' = ANY (c.reloptions) FROM pg_class c WHERE c.oid = 'canonical.v_fit_city_xwalk'::regclass), false) THEN
    RAISE EXCEPTION 'migrate_052: canonical.v_fit_city_xwalk is not a security_barrier view';
  END IF;
  IF (SELECT count(*) FROM canonical.v_fit_city_xwalk) <> (SELECT count(*) FROM staging.fit_city_xwalk) THEN
    RAISE EXCEPTION 'migrate_052: canonical.v_fit_city_xwalk does not hold every row of staging.fit_city_xwalk';
  END IF;
  SELECT string_agg(a.privilege_type, ',' ORDER BY a.privilege_type) INTO bad
    FROM pg_class c, aclexplode(c.relacl) a WHERE c.oid = 'canonical.v_fit_city_xwalk'::regclass AND a.grantee = 'dbt_runner'::regrole;
  IF bad IS DISTINCT FROM 'SELECT' THEN
    RAISE EXCEPTION 'migrate_052: dbt_runner holds % on canonical.v_fit_city_xwalk, not SELECT alone', bad;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_class c, aclexplode(c.relacl) a WHERE c.oid = 'canonical.v_fit_city_xwalk'::regclass AND a.grantee = 0) THEN
    RAISE EXCEPTION 'migrate_052: canonical.v_fit_city_xwalk is granted to PUBLIC';
  END IF;

  -- canonical.v_fit_pv_city_solar: its columns, its text, its barrier, its rows, its one grant
  SELECT string_agg(a.attname, ',' ORDER BY a.attnum) INTO bad
    FROM pg_attribute a WHERE a.attrelid = 'canonical.v_fit_pv_city_solar'::regclass AND a.attnum > 0 AND NOT a.attisdropped;
  IF bad IS DISTINCT FROM 'city_key,res_kw,com_kw,res_cnt,com_cnt' THEN
    RAISE EXCEPTION 'migrate_052: canonical.v_fit_pv_city_solar has the columns %, not city_key,res_kw,com_kw,res_cnt,com_cnt', bad;
  END IF;
  def := btrim(regexp_replace(pg_get_viewdef('canonical.v_fit_pv_city_solar'::regclass), '[[:space:]]+', ' ', 'g'));
  IF def !~ $re$^SELECT (fit_pv_city_solar\.)?"?city_key"?, (fit_pv_city_solar\.)?"?res_kw"?, (fit_pv_city_solar\.)?"?com_kw"?, (fit_pv_city_solar\.)?"?res_cnt"?, (fit_pv_city_solar\.)?"?com_cnt"? FROM staging\.fit_pv_city_solar;\Z$re$ THEN
    RAISE EXCEPTION 'migrate_052: canonical.v_fit_pv_city_solar is not "SELECT city_key, res_kw, com_kw, res_cnt, com_cnt FROM staging.fit_pv_city_solar": %', def;
  END IF;
  IF NOT coalesce((SELECT 'security_barrier=true' = ANY (c.reloptions) FROM pg_class c WHERE c.oid = 'canonical.v_fit_pv_city_solar'::regclass), false) THEN
    RAISE EXCEPTION 'migrate_052: canonical.v_fit_pv_city_solar is not a security_barrier view';
  END IF;
  IF (SELECT count(*) FROM canonical.v_fit_pv_city_solar) <> (SELECT count(*) FROM staging.fit_pv_city_solar) THEN
    RAISE EXCEPTION 'migrate_052: canonical.v_fit_pv_city_solar does not hold every row of staging.fit_pv_city_solar';
  END IF;
  SELECT string_agg(a.privilege_type, ',' ORDER BY a.privilege_type) INTO bad
    FROM pg_class c, aclexplode(c.relacl) a WHERE c.oid = 'canonical.v_fit_pv_city_solar'::regclass AND a.grantee = 'dbt_runner'::regrole;
  IF bad IS DISTINCT FROM 'SELECT' THEN
    RAISE EXCEPTION 'migrate_052: dbt_runner holds % on canonical.v_fit_pv_city_solar, not SELECT alone', bad;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_class c, aclexplode(c.relacl) a WHERE c.oid = 'canonical.v_fit_pv_city_solar'::regclass AND a.grantee = 0) THEN
    RAISE EXCEPTION 'migrate_052: canonical.v_fit_pv_city_solar is granted to PUBLIC';
  END IF;

  -- the staging schema and its source tables stay closed: the views are the only way in
  IF has_schema_privilege('dbt_runner', 'staging', 'USAGE') OR has_schema_privilege('dbt_runner', 'staging', 'CREATE') THEN
    RAISE EXCEPTION 'migrate_052: dbt_runner has a privilege on the schema staging';
  END IF;
  SELECT string_agg(n.nspname || '.' || c.relname, ', ') INTO bad
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname = 'staging' AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
     AND has_table_privilege('dbt_runner', c.oid, 'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_052: dbt_runner holds a privilege on a relation of staging: %', bad;
  END IF;

  SELECT string_agg(n.nspname || '.' || c.relname, ', ') INTO bad
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname = 'public_data' AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
     AND has_table_privilege('dbt_runner', c.oid, 'SELECT')
     AND (n.nspname, c.relname) NOT IN (VALUES
    ('public_data', 'admin_boundaries'),
    ('public_data', 'census_dwelling_mesh_1km'),
    ('public_data', 'census_mesh_1km'),
    ('public_data', 'fit_b_city'),
    ('public_data', 'flow_estimation_input'),
    ('public_data', 'pv_com_mesh_1km'),
    ('public_data', 'pv_mesh_1km'));
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_052: dbt_runner can read public_data relations that grants.yml does not declare: %', bad;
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
    ('canonical', 'v_fit_city_xwalk'),
    ('canonical', 'v_fit_pv_city_solar'),
    ('canonical', 'v_station_key_master'));
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_052: dbt_runner can read canonical relations that grants.yml does not declare: %', bad;
  END IF;

  SELECT string_agg(n.nspname || '.' || c.relname, ', ') INTO bad
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname IN ('public_data', 'canonical') AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
     AND has_table_privilege('dbt_runner', c.oid, 'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_052: dbt_runner can write in public_data or canonical: %', bad;
  END IF;
  IF has_schema_privilege('dbt_runner', 'public_data', 'CREATE') OR has_schema_privilege('dbt_runner', 'canonical', 'CREATE') THEN
    RAISE EXCEPTION 'migrate_052: dbt_runner can create objects in public_data or canonical';
  END IF;

  -- readable, not only granted: as the role each relation shows a row wherever the owner sees one
  FOREACH rel IN ARRAY ARRAY['public_data.fit_b_city', 'public_data.census_mesh_1km', 'public_data.census_dwelling_mesh_1km', 'canonical.v_fit_city_xwalk', 'canonical.v_fit_pv_city_solar'] LOOP
    EXECUTE format('SELECT EXISTS (SELECT 1 FROM %s)', rel) INTO owner_seen;
    SET LOCAL ROLE dbt_runner;
    EXECUTE format('SELECT EXISTS (SELECT 1 FROM %s)', rel) INTO seen;
    RESET ROLE;
    IF owner_seen AND NOT seen THEN
      RAISE EXCEPTION 'migrate_052: dbt_runner is granted % but reads no row of it', rel;
    END IF;
  END LOOP;

  -- the firewall's grid and lab_data tables that exist are unreadable to it
  SELECT string_agg(f.t, ', ') INTO bad FROM (VALUES ('grid.pv_station_weight'), ('grid.pv_weight_report'), ('grid.v_pv_generation_station'), ('lab_data.pv1_accuracy'), ('lab_data.pv1_haihen_capacity'), ('lab_data.pv1_k_monthly'), ('lab_data.pv1_totalgen_regional'), ('lab_data.pv_estimation_run')) f(t)
   WHERE to_regclass(f.t) IS NOT NULL AND has_table_privilege('dbt_runner', to_regclass(f.t), 'SELECT');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_052: dbt_runner can read tables on the validation firewall: %', bad;
  END IF;

  -- and still no USAGE on the schemas it must not touch (a schema a migration opened by name is left out: lab_data since 047, by SELECT on three relations)
  SELECT string_agg(s, ', ') INTO bad FROM (VALUES ('validation'), ('proprietary'), ('raw_data'), ('lab_data')) v(s)
   WHERE s NOT IN ('lab_data') AND (has_schema_privilege('dbt_runner', s, 'USAGE') OR has_schema_privilege('dbt_runner', s, 'CREATE'));
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_052: dbt_runner has a privilege on a schema it must not touch: %', bad;
  END IF;
END $$;
