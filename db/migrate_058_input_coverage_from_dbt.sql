-- migrate_058: public_data.input_coverage becomes a view over the dbt model input_coverage, and the stored copy and its refresh function go (2026-11-27)
--
-- Why. Issue #1585, backlog row 11. dbt builds the same rows as migrate_054's materialized view (dbt/models/input_coverage.sql, the defining query of 054 unchanged,
-- proven identical on the seven data columns on 2026-11-27, ten utilities, no difference, the same column types). One definition is enough (decision 0049: dbt defines
-- a dataset). The readers keep their name, their eight columns in the same order and their grants: dt/publish/freshness_rows.py, orchestration/freshness.py,
-- dt/validate/demo2_check.py, and contract C15 through dt/ingest/coverage_refresh.py.
--
-- What it does, in one transaction:
--   * preconditions: public_data.input_coverage is still migrate_054's materialized view, owned by a superuser; dbt_dev.input_coverage exists as dbt builds it now (a
--     materialized view owned by dbt_runner, populated, with the same eight columns and types); the seven data columns of the two are identical in both directions
--     (the strangler proof, run once more inside this transaction, on two stored relations, so it costs no scan of the input); and the dbt rows are fresh (their
--     refreshed_at is at or after the newest successful public_data.flow_measured batch). A failed precondition stops the file and changes nothing.
--   * the swap: DROP FUNCTION public_data.refresh_input_coverage() (054, 055); DROP MATERIALIZED VIEW public_data.input_coverage (RESTRICT: a relation that depends on it
--     stops the file); CREATE VIEW public_data.input_coverage AS the eight columns of dbt_dev.input_coverage; the owner is the matview's owner, a superuser, so the
--     view reads dbt_dev without any grant on dbt_dev and dbt_dev stays closed to every other role (migrate_030); PUBLIC revoked, the default writes of researcher_rw and
--     pi_admin revoked (as 035 and 054), and SELECT granted again to exactly the roles that held it (dbt_runner's SELECT of 057 among them, kept: its source declaration
--     needs it); the catalogue row says so (source migrate_058).
--
-- refreshed_at. It survives with the same meaning: it is now() inside the model's definition, so it is the time of the last dbt build (dbt creates or refreshes the
-- materialized view), as it was the time of the last REFRESH under 054. C15's rule is unchanged: stale when a successful flow_measured batch is newer.
--
-- Who rebuilds. Airflow: the DAG pgdt_dbt (orchestration/dags/pgdt_dbt.py) checks freshness read only every 15 minutes and, when a load is newer and the
-- database lock is free, builds what reads the flow input (`dbt build --select source:public_data.flow_estimation_input+`, today this model) as dbt_runner; a manual
-- run builds the whole project. The flow loaders call nothing. dbt keeps the relation across builds (a refresh, never a replace: materialized_view with full_refresh
-- false), so this view survives every build; a replace would end in DROP ... CASCADE and take the view with it.
--
-- The firewall is unchanged: the model reads public_data.flow_estimation_input and nothing else (no answer key, no held device); counts and times only.
--
-- Lock. The first read of each relation holds ACCESS SHARE to the end, so neither dbt's REFRESH (ACCESS EXCLUSIVE, about 110 s) nor a reader's long statement can
-- interleave; lock_timeout makes the file fail, not queue, if one is running. Apply it when no flow load and no dbt run is in progress.
--
-- Needs 054 and 055 (the materialized view and its function), 057 (dbt_runner reads the view) and one dbt build of the model as a materialized view after this file's
-- pull request merged (the DAG pgdt_dbt by hand). Refuses to run on any server but pgdt-db (the same pin as 054 to 057). Idempotent: a second run finds the view over
-- dbt_dev.input_coverage, skips the swap and still runs the assertions.
-- Ends with assertions: the view, its owner a superuser, reading dbt_dev.input_coverage and nothing else, the eight columns in order with the model's types, not a
-- security_invoker view, no write held by anyone, nothing for PUBLIC, every role that holds SELECT and has USAGE on public_data reads a row as itself, the function gone,
-- dbt_runner neither owner nor member of the owner nor able to create in public_data, and the rows fresh.
--
-- No transaction control in this file, so governance/migration_engine_reads.py can rehearse it inside a rolled-back transaction, and db/apply_migrations.py runs it in one
-- transaction with its ledger row (db/migration_txn.py).
-- Reversal: db/rollback/058_input_coverage_before.sql (the materialized view of 054 with its rows, the function of 055 and its grant, the readers' grants, the catalogue
--           row, the ledger row), run BEFORE the code of this pull request is reverted: reverted code builds the model as a table, and that replace would drop this view.

-- 0. the refusal: only the development server
DO $$
DECLARE
  got text;
BEGIN
  SELECT system_identifier::text INTO got FROM pg_control_system();
  IF got IS DISTINCT FROM '7652183840304943142' THEN
    RAISE EXCEPTION 'migrate_058 refuses to run: this server''s system_identifier is % and pgdt-db''s is 7652183840304943142.', got;
  END IF;
END $$;

SET LOCAL lock_timeout = '10s';

-- 1. the preconditions and the swap. A second run finds the view and goes straight to the assertions.
DO $$
DECLARE
  kind "char";
  dbt_kind "char";
  owner_ name;
  owner_super boolean;
  readers text[];
  r text;
  stored_cols text;
  dbt_cols text;
  differ bigint;
  fresh boolean;
BEGIN
  IF to_regclass('dbt_dev.input_coverage') IS NULL THEN
    RAISE EXCEPTION 'migrate_058: dbt_dev.input_coverage does not exist: run the DAG pgdt_dbt once after the pull request of this file merged, then apply';
  END IF;
  SELECT c.relkind, c.relowner::regrole::name INTO dbt_kind, owner_ FROM pg_class c WHERE c.oid = 'dbt_dev.input_coverage'::regclass;
  IF dbt_kind <> 'm' THEN
    RAISE EXCEPTION 'migrate_058: dbt_dev.input_coverage is not a materialized view (relkind %): the model is built as a table by older code; run the DAG pgdt_dbt at the merged head', dbt_kind;
  END IF;
  IF owner_ <> 'dbt_runner' THEN
    RAISE EXCEPTION 'migrate_058: dbt_dev.input_coverage is owned by %, not by dbt_runner, so dbt could not refresh it', owner_;
  END IF;
  IF NOT (SELECT relispopulated FROM pg_class WHERE oid = 'dbt_dev.input_coverage'::regclass) THEN
    RAISE EXCEPTION 'migrate_058: dbt_dev.input_coverage is not populated';
  END IF;
  PERFORM 1 FROM dbt_dev.input_coverage LIMIT 1;                -- holds ACCESS SHARE to the end: no dbt refresh can start before the swap is done

  SELECT c.relkind INTO kind FROM pg_class c WHERE c.oid = 'public_data.input_coverage'::regclass;
  IF kind = 'v' AND EXISTS (SELECT 1 FROM pg_rewrite w JOIN pg_depend d ON d.objid = w.oid AND d.classid = 'pg_rewrite'::regclass
                             WHERE w.ev_class = 'public_data.input_coverage'::regclass AND d.refobjid = 'dbt_dev.input_coverage'::regclass) THEN
    RAISE NOTICE 'migrate_058: public_data.input_coverage is already the view over dbt_dev.input_coverage';
    RETURN;
  END IF;
  IF kind IS DISTINCT FROM 'm' THEN
    RAISE EXCEPTION 'migrate_058: public_data.input_coverage is neither the materialized view of migrate_054 nor the view of this file (relkind %)', kind;
  END IF;
  PERFORM 1 FROM public_data.input_coverage LIMIT 1;            -- the same for the stored copy

  SELECT c.relowner::regrole::name, ro.rolsuper INTO owner_, owner_super
    FROM pg_class c JOIN pg_roles ro ON ro.oid = c.relowner WHERE c.oid = 'public_data.input_coverage'::regclass;
  IF NOT owner_super THEN
    RAISE EXCEPTION 'migrate_058: public_data.input_coverage is owned by %, which is not a superuser (migrate_055 asserted one); the view would need a grant on dbt_dev', owner_;
  END IF;

  -- the same eight columns, in the same order, with the same types
  SELECT string_agg(a.attname || ' ' || format_type(a.atttypid, a.atttypmod), ', ' ORDER BY a.attnum) INTO stored_cols
    FROM pg_attribute a WHERE a.attrelid = 'public_data.input_coverage'::regclass AND a.attnum > 0 AND NOT a.attisdropped;
  SELECT string_agg(a.attname || ' ' || format_type(a.atttypid, a.atttypmod), ', ' ORDER BY a.attnum) INTO dbt_cols
    FROM pg_attribute a WHERE a.attrelid = 'dbt_dev.input_coverage'::regclass AND a.attnum > 0 AND NOT a.attisdropped;
  IF stored_cols IS DISTINCT FROM dbt_cols THEN
    RAISE EXCEPTION 'migrate_058: the columns differ: public_data.input_coverage has (%), dbt_dev.input_coverage has (%)', stored_cols, dbt_cols;
  END IF;

  -- the strangler proof, once more, on the seven data columns (refreshed_at is the time of each one's own build, so it is left out)
  SELECT count(*) INTO differ FROM (
    (SELECT utility, fiscal_year, n_rows, n_devices, min_ts, max_ts, loaded_at FROM dbt_dev.input_coverage
     EXCEPT SELECT utility, fiscal_year, n_rows, n_devices, min_ts, max_ts, loaded_at FROM public_data.input_coverage)
    UNION ALL
    (SELECT utility, fiscal_year, n_rows, n_devices, min_ts, max_ts, loaded_at FROM public_data.input_coverage
     EXCEPT SELECT utility, fiscal_year, n_rows, n_devices, min_ts, max_ts, loaded_at FROM dbt_dev.input_coverage)) d;
  IF differ <> 0 THEN
    RAISE EXCEPTION 'migrate_058: dbt_dev.input_coverage and public_data.input_coverage differ in % row(s): a load ran between the two builds; as a superuser SELECT public_data.refresh_input_coverage(), run the DAG pgdt_dbt again, then apply', differ;
  END IF;

  -- the dbt rows are fresh: built at or after the newest successful flow_measured batch (C15's rule)
  SELECT coalesce((SELECT max(refreshed_at) FROM dbt_dev.input_coverage)
                  >= (SELECT max(loaded_at) FROM metadata.raw_ingestion
                       WHERE target_schema = 'public_data' AND target_table = 'flow_measured' AND status = 'success'), true) INTO fresh;
  IF NOT fresh THEN
    RAISE EXCEPTION 'migrate_058: dbt_dev.input_coverage was built before the newest successful flow_measured batch: run the DAG pgdt_dbt, then apply';
  END IF;

  -- who may read it today: kept as it is, by role, after the swap
  SELECT coalesce(array_agg(DISTINCT a.grantee::regrole::text), ARRAY[]::text[]) INTO readers
    FROM pg_class c, aclexplode(c.relacl) a
   WHERE c.oid = 'public_data.input_coverage'::regclass AND a.grantee <> c.relowner AND a.privilege_type = 'SELECT' AND a.grantee <> 0;

  DROP FUNCTION public_data.refresh_input_coverage();
  DROP MATERIALIZED VIEW public_data.input_coverage;
  CREATE VIEW public_data.input_coverage AS
   SELECT utility, fiscal_year, n_rows, n_devices, min_ts, max_ts, loaded_at, refreshed_at
     FROM dbt_dev.input_coverage;
  EXECUTE format('ALTER VIEW public_data.input_coverage OWNER TO %I', owner_);

  COMMENT ON VIEW public_data.input_coverage IS
    'Per utility and fiscal year, what public_data.flow_estimation_input holds: rows, devices, first and last hour, newest load time (loaded_at), and when dbt last built these rows (refreshed_at). A view over dbt_dev.input_coverage, the dbt model input_coverage (dbt/models/input_coverage.sql), rebuilt by the Airflow DAG pgdt_dbt after a flow load; C15 fails when refreshed_at is older than the newest successful flow_measured batch in metadata.raw_ingestion. Reads that view only (no answer key, no held device). migrate_058.';
  REVOKE ALL ON public_data.input_coverage FROM PUBLIC;

  -- as migrate_035 and 054: public_data's default privileges give researcher_rw and pi_admin writes on every new relation; take them back
  FOREACH r IN ARRAY ARRAY['researcher_rw', 'pi_admin'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
      EXECUTE format('REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON public_data.input_coverage FROM %I', r);
    END IF;
  END LOOP;
  FOREACH r IN ARRAY readers LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
      EXECUTE format('GRANT SELECT ON public_data.input_coverage TO %I', r);
    END IF;
  END LOOP;

  UPDATE metadata.table_catalog
     SET description = 'What the estimation input holds per utility and fiscal year (rows, devices, first and last hour, newest load time, and when dbt built the rows): a view over the dbt model input_coverage, rebuilt by Airflow after each flow load. Freshness page and C15. No answer key',
         source = 'migrate_058'
   WHERE schema_name = 'public_data' AND table_name = 'input_coverage';
END $$;

-- 2. the assertions, on every run
DO $$
DECLARE
  v record;
  bad text;
  cols text;
  dbt_cols text;
  r text;
  seen boolean;
  fresh boolean;
BEGIN
  SELECT c.relkind, c.reloptions, ro.rolsuper, c.relowner INTO v
    FROM pg_class c JOIN pg_roles ro ON ro.oid = c.relowner WHERE c.oid = 'public_data.input_coverage'::regclass;
  IF v.relkind <> 'v' THEN
    RAISE EXCEPTION 'migrate_058: public_data.input_coverage is not a view (relkind %)', v.relkind;
  END IF;
  IF NOT v.rolsuper THEN
    RAISE EXCEPTION 'migrate_058: public_data.input_coverage is not owned by a superuser, so its readers could not read dbt_dev through it';
  END IF;
  IF v.reloptions IS NOT NULL AND EXISTS (SELECT 1 FROM unnest(v.reloptions) o WHERE o ILIKE 'security_invoker=%' AND o NOT ILIKE 'security_invoker=false') THEN
    RAISE EXCEPTION 'migrate_058: public_data.input_coverage is a security_invoker view: its readers would need a grant on dbt_dev';
  END IF;

  -- it reads dbt_dev.input_coverage and nothing else
  SELECT string_agg(DISTINCT d.refobjid::regclass::text, ', ') INTO bad
    FROM pg_rewrite w JOIN pg_depend d ON d.objid = w.oid AND d.classid = 'pg_rewrite'::regclass AND d.refclassid = 'pg_class'::regclass
   WHERE w.ev_class = 'public_data.input_coverage'::regclass AND d.refobjid <> w.ev_class;
  IF bad IS DISTINCT FROM 'dbt_dev.input_coverage' THEN
    RAISE EXCEPTION 'migrate_058: public_data.input_coverage reads % (expected dbt_dev.input_coverage alone)', coalesce(bad, 'nothing');
  END IF;
  IF (SELECT relkind FROM pg_class WHERE oid = 'dbt_dev.input_coverage'::regclass) <> 'm' THEN
    RAISE EXCEPTION 'migrate_058: dbt_dev.input_coverage is not a materialized view';
  END IF;

  SELECT string_agg(a.attname || ' ' || format_type(a.atttypid, a.atttypmod), ', ' ORDER BY a.attnum) INTO cols
    FROM pg_attribute a WHERE a.attrelid = 'public_data.input_coverage'::regclass AND a.attnum > 0 AND NOT a.attisdropped;
  SELECT string_agg(a.attname || ' ' || format_type(a.atttypid, a.atttypmod), ', ' ORDER BY a.attnum) INTO dbt_cols
    FROM pg_attribute a WHERE a.attrelid = 'dbt_dev.input_coverage'::regclass AND a.attnum > 0 AND NOT a.attisdropped;
  IF (SELECT string_agg(a.attname, ',' ORDER BY a.attnum) FROM pg_attribute a
       WHERE a.attrelid = 'public_data.input_coverage'::regclass AND a.attnum > 0 AND NOT a.attisdropped)
     <> 'utility,fiscal_year,n_rows,n_devices,min_ts,max_ts,loaded_at,refreshed_at' THEN
    RAISE EXCEPTION 'migrate_058: public_data.input_coverage has the columns % (expected utility,fiscal_year,n_rows,n_devices,min_ts,max_ts,loaded_at,refreshed_at)', cols;
  END IF;
  IF cols IS DISTINCT FROM dbt_cols THEN
    RAISE EXCEPTION 'migrate_058: the view (%) and dbt_dev.input_coverage (%) differ in their column types', cols, dbt_cols;
  END IF;

  -- no write held by anyone but the owner, nothing for PUBLIC
  SELECT string_agg(DISTINCT CASE WHEN a.grantee = 0 THEN 'PUBLIC' ELSE a.grantee::regrole::text END || ':' || a.privilege_type, ' ') INTO bad
    FROM pg_class c, aclexplode(c.relacl) a
   WHERE c.oid = 'public_data.input_coverage'::regclass AND a.grantee <> c.relowner
     AND (a.grantee = 0 OR a.privilege_type IN ('INSERT', 'UPDATE', 'DELETE', 'TRUNCATE', 'REFERENCES', 'TRIGGER'));
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_058: public_data.input_coverage grants more than SELECT, or anything to PUBLIC: %', bad;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_class c, aclexplode(c.relacl) a WHERE c.oid = 'dbt_dev.input_coverage'::regclass AND a.grantee = 0) THEN
    RAISE EXCEPTION 'migrate_058: PUBLIC holds a privilege on dbt_dev.input_coverage';
  END IF;

  -- readable, not only granted: every role that holds SELECT and could read before (USAGE on public_data) reads a row as itself, where the owner sees one
  IF EXISTS (SELECT 1 FROM public_data.input_coverage) THEN
    FOR r IN SELECT DISTINCT a.grantee::regrole::text FROM pg_class c, aclexplode(c.relacl) a
              WHERE c.oid = 'public_data.input_coverage'::regclass AND a.grantee <> c.relowner AND a.grantee <> 0 AND a.privilege_type = 'SELECT'
                AND has_schema_privilege(a.grantee, 'public_data', 'USAGE') LOOP
      EXECUTE format('SET LOCAL ROLE %I', r);
      EXECUTE 'SELECT EXISTS (SELECT 1 FROM public_data.input_coverage)' INTO seen;
      RESET ROLE;
      IF NOT seen THEN
        RAISE EXCEPTION 'migrate_058: % holds SELECT on public_data.input_coverage but reads no row of it', r;
      END IF;
    END LOOP;
  END IF;

  -- the refresh function is gone with the stored copy
  IF to_regprocedure('public_data.refresh_input_coverage()') IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_058: public_data.refresh_input_coverage() still exists';
  END IF;

  -- dbt_runner builds the rows and nothing more: not the view's owner nor a member of it, no CREATE in public_data
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dbt_runner') THEN
    IF pg_has_role('dbt_runner', v.relowner, 'USAGE') THEN
      RAISE EXCEPTION 'migrate_058: dbt_runner owns public_data.input_coverage or is a member of its owner';
    END IF;
    IF has_schema_privilege('dbt_runner', 'public_data', 'CREATE') THEN
      RAISE EXCEPTION 'migrate_058: dbt_runner can create objects in public_data';
    END IF;
  END IF;

  -- and the rows are fresh, by C15's rule
  SELECT coalesce((SELECT max(refreshed_at) FROM public_data.input_coverage)
                  >= (SELECT max(loaded_at) FROM metadata.raw_ingestion
                       WHERE target_schema = 'public_data' AND target_table = 'flow_measured' AND status = 'success'), true) INTO fresh;
  IF NOT fresh THEN
    RAISE EXCEPTION 'migrate_058: public_data.input_coverage is stale: a successful flow_measured batch is newer than its refreshed_at';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM metadata.table_catalog WHERE schema_name = 'public_data' AND table_name = 'input_coverage' AND source = 'migrate_058') THEN
    RAISE EXCEPTION 'migrate_058: the catalogue row of public_data.input_coverage does not name migrate_058';
  END IF;
END $$;
