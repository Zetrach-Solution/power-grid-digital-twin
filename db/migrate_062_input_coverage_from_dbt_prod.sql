-- migrate_062: public_data.input_coverage reads the prod target's build, dbt_prod.input_coverage, instead of dbt_dev's (2026-11-27)
--
-- Why. migrate_058 made public_data.input_coverage a view over dbt_dev.input_coverage, the schema every dbt build wrote, an agent's manual run included. dbt
-- now keeps development and production apart by target (dbt/profiles.yml): the Airflow DAG pgdt_dbt alone builds the prod target, schema dbt_prod (migrate_061),
-- and an agent's run builds dbt_dev. This file points the readers' view at the prod build, so what the readers see (dt/publish/freshness_rows.py,
-- orchestration/freshness.py, dt/validate/demo2_check.py, contract C15 through dt/ingest/coverage_refresh.py) is only ever what the DAG built.
--
-- What it does, in one transaction:
--   * preconditions: dbt_prod exists and is owned by dbt_runner (migrate_061); dbt_prod.input_coverage exists as dbt builds it (a materialized view owned by
--     dbt_runner, populated, with the view's eight columns and types, and the same defining query as dbt_dev.input_coverage, the relation the readers read
--     now); public_data.input_coverage is still migrate_058's view over dbt_dev.input_coverage alone, owned by a superuser; the prod rows are fresh (their
--     refreshed_at is at or after the newest successful public_data.flow_measured batch); and when dbt_dev's rows are fresh too, the seven data columns of
--     the two are identical in both directions. A failed precondition stops the file and changes nothing.
--   * the repoint: CREATE OR REPLACE VIEW public_data.input_coverage AS the same eight columns of dbt_prod.input_coverage. The view is replaced in place, so its
--     owner (a superuser, which reads dbt_prod without any grant on it), its readers' grants and its revoked writes stay as migrate_058 left them, and dbt_prod
--     stays closed to every other role (migrate_061); the comment and the catalogue row say so (source migrate_062).
--
-- After it, dbt_dev.input_coverage has no dependent: an agent's dev build may refresh or replace it without touching the readers. dbt_prod.input_coverage keeps
-- migrate_058's two rules (dbt/models/schema.yml: materialized_view, full_refresh false), since a replace would end in DROP ... CASCADE and take this view.
--
-- The firewall is unchanged: the model reads public_data.flow_estimation_input and nothing else (no answer key, no held device); counts and times only.
--
-- Lock. The first read of each relation holds ACCESS SHARE to the end, so no dbt refresh (ACCESS EXCLUSIVE, about 110 s) can interleave; lock_timeout makes
-- the file fail, not queue, if one is running. Apply it when no flow load and no dbt run is in progress.
--
-- Order. Needs 058 (the view), 061 (the schema) and one prod build of the model: merge the pull request that carries this file, apply migrate_061, let the
-- Airflow clone take the merged DAG, trigger pgdt_dbt by hand once (it builds the whole project into dbt_prod), then apply this file. Refuses to run on any
-- server but pgdt-db (the same pin as 030 to 061). Idempotent: a second run finds the view over dbt_prod.input_coverage, skips the repoint and still runs the
-- assertions.
-- Ends with assertions: the view, its owner a superuser, reading dbt_prod.input_coverage and nothing else, the eight columns in order with the model's types,
-- not a security_invoker view, no write held by anyone, nothing for PUBLIC on the view, on dbt_prod.input_coverage or on dbt_prod, every role that holds SELECT
-- and has USAGE on public_data reads a row as itself, dbt_runner neither owner nor member of the owner nor able to create in public_data, the rows fresh, and the
-- catalogue row.
--
-- No transaction control in this file, so governance/migration_engine_reads.py can rehearse it inside a rolled-back transaction, and db/apply_migrations.py runs it in one
-- transaction with its ledger row (db/migration_txn.py).
-- Reversal: db/rollback/062_input_coverage_from_dbt_prod_before.sql (the view over dbt_dev.input_coverage again, migrate_058's comment and catalogue row, the
--           ledger row), run BEFORE the code of this pull request is reverted.

-- 0. the refusal: only the development server
DO $$
DECLARE
  got text;
BEGIN
  SELECT system_identifier::text INTO got FROM pg_control_system();
  IF got IS DISTINCT FROM '7652183840304943142' THEN
    RAISE EXCEPTION 'migrate_062 refuses to run: this server''s system_identifier is % and pgdt-db''s is 7652183840304943142.', got;
  END IF;
END $$;

SET LOCAL lock_timeout = '10s';

-- 1. the preconditions and the repoint. A second run finds the view over dbt_prod and goes straight to the assertions.
DO $$
DECLARE
  kind "char";
  prod_kind "char";
  owner_ name;
  owner_super boolean;
  reads text;
  view_cols text;
  prod_cols text;
  prod_def text;
  dev_def text;
  newest timestamptz;
  prod_fresh boolean;
  dev_fresh boolean;
  differ bigint;
BEGIN
  SELECT r.rolname INTO owner_ FROM pg_namespace n JOIN pg_roles r ON r.oid = n.nspowner WHERE n.nspname = 'dbt_prod';
  IF owner_ IS DISTINCT FROM 'dbt_runner' THEN
    RAISE EXCEPTION 'migrate_062: dbt_prod is owned by % (expected dbt_runner): apply migrate_061 first', coalesce(owner_, 'nobody: it does not exist');
  END IF;
  IF to_regclass('dbt_prod.input_coverage') IS NULL THEN
    RAISE EXCEPTION 'migrate_062: dbt_prod.input_coverage does not exist: trigger the DAG pgdt_dbt by hand once after migrate_061 is applied, then apply';
  END IF;
  SELECT c.relkind, c.relowner::regrole::name INTO prod_kind, owner_ FROM pg_class c WHERE c.oid = 'dbt_prod.input_coverage'::regclass;
  IF prod_kind <> 'm' THEN
    RAISE EXCEPTION 'migrate_062: dbt_prod.input_coverage is not a materialized view (relkind %): it was built by code older than migrate_058''s; run the DAG pgdt_dbt at the merged head', prod_kind;
  END IF;
  IF owner_ <> 'dbt_runner' THEN
    RAISE EXCEPTION 'migrate_062: dbt_prod.input_coverage is owned by %, not by dbt_runner, so dbt could not refresh it', owner_;
  END IF;
  IF NOT (SELECT relispopulated FROM pg_class WHERE oid = 'dbt_prod.input_coverage'::regclass) THEN
    RAISE EXCEPTION 'migrate_062: dbt_prod.input_coverage is not populated';
  END IF;
  PERFORM 1 FROM dbt_prod.input_coverage LIMIT 1;               -- holds ACCESS SHARE to the end: no dbt refresh can start before the repoint is done

  SELECT c.relkind INTO kind FROM pg_class c WHERE c.oid = 'public_data.input_coverage'::regclass;
  IF kind IS DISTINCT FROM 'v' THEN
    RAISE EXCEPTION 'migrate_062: public_data.input_coverage is not the view of migrate_058 (relkind %)', kind;
  END IF;
  SELECT string_agg(DISTINCT d.refobjid::regclass::text, ', ') INTO reads
    FROM pg_rewrite w JOIN pg_depend d ON d.objid = w.oid AND d.classid = 'pg_rewrite'::regclass AND d.refclassid = 'pg_class'::regclass
   WHERE w.ev_class = 'public_data.input_coverage'::regclass AND d.refobjid <> w.ev_class;
  IF reads = 'dbt_prod.input_coverage' THEN
    RAISE NOTICE 'migrate_062: public_data.input_coverage is already the view over dbt_prod.input_coverage';
    RETURN;
  END IF;
  IF reads IS DISTINCT FROM 'dbt_dev.input_coverage' THEN
    RAISE EXCEPTION 'migrate_062: public_data.input_coverage reads % (expected migrate_058''s view over dbt_dev.input_coverage alone)', coalesce(reads, 'nothing');
  END IF;
  PERFORM 1 FROM public_data.input_coverage LIMIT 1;            -- the same for the view and dbt_dev.input_coverage under it

  SELECT ro.rolsuper, c.relowner::regrole::name INTO owner_super, owner_
    FROM pg_class c JOIN pg_roles ro ON ro.oid = c.relowner WHERE c.oid = 'public_data.input_coverage'::regclass;
  IF NOT owner_super THEN
    RAISE EXCEPTION 'migrate_062: public_data.input_coverage is owned by %, which is not a superuser (migrate_058 asserted one); the view would need a grant on dbt_prod', owner_;
  END IF;

  -- the same eight columns, in the same order, with the same types: CREATE OR REPLACE VIEW keeps them, and the readers see no change of shape
  SELECT string_agg(a.attname || ' ' || format_type(a.atttypid, a.atttypmod), ', ' ORDER BY a.attnum) INTO view_cols
    FROM pg_attribute a WHERE a.attrelid = 'public_data.input_coverage'::regclass AND a.attnum > 0 AND NOT a.attisdropped;
  SELECT string_agg(a.attname || ' ' || format_type(a.atttypid, a.atttypmod), ', ' ORDER BY a.attnum) INTO prod_cols
    FROM pg_attribute a WHERE a.attrelid = 'dbt_prod.input_coverage'::regclass AND a.attnum > 0 AND NOT a.attisdropped;
  IF view_cols IS DISTINCT FROM prod_cols THEN
    RAISE EXCEPTION 'migrate_062: the columns differ: public_data.input_coverage has (%), dbt_prod.input_coverage has (%)', view_cols, prod_cols;
  END IF;

  -- the same defining query as the relation the readers read now: the prod build is the same model, not an older or newer one
  prod_def := pg_get_viewdef('dbt_prod.input_coverage'::regclass);
  dev_def := pg_get_viewdef('dbt_dev.input_coverage'::regclass);
  IF prod_def IS DISTINCT FROM dev_def THEN
    RAISE EXCEPTION 'migrate_062: dbt_prod.input_coverage and dbt_dev.input_coverage have different defining queries: build both from the merged head (the DAG for prod), then apply';
  END IF;

  -- the prod rows are fresh: built at or after the newest successful flow_measured batch (C15's rule)
  SELECT max(loaded_at) INTO newest FROM metadata.raw_ingestion
   WHERE target_schema = 'public_data' AND target_table = 'flow_measured' AND status = 'success';
  SELECT coalesce((SELECT max(refreshed_at) FROM dbt_prod.input_coverage) >= newest, true) INTO prod_fresh;
  IF NOT prod_fresh THEN
    RAISE EXCEPTION 'migrate_062: dbt_prod.input_coverage was built before the newest successful flow_measured batch: trigger the DAG pgdt_dbt, then apply';
  END IF;

  -- and when dbt_dev's rows are fresh too, the two are the same rows on the seven data columns (refreshed_at is each build's own time, so it is left out)
  SELECT coalesce((SELECT max(refreshed_at) FROM dbt_dev.input_coverage) >= newest, true) INTO dev_fresh;
  IF dev_fresh THEN
    SELECT count(*) INTO differ FROM (
      (SELECT utility, fiscal_year, n_rows, n_devices, min_ts, max_ts, loaded_at FROM dbt_prod.input_coverage
       EXCEPT SELECT utility, fiscal_year, n_rows, n_devices, min_ts, max_ts, loaded_at FROM dbt_dev.input_coverage)
      UNION ALL
      (SELECT utility, fiscal_year, n_rows, n_devices, min_ts, max_ts, loaded_at FROM dbt_dev.input_coverage
       EXCEPT SELECT utility, fiscal_year, n_rows, n_devices, min_ts, max_ts, loaded_at FROM dbt_prod.input_coverage)) d;
    IF differ <> 0 THEN
      RAISE EXCEPTION 'migrate_062: dbt_prod.input_coverage and dbt_dev.input_coverage differ in % row(s): the input changed between the two builds; trigger the DAG pgdt_dbt again, then apply', differ;
    END IF;
  END IF;

  CREATE OR REPLACE VIEW public_data.input_coverage AS
   SELECT utility, fiscal_year, n_rows, n_devices, min_ts, max_ts, loaded_at, refreshed_at
     FROM dbt_prod.input_coverage;

  COMMENT ON VIEW public_data.input_coverage IS
    'Per utility and fiscal year, what public_data.flow_estimation_input holds: rows, devices, first and last hour, newest load time (loaded_at), and when dbt last built these rows (refreshed_at). A view over dbt_prod.input_coverage, the dbt model input_coverage (dbt/models/input_coverage.sql) as the prod target builds it, which the Airflow DAG pgdt_dbt alone does after a flow load; C15 fails when refreshed_at is older than the newest successful flow_measured batch in metadata.raw_ingestion. Reads that view only (no answer key, no held device). migrate_058, migrate_062.';

  UPDATE metadata.table_catalog
     SET description = 'What the estimation input holds per utility and fiscal year (rows, devices, first and last hour, newest load time, and when dbt built the rows): a view over the dbt model input_coverage as the prod target builds it, rebuilt by Airflow after each flow load. Freshness page and C15. No answer key',
         source = 'migrate_062'
   WHERE schema_name = 'public_data' AND table_name = 'input_coverage';
END $$;

-- 2. the assertions, on every run
DO $$
DECLARE
  v record;
  bad text;
  cols text;
  prod_cols text;
  r text;
  seen boolean;
  fresh boolean;
BEGIN
  SELECT c.relkind, c.reloptions, ro.rolsuper, c.relowner INTO v
    FROM pg_class c JOIN pg_roles ro ON ro.oid = c.relowner WHERE c.oid = 'public_data.input_coverage'::regclass;
  IF v.relkind <> 'v' THEN
    RAISE EXCEPTION 'migrate_062: public_data.input_coverage is not a view (relkind %)', v.relkind;
  END IF;
  IF NOT v.rolsuper THEN
    RAISE EXCEPTION 'migrate_062: public_data.input_coverage is not owned by a superuser, so its readers could not read dbt_prod through it';
  END IF;
  IF v.reloptions IS NOT NULL AND EXISTS (SELECT 1 FROM unnest(v.reloptions) o WHERE o ILIKE 'security_invoker=%' AND o NOT ILIKE 'security_invoker=false') THEN
    RAISE EXCEPTION 'migrate_062: public_data.input_coverage is a security_invoker view: its readers would need a grant on dbt_prod';
  END IF;

  -- it reads dbt_prod.input_coverage and nothing else
  SELECT string_agg(DISTINCT d.refobjid::regclass::text, ', ') INTO bad
    FROM pg_rewrite w JOIN pg_depend d ON d.objid = w.oid AND d.classid = 'pg_rewrite'::regclass AND d.refclassid = 'pg_class'::regclass
   WHERE w.ev_class = 'public_data.input_coverage'::regclass AND d.refobjid <> w.ev_class;
  IF bad IS DISTINCT FROM 'dbt_prod.input_coverage' THEN
    RAISE EXCEPTION 'migrate_062: public_data.input_coverage reads % (expected dbt_prod.input_coverage alone)', coalesce(bad, 'nothing');
  END IF;
  IF (SELECT relkind FROM pg_class WHERE oid = 'dbt_prod.input_coverage'::regclass) <> 'm' THEN
    RAISE EXCEPTION 'migrate_062: dbt_prod.input_coverage is not a materialized view';
  END IF;
  IF (SELECT relowner::regrole::name FROM pg_class WHERE oid = 'dbt_prod.input_coverage'::regclass) <> 'dbt_runner' THEN
    RAISE EXCEPTION 'migrate_062: dbt_prod.input_coverage is not owned by dbt_runner';
  END IF;

  SELECT string_agg(a.attname || ' ' || format_type(a.atttypid, a.atttypmod), ', ' ORDER BY a.attnum) INTO cols
    FROM pg_attribute a WHERE a.attrelid = 'public_data.input_coverage'::regclass AND a.attnum > 0 AND NOT a.attisdropped;
  SELECT string_agg(a.attname || ' ' || format_type(a.atttypid, a.atttypmod), ', ' ORDER BY a.attnum) INTO prod_cols
    FROM pg_attribute a WHERE a.attrelid = 'dbt_prod.input_coverage'::regclass AND a.attnum > 0 AND NOT a.attisdropped;
  IF (SELECT string_agg(a.attname, ',' ORDER BY a.attnum) FROM pg_attribute a
       WHERE a.attrelid = 'public_data.input_coverage'::regclass AND a.attnum > 0 AND NOT a.attisdropped)
     <> 'utility,fiscal_year,n_rows,n_devices,min_ts,max_ts,loaded_at,refreshed_at' THEN
    RAISE EXCEPTION 'migrate_062: public_data.input_coverage has the columns % (expected utility,fiscal_year,n_rows,n_devices,min_ts,max_ts,loaded_at,refreshed_at)', cols;
  END IF;
  IF cols IS DISTINCT FROM prod_cols THEN
    RAISE EXCEPTION 'migrate_062: the view (%) and dbt_prod.input_coverage (%) differ in their column types', cols, prod_cols;
  END IF;

  -- no write held by anyone but the owner, nothing for PUBLIC; dbt_prod and its relation stay closed
  SELECT string_agg(DISTINCT CASE WHEN a.grantee = 0 THEN 'PUBLIC' ELSE a.grantee::regrole::text END || ':' || a.privilege_type, ' ') INTO bad
    FROM pg_class c, aclexplode(c.relacl) a
   WHERE c.oid = 'public_data.input_coverage'::regclass AND a.grantee <> c.relowner
     AND (a.grantee = 0 OR a.privilege_type IN ('INSERT', 'UPDATE', 'DELETE', 'TRUNCATE', 'REFERENCES', 'TRIGGER'));
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_062: public_data.input_coverage grants more than SELECT, or anything to PUBLIC: %', bad;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_class c, aclexplode(c.relacl) a WHERE c.oid = 'dbt_prod.input_coverage'::regclass AND a.grantee = 0) THEN
    RAISE EXCEPTION 'migrate_062: PUBLIC holds a privilege on dbt_prod.input_coverage';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_namespace n, aclexplode(n.nspacl) a WHERE n.nspname = 'dbt_prod' AND a.grantee <> n.nspowner) THEN
    RAISE EXCEPTION 'migrate_062: a role other than dbt_runner holds a privilege on the schema dbt_prod';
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
        RAISE EXCEPTION 'migrate_062: % holds SELECT on public_data.input_coverage but reads no row of it', r;
      END IF;
    END LOOP;
  END IF;

  -- dbt_runner builds the rows and nothing more: not the view's owner nor a member of it, no CREATE in public_data
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dbt_runner') THEN
    IF pg_has_role('dbt_runner', v.relowner, 'USAGE') THEN
      RAISE EXCEPTION 'migrate_062: dbt_runner owns public_data.input_coverage or is a member of its owner';
    END IF;
    IF has_schema_privilege('dbt_runner', 'public_data', 'CREATE') THEN
      RAISE EXCEPTION 'migrate_062: dbt_runner can create objects in public_data';
    END IF;
  END IF;

  -- and the rows are fresh, by C15's rule
  SELECT coalesce((SELECT max(refreshed_at) FROM public_data.input_coverage)
                  >= (SELECT max(loaded_at) FROM metadata.raw_ingestion
                       WHERE target_schema = 'public_data' AND target_table = 'flow_measured' AND status = 'success'), true) INTO fresh;
  IF NOT fresh THEN
    RAISE EXCEPTION 'migrate_062: public_data.input_coverage is stale: a successful flow_measured batch is newer than its refreshed_at';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM metadata.table_catalog WHERE schema_name = 'public_data' AND table_name = 'input_coverage' AND source = 'migrate_062') THEN
    RAISE EXCEPTION 'migrate_062: the catalogue row of public_data.input_coverage does not name migrate_062';
  END IF;
END $$;
