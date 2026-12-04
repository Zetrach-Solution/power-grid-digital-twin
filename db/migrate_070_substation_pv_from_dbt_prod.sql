-- migrate_070: canonical.substation_pv, the engine's PV input, becomes a view over the prod target's build of the dbt model substation_pv,
-- dbt_prod.substation_pv (2026-11-30)
--
-- Why. Convergence lane A, one writer per relation, the last of its relations; the mechanism of migrate_064, 066 and 069. The rows had two writers: the
-- hand-run dt/foundation/build_substation_pv.py (DROP and CREATE TABLE AS, a primary key, a canonical.correction_log line) and the dbt model
-- dbt/models/substation_pv.sql, built into dbt_prod by the Airflow DAG pgdt_dbt alone (migrate_061) and compared with the table by the last strangler proof.
-- One definition is enough (decision 0049: dbt defines a dataset). This file keeps the readers' name, its six columns in the same order with the same types,
-- and its grants, and points the name at the model; the builder, the strangler proof, its report of known differences and the DAG's proof task are
-- retired in the same pull request. The builder wrote this table alone (its correction_log lines stay as history).
--
-- Both definitions round at the same place. Each column is round(<sum>::numeric, 1) over exact numeric sums: the weight is cast to numeric inside every sum
-- (D49, 2026-10-15), the residential and commercial capacities are numeric, so a sum does not depend on the order its rows arrive in, and pv_total_kw is
-- the two sums added before rounding (it can differ from the two rounded columns by 0.1 kW). The builder's statement and the model's SQL are the same
-- text, so the comparison below is exact on every column, with no tolerance; the columns are compared as text as well, so a value equal in number but
-- written with another scale is a difference too (an engine query divides it, and the rehearsal hashes rows as text).
--
-- Who reads it, all read only:
--   * the engine: dt/engine/estimate/v6_5/engine.py, covariates(), one query per area (ten of the engine's fifty, governance/migration_engine_reads.py
--     --queries): utility, station_id, pv_total_kw, pv_res_kw and pv_com_kw, joined to lab_data.substation_master and ordered by station name and
--     station_id under COLLATE "C", so it does not depend on the order rows are stored in;
--   * dt/validate/stage2_monthly_blend.py (the validation side, the same query shape); dt/foundation/build_national_atlas.py (the map);
--     dt/publish/grid_platform.py (the internal grid page); governance/check_contracts.py (C35, the stations with PV lost by the roll-up) and
--     governance/empty_keys.py (C14, the register keys); dt/registry/fingerprint.py (ENGINE_TABLES: the row count in each run's fingerprint);
--     experiments/bottomup_blind_tepco.py; legacy/gen_mesh_territory_html.py (frozen); the window 2 rehearsal (db/rehearsal/window2_checksums.sql, and
--     grid_rehearsal.sh, whose data dump of a view holds no rows, as for public_data.pv_mesh_1km since migrate_066);
--   * SELECT for every role that holds it today, kept by role (the pre-check lists them), dbt_runner's of migrate_030 among them (the source declaration
--     in dbt/models/sources.yml that the declared-table contract C43 needs; after this file no model or test reads the source);
--   * declarations, not queries: governance/firewall_scope.py TABLE_PROVENANCE (its producer, dbt:substation_pv from this pull request),
--     orchestration/lineage_datasets.py, dbt/catalogue_facts.yml and the catalogue text generated from it;
--   * the strangler proof dbt/tests/strangler_substation_pv_identical.sql and dbt/tests/strangler_known_differences_report.sql, retired here.
-- No view, rule, trigger or foreign key depends on it in the migrations (migrate_031 reads it in an assertion only), and this file refuses one.
--
-- How the engine read is rehearsed. The engine reads this name, so governance/migration_engine_reads.py rehearses this file before it is applied: it
-- fingerprints each of the engine's fifty queries (row count and an order-free sum of row hashes), runs this file inside BEGIN ... ROLLBACK, fingerprints
-- them again and reports any that moved. The Lead runs it on pgdt-db before applying, after the read-only pre-check:
--     DT_DB_CONTAINER=pgdt-db python governance/migration_engine_reads.py --execute db/migrate_070_substation_pv_from_dbt_prod.sql
-- and expects SAME (exit 0): all fifty results unchanged, the ten covariates queries on canonical.substation_pv among them, in rows and in hash. MOVED
-- (exit 1), could not rehearse (2) or ESCAPED (3) stops the apply. Since the rows are equal as text before the swap, every reader reads what it read before.
--
-- What it does, in one transaction:
--   * preconditions: dbt_prod exists and is owned by dbt_runner (migrate_061); migrate_030 (dbt_runner's SELECT, which the view keeps) and migrate_066
--     (public_data.pv_mesh_1km, the residential PV the builder read, a view over the model the substation_pv model reads by ref) are in the ledger;
--     dbt_prod.substation_pv exists as dbt builds it (a materialized view owned by dbt_runner, populated, with the six columns and types pinned below, one
--     row per key, and its keys the register allocation's stations, both ways: a build older than the allocation stops the file); canonical.substation_pv
--     is still the builder's table (the same columns and types), owned by a superuser, with no row-level security, no trigger, no view over it and no
--     foreign key to it, and with its catalogue row (C28); and the two hold the same rows. A failed precondition stops the file and changes nothing.
--   * the bound on the difference: none. No key in one only, both ways; the same row count; no row in one only on all six columns, both ways, by value
--     and as text. The Lead counts it read only on pgdt-db before applying; any difference, of any size, refuses.
--   * the swap: DROP TABLE canonical.substation_pv (RESTRICT: a relation that depends on it stops the file; its primary key goes with it, and the model's
--     one row per key is a dbt test, substation_pv_key_unique); CREATE VIEW canonical.substation_pv AS the six columns of dbt_prod.substation_pv; the
--     owner is the table's owner, a superuser, so the view reads dbt_prod without any grant on it and dbt_prod stays closed to every other role
--     (migrate_061); PUBLIC revoked, every write a default privilege of canonical gave the new relation revoked, and SELECT granted again to exactly the
--     roles that held it (a SELECT a default privilege added is revoked); one canonical.correction_log line; the catalogue row says so (source migrate_070).
--
-- Who rebuilds. Airflow: a manual run of the DAG pgdt_dbt builds the whole project, this model among it, as dbt_runner. A scheduled run (every 15 minutes)
-- selects only what reads the flow input, which this model does not, so after a load of an input (the register allocation
-- canonical.mesh_substation_allocation, the commercial PV mesh public_data.pv_com_mesh_1km, or an input of the residential PV allocation) the DAG is
-- triggered by hand (RUNBOOK.md), in place of running the builder. A refresh with unchanged inputs gives the same rows (exact numeric sums). dbt keeps the
-- relation across builds (a refresh, never a replace: materialized_view with full_refresh false), so this view survives every build; a replace would end
-- in DROP ... CASCADE and take the view with it. A refresh holds ACCESS EXCLUSIVE on dbt_prod.substation_pv while it runs, so an engine run reading the
-- view waits for it: trigger the DAG when no estimate is running. The model reads the model pv_mesh_1km by ref: as a materialized view it depends on that
-- relation, so a migration that replaces dbt_prod.pv_mesh_1km replaces it with it.
--
-- The firewall is unchanged: the model reads the register allocation, the residential PV (the model pv_mesh_1km) and the commercial PV mesh, as the
-- builder did, and no name on the estimating side's FORBIDDEN list (governance/firewall_scope.py). C17 follows the model in place of the builder
-- (TABLE_PROVENANCE "dbt:substation_pv"), and reaches the same tables. This file reads the two relations it compares, the allocation's keys, the
-- migration ledger and the catalogue: nothing of the answer key or the held data.
--
-- Lock. The table is locked in SHARE ROW EXCLUSIVE mode before it is compared (no other writer; readers go on until the DROP), and the first read of the
-- model holds ACCESS SHARE to the end, so no dbt refresh can interleave; lock_timeout makes the file fail, not queue, if either is busy. Apply it, and
-- rehearse it, when no dbt run and no estimate is in progress: the DROP holds ACCESS EXCLUSIVE on the name until the transaction ends.
--
-- Order. Needs 030, 061, 066 and one prod build of the model as a materialized view at the merged head: merge the pull request that carries this file,
-- let the Airflow clone take the merged DAG and dbt project, trigger pgdt_dbt by hand once (dbt replaces the table it built before by the materialized
-- view; nothing depends on it yet), count the difference read only, rehearse the engine's reads, then apply this file. Refuses to run on any server but
-- pgdt-db (the same pin as 030 to 069). Idempotent: a second run finds the view over dbt_prod.substation_pv, skips the swap and still runs the assertions.
-- Ends with assertions: the view, its owner a superuser, reading dbt_prod.substation_pv and nothing else, the six columns in order with the pinned types on
-- both relations, not a security_invoker view, no write held by anyone, nothing for PUBLIC on the view, on dbt_prod.substation_pv or on dbt_prod, every
-- role that holds SELECT and has USAGE on canonical reads a row as itself, dbt_runner among them (migrate_030) and neither owner nor member of the owner
-- nor able to create in canonical, one row per key, on the run that swapped the row count unchanged, the correction_log line and the catalogue row.
--
-- No transaction control in this file, so governance/migration_engine_reads.py can rehearse it inside a rolled-back transaction, and db/apply_migrations.py runs it in one
-- transaction with its ledger row (db/migration_txn.py).
-- Reversal: db/rollback/070_substation_pv_from_dbt_prod_before.sql (the builder's table again, filled from dbt_prod.substation_pv, with its key and the
--           readers' grants, a correction_log line, the catalogue row, the ledger row), run BEFORE the code of this pull request is reverted: reverted
--           code builds the model as a table, and that replace would drop this view.

-- 0. the refusal: only the development server
DO $$
DECLARE
  got text;
BEGIN
  SELECT system_identifier::text INTO got FROM pg_control_system();
  IF got IS DISTINCT FROM '7652183840304943142' THEN
    RAISE EXCEPTION 'migrate_070 refuses to run: this server''s system_identifier is % and pgdt-db''s is 7652183840304943142.', got;
  END IF;
END $$;

SET LOCAL lock_timeout = '10s';

-- 1. the preconditions and the swap. A second run finds the view over dbt_prod and goes straight to the assertions.
DO $$
DECLARE
  -- the builder's columns of canonical.substation_pv, in order, with their types (format_type()): the readers' shape, kept by the view
  typed constant text := 'utility text, station_id text, pv_res_kw numeric, pv_com_kw numeric, pv_total_kw numeric, n_com_mesh bigint';
  kind "char";
  prod_kind "char";
  owner_ name;
  owner_super boolean;
  reads text;
  stored_cols text;
  prod_cols text;
  blocker text;
  n_rows bigint;
  n_keys bigint;
  n_stored bigint;
  stale bigint;
  only_one_side bigint;
  rows_differ bigint;
  text_differ bigint;
  readers text[];
  writers text[];
  extra text[];
  r text;
BEGIN
  SELECT ro.rolname INTO owner_ FROM pg_namespace n JOIN pg_roles ro ON ro.oid = n.nspowner WHERE n.nspname = 'dbt_prod';
  IF owner_ IS DISTINCT FROM 'dbt_runner' THEN
    RAISE EXCEPTION 'migrate_070: dbt_prod is owned by % (expected dbt_runner): apply migrate_061 first', coalesce(owner_, 'nobody: it does not exist');
  END IF;
  IF NOT EXISTS (SELECT 1 FROM metadata.schema_migrations WHERE version = '030') THEN
    RAISE EXCEPTION 'migrate_070: migrate_030 is not in the ledger: dbt_runner''s SELECT on canonical.substation_pv, which the view keeps, comes from it';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM metadata.schema_migrations WHERE version = '066') THEN
    RAISE EXCEPTION 'migrate_070: migrate_066 is not in the ledger: the residential PV the builder read must be the model the substation_pv model reads; apply it first';
  END IF;

  -- the model, as dbt builds it
  IF to_regclass('dbt_prod.substation_pv') IS NULL THEN
    RAISE EXCEPTION 'migrate_070: dbt_prod.substation_pv does not exist: trigger the DAG pgdt_dbt by hand once after the pull request of this file merged, then apply';
  END IF;
  SELECT c.relkind, c.relowner::regrole::name INTO prod_kind, owner_ FROM pg_class c WHERE c.oid = 'dbt_prod.substation_pv'::regclass;
  IF prod_kind <> 'm' THEN
    RAISE EXCEPTION 'migrate_070: dbt_prod.substation_pv is not a materialized view (relkind %): it was built by code older than this file''s; run the DAG pgdt_dbt at the merged head', prod_kind;
  END IF;
  IF owner_ <> 'dbt_runner' THEN
    RAISE EXCEPTION 'migrate_070: dbt_prod.substation_pv is owned by %, not by dbt_runner, so dbt could not refresh it', owner_;
  END IF;
  IF NOT (SELECT relispopulated FROM pg_class WHERE oid = 'dbt_prod.substation_pv'::regclass) THEN
    RAISE EXCEPTION 'migrate_070: dbt_prod.substation_pv is not populated';
  END IF;
  PERFORM 1 FROM dbt_prod.substation_pv LIMIT 1;                -- holds ACCESS SHARE to the end: no dbt refresh can start before the swap is done

  SELECT string_agg(a.attname || ' ' || format_type(a.atttypid, a.atttypmod), ', ' ORDER BY a.attnum) INTO prod_cols
    FROM pg_attribute a WHERE a.attrelid = 'dbt_prod.substation_pv'::regclass AND a.attnum > 0 AND NOT a.attisdropped;
  IF prod_cols IS DISTINCT FROM typed THEN
    RAISE EXCEPTION 'migrate_070: dbt_prod.substation_pv has the columns (%), expected the builder''s (%)', prod_cols, typed;
  END IF;

  -- the stored relation: the builder's table, or this file's view (a second run)
  IF to_regclass('canonical.substation_pv') IS NULL THEN
    RAISE EXCEPTION 'migrate_070: canonical.substation_pv does not exist';
  END IF;
  SELECT c.relkind INTO kind FROM pg_class c WHERE c.oid = 'canonical.substation_pv'::regclass;
  IF kind = 'v' THEN
    SELECT string_agg(DISTINCT d.refobjid::regclass::text, ', ') INTO reads
      FROM pg_rewrite w JOIN pg_depend d ON d.objid = w.oid AND d.classid = 'pg_rewrite'::regclass AND d.refclassid = 'pg_class'::regclass
     WHERE w.ev_class = 'canonical.substation_pv'::regclass AND d.refobjid <> w.ev_class;
    IF reads = 'dbt_prod.substation_pv' THEN
      RAISE NOTICE 'migrate_070: canonical.substation_pv is already the view over dbt_prod.substation_pv';
      RETURN;
    END IF;
    RAISE EXCEPTION 'migrate_070: canonical.substation_pv is a view over % (expected the builder''s table, or this file''s view over dbt_prod.substation_pv)', coalesce(reads, 'nothing');
  END IF;
  IF kind IS DISTINCT FROM 'r' THEN
    RAISE EXCEPTION 'migrate_070: canonical.substation_pv is neither the builder''s table nor the view of this file (relkind %)', kind;
  END IF;

  SELECT ro.rolsuper, c.relowner::regrole::name INTO owner_super, owner_
    FROM pg_class c JOIN pg_roles ro ON ro.oid = c.relowner WHERE c.oid = 'canonical.substation_pv'::regclass;
  IF NOT owner_super THEN
    RAISE EXCEPTION 'migrate_070: canonical.substation_pv is owned by %, which is not a superuser; the view would need a grant on dbt_prod', owner_;
  END IF;
  SELECT string_agg(a.attname || ' ' || format_type(a.atttypid, a.atttypmod), ', ' ORDER BY a.attnum) INTO stored_cols
    FROM pg_attribute a WHERE a.attrelid = 'canonical.substation_pv'::regclass AND a.attnum > 0 AND NOT a.attisdropped;
  IF stored_cols IS DISTINCT FROM typed THEN
    RAISE EXCEPTION 'migrate_070: the columns differ: canonical.substation_pv has (%), the builder created (%)', stored_cols, typed;
  END IF;

  -- what a view cannot carry over, and what DROP would take with it: refused, not dropped
  IF (SELECT relrowsecurity FROM pg_class WHERE oid = 'canonical.substation_pv'::regclass) THEN
    RAISE EXCEPTION 'migrate_070: canonical.substation_pv has row-level security, which a view over dbt_prod would not keep';
  END IF;
  SELECT string_agg(t.tgname, ', ') INTO blocker FROM pg_trigger t WHERE t.tgrelid = 'canonical.substation_pv'::regclass AND NOT t.tgisinternal;
  IF blocker IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_070: canonical.substation_pv has the trigger(s) %: something writes through it', blocker;
  END IF;
  SELECT string_agg(DISTINCT w.ev_class::regclass::text, ', ') INTO blocker
    FROM pg_depend d JOIN pg_rewrite w ON w.oid = d.objid AND d.classid = 'pg_rewrite'::regclass
   WHERE d.refclassid = 'pg_class'::regclass AND d.refobjid = 'canonical.substation_pv'::regclass AND w.ev_class <> d.refobjid;
  IF blocker IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_070: % depend(s) on canonical.substation_pv: a DROP would stop on it', blocker;
  END IF;
  SELECT string_agg(conname || ' on ' || conrelid::regclass::text, ', ') INTO blocker
    FROM pg_constraint WHERE confrelid = 'canonical.substation_pv'::regclass;
  IF blocker IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_070: the foreign key(s) % reference canonical.substation_pv', blocker;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM metadata.table_catalog WHERE schema_name = 'canonical' AND table_name = 'substation_pv') THEN
    RAISE EXCEPTION 'migrate_070: canonical.substation_pv has no catalogue row in metadata.table_catalog (contract C28 holds one)';
  END IF;

  LOCK TABLE canonical.substation_pv IN SHARE ROW EXCLUSIVE MODE;   -- no other writer until the end; readers go on until the DROP

  SELECT count(*), count(DISTINCT (utility, station_id)) INTO n_rows, n_keys FROM dbt_prod.substation_pv;
  IF n_rows = 0 OR n_rows <> n_keys THEN
    RAISE EXCEPTION 'migrate_070: dbt_prod.substation_pv has % rows over % keys (expected one row per key, and some rows)', n_rows, n_keys;
  END IF;

  -- the model's rows are current: its keys are the register allocation's stations, both ways (it groups the allocation by them)
  SELECT count(*) INTO stale FROM (
    (SELECT utility, station_id FROM dbt_prod.substation_pv
     EXCEPT SELECT utility, station_id FROM canonical.mesh_substation_allocation)
    UNION ALL
    (SELECT utility, station_id FROM canonical.mesh_substation_allocation
     EXCEPT SELECT utility, station_id FROM dbt_prod.substation_pv)) d;
  IF stale <> 0 THEN
    RAISE EXCEPTION 'migrate_070: dbt_prod.substation_pv and the register allocation differ in % key(s): the build is older than the allocation; trigger the DAG pgdt_dbt, then apply', stale;
  END IF;

  -- the row count before any write, for the closing assertions (local to this transaction)
  SELECT count(*) INTO n_stored FROM canonical.substation_pv;
  PERFORM set_config('pgdt.migrate_070_rows_before', n_stored::text, true);

  -- the bound on the difference: none. The same keys both ways, the same rows both ways on all six columns, by value and as text, the same number of rows.
  SELECT count(*) INTO only_one_side FROM (
    (SELECT utility, station_id FROM dbt_prod.substation_pv
     EXCEPT SELECT utility, station_id FROM canonical.substation_pv)
    UNION ALL
    (SELECT utility, station_id FROM canonical.substation_pv
     EXCEPT SELECT utility, station_id FROM dbt_prod.substation_pv)) k;
  IF only_one_side <> 0 THEN
    RAISE EXCEPTION 'migrate_070: % key(s) are in one of dbt_prod.substation_pv and canonical.substation_pv only: the difference must be zero; measure it again', only_one_side;
  END IF;
  SELECT count(*) INTO rows_differ FROM (
    (SELECT utility, station_id, pv_res_kw, pv_com_kw, pv_total_kw, n_com_mesh FROM dbt_prod.substation_pv
     EXCEPT SELECT utility, station_id, pv_res_kw, pv_com_kw, pv_total_kw, n_com_mesh FROM canonical.substation_pv)
    UNION ALL
    (SELECT utility, station_id, pv_res_kw, pv_com_kw, pv_total_kw, n_com_mesh FROM canonical.substation_pv
     EXCEPT SELECT utility, station_id, pv_res_kw, pv_com_kw, pv_total_kw, n_com_mesh FROM dbt_prod.substation_pv)) d;
  IF rows_differ <> 0 THEN
    RAISE EXCEPTION 'migrate_070: % row(s) differ between dbt_prod.substation_pv and canonical.substation_pv in a column: the difference must be zero; measure it again', rows_differ;
  END IF;
  SELECT count(*) INTO text_differ FROM (
    (SELECT utility, station_id, pv_res_kw::text, pv_com_kw::text, pv_total_kw::text, n_com_mesh::text FROM dbt_prod.substation_pv
     EXCEPT SELECT utility, station_id, pv_res_kw::text, pv_com_kw::text, pv_total_kw::text, n_com_mesh::text FROM canonical.substation_pv)
    UNION ALL
    (SELECT utility, station_id, pv_res_kw::text, pv_com_kw::text, pv_total_kw::text, n_com_mesh::text FROM canonical.substation_pv
     EXCEPT SELECT utility, station_id, pv_res_kw::text, pv_com_kw::text, pv_total_kw::text, n_com_mesh::text FROM dbt_prod.substation_pv)) t;
  IF text_differ <> 0 THEN
    RAISE EXCEPTION 'migrate_070: % row(s) of dbt_prod.substation_pv and canonical.substation_pv are equal in number but written differently (the scale of a value): the difference must be zero; measure it again', text_differ;
  END IF;
  IF n_stored <> n_rows THEN
    RAISE EXCEPTION 'migrate_070: canonical.substation_pv holds % rows and dbt_prod.substation_pv % over the same keys: a duplicate in the table; measure it again', n_stored, n_rows;
  END IF;

  -- who may read it today: kept as it is, by role, after the swap
  SELECT coalesce(array_agg(DISTINCT a.grantee::regrole::text), ARRAY[]::text[]) INTO readers
    FROM pg_class c, aclexplode(c.relacl) a
   WHERE c.oid = 'canonical.substation_pv'::regclass AND a.grantee <> c.relowner AND a.privilege_type = 'SELECT' AND a.grantee <> 0;

  -- the swap
  DROP TABLE canonical.substation_pv;
  CREATE VIEW canonical.substation_pv AS
   SELECT utility, station_id, pv_res_kw, pv_com_kw, pv_total_kw, n_com_mesh
     FROM dbt_prod.substation_pv;
  EXECUTE format('ALTER VIEW canonical.substation_pv OWNER TO %I', owner_);

  COMMENT ON VIEW canonical.substation_pv IS
    'Certified PV capacity (kW) behind each distribution substation: the 1 km mesh PV (residential dasymetric and commercial geocoded) rolled up to the substations through the register allocation, rounded to 0.1 kW; the engine''s PV input. One row per utility and station_id. A view over dbt_prod.substation_pv, the dbt model substation_pv (dbt/models/substation_pv.sql) as the prod target builds it, which a manual run of the Airflow DAG pgdt_dbt does. Public data only. migrate_070.';
  REVOKE ALL ON canonical.substation_pv FROM PUBLIC;

  -- canonical's default privileges may give a role writes, or a read, on every new relation: no one but the owner keeps a write on the view, and the
  -- readers are exactly the table's
  SELECT coalesce(array_agg(DISTINCT a.grantee::regrole::text), ARRAY[]::text[]) INTO writers
    FROM pg_class c, aclexplode(c.relacl) a
   WHERE c.oid = 'canonical.substation_pv'::regclass AND a.grantee <> c.relowner AND a.grantee <> 0
     AND a.privilege_type IN ('INSERT', 'UPDATE', 'DELETE', 'TRUNCATE', 'REFERENCES', 'TRIGGER');
  FOREACH r IN ARRAY writers LOOP
    EXECUTE format('REVOKE INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER ON canonical.substation_pv FROM %I', r);
  END LOOP;
  SELECT coalesce(array_agg(DISTINCT a.grantee::regrole::text), ARRAY[]::text[]) INTO extra
    FROM pg_class c, aclexplode(c.relacl) a
   WHERE c.oid = 'canonical.substation_pv'::regclass AND a.grantee <> c.relowner AND a.grantee <> 0 AND a.privilege_type = 'SELECT'
     AND NOT (a.grantee::regrole::text = ANY (readers));
  FOREACH r IN ARRAY extra LOOP
    EXECUTE format('REVOKE SELECT ON canonical.substation_pv FROM %I', r);
  END LOOP;
  FOREACH r IN ARRAY readers LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
      EXECUTE format('GRANT SELECT ON canonical.substation_pv TO %I', r);
    END IF;
  END LOOP;

  INSERT INTO canonical.correction_log (actor, target, action, reason) VALUES
    ('migrate_070', 'canonical.substation_pv',
     format('replaced the hand-built table by a view over dbt_prod.substation_pv; %s row(s), none different, by value or as text', n_rows),
     'one writer per relation: the dbt model substation_pv is the definition (decision 0049); the hand-run builder dt/foundation/build_substation_pv.py and the strangler proof that compared the two are retired');

  UPDATE metadata.table_catalog
     SET description = 'Certified PV capacity behind each distribution substation, in kW, the engine''s PV input: a view over the dbt model substation_pv as the prod target builds it, rebuilt by a manual Airflow run after a load of the register allocation or the PV meshes. Public data only',
         source = 'migrate_070'
   WHERE schema_name = 'canonical' AND table_name = 'substation_pv';
END $$;

-- 2. the assertions, on every run
DO $$
DECLARE
  typed constant text := 'utility text, station_id text, pv_res_kw numeric, pv_com_kw numeric, pv_total_kw numeric, n_com_mesh bigint';
  v record;
  bad text;
  cols text;
  prod_cols text;
  r text;
  seen boolean;
  rows_before text;
  n_now bigint;
  n_keys bigint;
BEGIN
  SELECT c.relkind, c.reloptions, ro.rolsuper, c.relowner INTO v
    FROM pg_class c JOIN pg_roles ro ON ro.oid = c.relowner WHERE c.oid = 'canonical.substation_pv'::regclass;
  IF v.relkind <> 'v' THEN
    RAISE EXCEPTION 'migrate_070: canonical.substation_pv is not a view (relkind %)', v.relkind;
  END IF;
  IF NOT v.rolsuper THEN
    RAISE EXCEPTION 'migrate_070: canonical.substation_pv is not owned by a superuser, so its readers could not read dbt_prod through it';
  END IF;
  IF v.reloptions IS NOT NULL AND EXISTS (SELECT 1 FROM unnest(v.reloptions) o WHERE o ILIKE 'security_invoker=%' AND o NOT ILIKE 'security_invoker=false') THEN
    RAISE EXCEPTION 'migrate_070: canonical.substation_pv is a security_invoker view: its readers would need a grant on dbt_prod';
  END IF;

  -- it reads dbt_prod.substation_pv and nothing else; the model is dbt's materialized view
  SELECT string_agg(DISTINCT d.refobjid::regclass::text, ', ') INTO bad
    FROM pg_rewrite w JOIN pg_depend d ON d.objid = w.oid AND d.classid = 'pg_rewrite'::regclass AND d.refclassid = 'pg_class'::regclass
   WHERE w.ev_class = 'canonical.substation_pv'::regclass AND d.refobjid <> w.ev_class;
  IF bad IS DISTINCT FROM 'dbt_prod.substation_pv' THEN
    RAISE EXCEPTION 'migrate_070: canonical.substation_pv reads % (expected dbt_prod.substation_pv alone)', coalesce(bad, 'nothing');
  END IF;
  IF (SELECT relkind FROM pg_class WHERE oid = 'dbt_prod.substation_pv'::regclass) <> 'm' THEN
    RAISE EXCEPTION 'migrate_070: dbt_prod.substation_pv is not a materialized view';
  END IF;
  IF (SELECT relowner::regrole::name FROM pg_class WHERE oid = 'dbt_prod.substation_pv'::regclass) <> 'dbt_runner' THEN
    RAISE EXCEPTION 'migrate_070: dbt_prod.substation_pv is not owned by dbt_runner';
  END IF;

  -- the builder's six columns, in order, with their types, on the view and on the model
  SELECT string_agg(a.attname || ' ' || format_type(a.atttypid, a.atttypmod), ', ' ORDER BY a.attnum) INTO cols
    FROM pg_attribute a WHERE a.attrelid = 'canonical.substation_pv'::regclass AND a.attnum > 0 AND NOT a.attisdropped;
  SELECT string_agg(a.attname || ' ' || format_type(a.atttypid, a.atttypmod), ', ' ORDER BY a.attnum) INTO prod_cols
    FROM pg_attribute a WHERE a.attrelid = 'dbt_prod.substation_pv'::regclass AND a.attnum > 0 AND NOT a.attisdropped;
  IF cols IS DISTINCT FROM typed THEN
    RAISE EXCEPTION 'migrate_070: canonical.substation_pv has the columns (%), expected the builder''s (%)', cols, typed;
  END IF;
  IF prod_cols IS DISTINCT FROM typed THEN
    RAISE EXCEPTION 'migrate_070: the view (%) and dbt_prod.substation_pv (%) differ in their columns or types', cols, prod_cols;
  END IF;

  -- no write held by anyone but the owner, nothing for PUBLIC; dbt_prod and its relation stay closed
  SELECT string_agg(DISTINCT CASE WHEN a.grantee = 0 THEN 'PUBLIC' ELSE a.grantee::regrole::text END || ':' || a.privilege_type, ' ') INTO bad
    FROM pg_class c, aclexplode(c.relacl) a
   WHERE c.oid = 'canonical.substation_pv'::regclass AND a.grantee <> c.relowner
     AND (a.grantee = 0 OR a.privilege_type IN ('INSERT', 'UPDATE', 'DELETE', 'TRUNCATE', 'REFERENCES', 'TRIGGER'));
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_070: canonical.substation_pv grants more than SELECT, or anything to PUBLIC: %', bad;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_class c, aclexplode(c.relacl) a WHERE c.oid = 'dbt_prod.substation_pv'::regclass AND a.grantee = 0) THEN
    RAISE EXCEPTION 'migrate_070: PUBLIC holds a privilege on dbt_prod.substation_pv';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_namespace n, aclexplode(n.nspacl) a WHERE n.nspname = 'dbt_prod' AND a.grantee <> n.nspowner) THEN
    RAISE EXCEPTION 'migrate_070: a role other than dbt_runner holds a privilege on the schema dbt_prod';
  END IF;

  -- the grant of migrate_030 survives the swap: dbt_runner holds SELECT on the name it has declared (C43)
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dbt_runner') AND NOT has_table_privilege('dbt_runner', 'canonical.substation_pv', 'SELECT') THEN
    RAISE EXCEPTION 'migrate_070: dbt_runner cannot read canonical.substation_pv (the grant of migrate_030)';
  END IF;

  -- readable, not only granted: every role that holds SELECT and could read before (USAGE on canonical) reads a row as itself, where the owner sees one
  IF EXISTS (SELECT 1 FROM canonical.substation_pv) THEN
    FOR r IN SELECT DISTINCT a.grantee::regrole::text FROM pg_class c, aclexplode(c.relacl) a
              WHERE c.oid = 'canonical.substation_pv'::regclass AND a.grantee <> c.relowner AND a.grantee <> 0 AND a.privilege_type = 'SELECT'
                AND has_schema_privilege(a.grantee, 'canonical', 'USAGE') LOOP
      EXECUTE format('SET LOCAL ROLE %I', r);
      EXECUTE 'SELECT EXISTS (SELECT 1 FROM canonical.substation_pv)' INTO seen;
      RESET ROLE;
      IF NOT seen THEN
        RAISE EXCEPTION 'migrate_070: % holds SELECT on canonical.substation_pv but reads no row of it', r;
      END IF;
    END LOOP;
  END IF;

  -- dbt_runner builds the rows and nothing more: not the view's owner nor a member of it, no CREATE in canonical
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dbt_runner') THEN
    IF pg_has_role('dbt_runner', v.relowner, 'USAGE') THEN
      RAISE EXCEPTION 'migrate_070: dbt_runner owns canonical.substation_pv or is a member of its owner';
    END IF;
    IF has_schema_privilege('dbt_runner', 'canonical', 'CREATE') THEN
      RAISE EXCEPTION 'migrate_070: dbt_runner can create objects in canonical';
    END IF;
  END IF;

  -- one row per key, some rows; on the run that swapped, the row count as before
  SELECT count(*), count(DISTINCT (utility, station_id)) INTO n_now, n_keys FROM canonical.substation_pv;
  IF n_now = 0 OR n_now <> n_keys THEN
    RAISE EXCEPTION 'migrate_070: canonical.substation_pv holds % rows over % keys (expected one row per key, and some rows): trigger the DAG pgdt_dbt', n_now, n_keys;
  END IF;
  rows_before := current_setting('pgdt.migrate_070_rows_before', true);
  IF rows_before IS NOT NULL AND rows_before <> '' AND n_now <> rows_before::bigint THEN
    RAISE EXCEPTION 'migrate_070: canonical.substation_pv holds % rows; before the swap it held %', n_now, rows_before;
  END IF;

  IF NOT EXISTS (SELECT 1 FROM canonical.correction_log WHERE actor = 'migrate_070' AND target = 'canonical.substation_pv') THEN
    RAISE EXCEPTION 'migrate_070: canonical.correction_log has no line for migrate_070';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM metadata.table_catalog WHERE schema_name = 'canonical' AND table_name = 'substation_pv' AND source = 'migrate_070') THEN
    RAISE EXCEPTION 'migrate_070: the catalogue row of canonical.substation_pv does not name migrate_070';
  END IF;
END $$;
