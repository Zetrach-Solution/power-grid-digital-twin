-- migrate_057: what dbt_runner may read of public_data for the input coverage model (public_data.input_coverage, the comparison target of the strangler proof)
--
-- GENERATED from dbt/grants.yml (the key select_by_migration, "057") by db/generate_migrate_057.py.
-- Do not edit it by hand: edit grants.yml and run the generator (a unit test fails if the two disagree).
--
-- Why. The next dbt model, input_coverage, gives per utility and fiscal year what the estimation input (public_data.flow_estimation_input, readable since 040) holds, and is
-- checked against the stored relation of the same name, which the role cannot read: migrate_035 and 054 granted it to no dbt role, and 040 and 052 assert that the role reads
-- nothing of public_data that grants.yml does not declare. This migration grants SELECT on exactly that relation and nothing else. It is counts and times over the estimating
-- side's own input (no answer key, no held device, migrate_035), not the answer key: nothing on the validation firewall's list is granted, and the closing assertions check that
-- none of it is readable. USAGE on public_data already exists from 030, so no schema privilege is granted.
-- SELECT only. The relation is a materialized view (migrate_054) that only its owner can refresh, through public_data.refresh_input_coverage(), whose EXECUTE is pgdt_platform's alone
-- (migrate_055 asserts the ACL): the role gets neither the function nor the ownership, and the closing assertions say so. A materialized view has no row-level security;
-- the closing assertion still reads it as the role, so the grant cannot read as empty without failing a run (the lesson of 048).
--
-- Lock. The precondition reads the relation first, so this transaction holds ACCESS SHARE on it to the end and a refresh cannot start in between; lock_timeout makes the
-- migration fail, not queue, if a refresh (ACCESS EXCLUSIVE, about 110 s, migrate_054) is running. Apply it when no flow load is in progress.
--
-- Needs 030 (the role and USAGE on public_data) and 054 (the materialized view and its refresh function). It stops at its first statements if the role, the USAGE, the
-- materialized view or the function is missing. It refuses to run on any server but pgdt-db (the same pin as migrate_030).
-- Ends with assertions: SELECT on exactly the relations of public_data that grants.yml declares, no write and no CREATE there, as the role, public_data.input_coverage shows a row wherever the owner
-- sees one, the role cannot execute the refresh function and is not the view's owner or a member of it, no privilege on any FORBIDDEN grid or lab_data table, and still no
-- USAGE on the no_access schemas.
--
-- No transaction control in this file, so governance/migration_engine_reads.py can rehearse it inside a rolled-back transaction, and db/apply_migrations.py runs it in one
-- transaction with its ledger row (db/migration_txn.py).
-- Reversal: REVOKE SELECT ON public_data.input_coverage FROM dbt_runner;
--           DELETE FROM metadata.schema_migrations WHERE version = '057';

-- 0. the refusal: only the development server
DO $$
DECLARE
  got text;
BEGIN
  SELECT system_identifier::text INTO got FROM pg_control_system();
  IF got IS DISTINCT FROM '7652183840304943142' THEN
    RAISE EXCEPTION 'migrate_057 refuses to run: this server''s system_identifier is % and pgdt-db''s is 7652183840304943142.', got;
  END IF;
END $$;

SET LOCAL lock_timeout = '10s';

-- 1. the preconditions: the role, its USAGE on public_data, the materialized view and its refresh function exist; then one read, which holds the view against a refresh
DO $$
DECLARE
  kind "char";
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dbt_runner') THEN
    RAISE EXCEPTION 'migrate_057: the role dbt_runner does not exist (migrate_030 has not been applied)';
  END IF;
  IF NOT has_schema_privilege('dbt_runner', 'public_data', 'USAGE') THEN
    RAISE EXCEPTION 'migrate_057: dbt_runner has no USAGE on public_data (migrate_030 has not been applied)';
  END IF;
  IF to_regclass('public_data.input_coverage') IS NULL THEN
    RAISE EXCEPTION 'migrate_057: public_data.input_coverage does not exist yet';
  END IF;
  SELECT c.relkind INTO kind FROM pg_class c WHERE c.oid = 'public_data.input_coverage'::regclass;
  IF kind <> 'm' THEN
    RAISE EXCEPTION 'migrate_057: public_data.input_coverage is not the materialized view of migrate_054 (relkind %)', kind;
  END IF;
  IF to_regprocedure('public_data.refresh_input_coverage()') IS NULL THEN
    RAISE EXCEPTION 'migrate_057: public_data.refresh_input_coverage() does not exist (migrate_054 has not been applied)';
  END IF;
  PERFORM 1 FROM public_data.input_coverage LIMIT 1;
END $$;

-- 2. what it may read
GRANT SELECT ON public_data.input_coverage
  TO dbt_runner;

-- 3. the assertions
DO $$
DECLARE
  bad text;
  owner_seen boolean;
  seen boolean;
BEGIN
  IF NOT has_table_privilege('dbt_runner', 'public_data.input_coverage', 'SELECT') THEN
    RAISE EXCEPTION 'migrate_057: dbt_runner cannot read public_data.input_coverage';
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
    ('public_data', 'input_coverage'),
    ('public_data', 'pv_com_mesh_1km'),
    ('public_data', 'pv_mesh_1km'));
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_057: dbt_runner can read public_data relations that grants.yml does not declare: %', bad;
  END IF;

  SELECT string_agg(n.nspname || '.' || c.relname, ', ') INTO bad
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname = 'public_data' AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
     AND has_table_privilege('dbt_runner', c.oid, 'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_057: dbt_runner can write in public_data: %', bad;
  END IF;
  IF has_schema_privilege('dbt_runner', 'public_data', 'CREATE') THEN
    RAISE EXCEPTION 'migrate_057: dbt_runner can create objects in public_data';
  END IF;

  -- read, never refreshed: the role cannot execute the refresh function and does not hold the view's owner role (REFRESH needs the owner)
  IF has_function_privilege('dbt_runner', 'public_data.refresh_input_coverage()', 'EXECUTE') THEN
    RAISE EXCEPTION 'migrate_057: dbt_runner can execute public_data.refresh_input_coverage()';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_class c WHERE c.oid = 'public_data.input_coverage'::regclass AND pg_has_role('dbt_runner', c.relowner, 'USAGE')) THEN
    RAISE EXCEPTION 'migrate_057: dbt_runner owns public_data.input_coverage or is a member of its owner, so it could refresh it';
  END IF;

  -- readable, not only granted: as the role the view shows a row wherever the owner sees one
  EXECUTE 'SELECT EXISTS (SELECT 1 FROM public_data.input_coverage)' INTO owner_seen;
  SET LOCAL ROLE dbt_runner;
  EXECUTE 'SELECT EXISTS (SELECT 1 FROM public_data.input_coverage)' INTO seen;
  RESET ROLE;
  IF owner_seen AND NOT seen THEN
    RAISE EXCEPTION 'migrate_057: dbt_runner is granted public_data.input_coverage but reads no row of it';
  END IF;

  -- the firewall's grid and lab_data tables that exist are unreadable to it
  SELECT string_agg(f.t, ', ') INTO bad FROM (VALUES ('grid.pv_station_weight'), ('grid.pv_weight_report'), ('grid.v_pv_generation_station'), ('lab_data.pv1_accuracy'), ('lab_data.pv1_haihen_capacity'), ('lab_data.pv1_k_monthly'), ('lab_data.pv1_totalgen_regional'), ('lab_data.pv_estimation_run')) f(t)
   WHERE to_regclass(f.t) IS NOT NULL AND has_table_privilege('dbt_runner', to_regclass(f.t), 'SELECT');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_057: dbt_runner can read tables on the validation firewall: %', bad;
  END IF;

  -- and still no USAGE on the schemas it must not touch (a schema a migration opened by name is left out: lab_data since 047, by SELECT on three relations)
  SELECT string_agg(s, ', ') INTO bad FROM (VALUES ('validation'), ('proprietary'), ('raw_data'), ('lab_data')) v(s)
   WHERE s NOT IN ('lab_data') AND (has_schema_privilege('dbt_runner', s, 'USAGE') OR has_schema_privilege('dbt_runner', s, 'CREATE'));
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_057: dbt_runner has a privilege on a schema it must not touch: %', bad;
  END IF;
END $$;
