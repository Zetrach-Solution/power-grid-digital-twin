-- migrate_064: canonical.substation_mesh becomes a view over the prod target's build of the dbt model substation_mesh, dbt_prod.substation_mesh (2026-11-28)
--
-- Why. Convergence lane A, one writer per relation. The rows had two writers: the hand-run dt/foundation/build_mesh_foundation.py (DROP and CREATE of the
-- table, then a copy of every row) and the dbt model dbt/models/substation_mesh.sql, built into dbt_prod by the Airflow DAG pgdt_dbt alone (migrate_061);
-- migrate_059 already copied the model's 25 TEPCO rows the table lacked into it. One definition is enough (decision 0049: dbt defines a dataset). This file
-- keeps the readers' name, its four columns in the same order with the same types, and its grants, and points the name at the model: the builder, its unit
-- test, and the strangler proof that compared the two, are retired in the same pull request. The builder writes this table alone (its correction_log line
-- aside): the mesh allocation has its own owner, dt/foundation/build_mesh_allocation_v2.py. The readers, all read only: dbt_runner's SELECT of migrate_049
-- (the source declaration C43 needs; no model reads it) and the strangler proof this pull request retires. Nothing that feeds the engine, a published
-- figure or the map reads it.
--
-- What it does, in one transaction:
--   * preconditions: dbt_prod exists and is owned by dbt_runner (migrate_061); migrate_059 is in the ledger; dbt_prod.substation_mesh exists as dbt builds it
--     (a materialized view owned by dbt_runner, populated, with the four text columns pinned below, one row per key); canonical.substation_mesh is still the
--     builder's table (the same four columns and types), owned by a superuser, with no row-level security, no trigger, no view over it and no foreign key to
--     it, and with its catalogue row; the model's keys are the register's distribution substations with coordinates, both ways (a build older than the
--     register stops the file); and the two relations hold the same rows: no key in one only, no row in one only on all four columns, the same row count.
--     The difference must be zero rows: the Lead counts it read only on pgdt-db before applying, and any difference, of any size, refuses. A failed
--     precondition stops the file and changes nothing.
--   * the swap: DROP TABLE canonical.substation_mesh (RESTRICT: a relation that depends on it stops the file); CREATE VIEW canonical.substation_mesh AS the
--     four columns of dbt_prod.substation_mesh; the owner is the table's owner, a superuser, so the view reads dbt_prod without any grant on it and dbt_prod
--     stays closed to every other role (migrate_061); PUBLIC revoked, every write a default privilege of canonical gave the new relation revoked, and SELECT
--     granted again to exactly the roles that held it; one canonical.correction_log line; the catalogue row says so (source migrate_064).
--
-- Who rebuilds. Airflow: a manual run of the DAG pgdt_dbt builds the whole project, this model among it, as dbt_runner. A scheduled run (every 15 minutes) selects
-- only what reads the flow input, which this model does not (it reads the register alone), so after a write to the register (lab_data.substation_master) the
-- DAG is triggered by hand (RUNBOOK.md). dbt keeps the relation across builds (a refresh, never a replace: materialized_view with full_refresh false), so this
-- view survives every build; a replace would end in DROP ... CASCADE and take the view with it. A refresh holds ACCESS EXCLUSIVE on dbt_prod.substation_mesh
-- while it runs, so a reader of canonical.substation_mesh waits for it.
--
-- The firewall is unchanged: the model reads the register's coordinates (lab_data.substation_master), as the builder did. This file reads the two relations it
-- compares, the register's keys, the migration ledger and the catalogue: nothing of the answer key or the held data.
--
-- Lock. The table is locked in SHARE ROW EXCLUSIVE mode before it is compared (no other writer; readers go on until the DROP), and the first read of the model
-- holds ACCESS SHARE to the end, so no dbt refresh can interleave; lock_timeout makes the file fail, not queue, if either is busy. Apply it when no dbt run is in
-- progress.
--
-- Order. Needs 049 (dbt_runner reads the table), 059 (the 25 rows), 061 (the schema) and one prod build of the model as a materialized view: merge the pull
-- request that carries this file, let the Airflow clone take the merged DAG and dbt project, trigger pgdt_dbt by hand once (dbt replaces the table it built
-- before by the materialized view; nothing depends on it yet), count the difference read only, then apply this file. Refuses to run on any server but
-- pgdt-db (the same pin as 030 to 063). Idempotent: a second run finds the view over dbt_prod.substation_mesh, skips the swap and still runs the assertions.
-- Ends with assertions: the view, its owner a superuser, reading dbt_prod.substation_mesh and nothing else, the four columns in order with the pinned types on
-- both relations, not a security_invoker view, no write held by anyone, nothing for PUBLIC on the view, on dbt_prod.substation_mesh or on dbt_prod, every role
-- that holds SELECT and has USAGE on canonical reads a row as itself, dbt_runner among them (migrate_049) and neither owner nor member of the owner nor able to
-- create in canonical, one row per register station with coordinates and nothing else, on the run that swapped the row count unchanged, the correction_log
-- line and the catalogue row.
--
-- No transaction control in this file, so governance/migration_engine_reads.py can rehearse it inside a rolled-back transaction, and db/apply_migrations.py runs it in one
-- transaction with its ledger row (db/migration_txn.py).
-- Reversal: db/rollback/064_substation_mesh_from_dbt_prod_before.sql (the builder's table again, filled from dbt_prod.substation_mesh, with its key and the
--           readers' grants, a correction_log line, the catalogue row, the ledger row), run BEFORE the code of this pull request is reverted: reverted code
--           builds the model as a table, and that replace would drop this view.

-- 0. the refusal: only the development server
DO $$
DECLARE
  got text;
BEGIN
  SELECT system_identifier::text INTO got FROM pg_control_system();
  IF got IS DISTINCT FROM '7652183840304943142' THEN
    RAISE EXCEPTION 'migrate_064 refuses to run: this server''s system_identifier is % and pgdt-db''s is 7652183840304943142.', got;
  END IF;
END $$;

SET LOCAL lock_timeout = '10s';

-- 1. the preconditions and the swap. A second run finds the view over dbt_prod and goes straight to the assertions.
DO $$
DECLARE
  -- the builder's columns of canonical.substation_mesh, in order, with their types: the readers' shape, kept by the view
  typed constant text := 'utility text, station_id text, mesh_1km text, mesh_500m text';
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
  readers text[];
  writers text[];
  r text;
BEGIN
  SELECT ro.rolname INTO owner_ FROM pg_namespace n JOIN pg_roles ro ON ro.oid = n.nspowner WHERE n.nspname = 'dbt_prod';
  IF owner_ IS DISTINCT FROM 'dbt_runner' THEN
    RAISE EXCEPTION 'migrate_064: dbt_prod is owned by % (expected dbt_runner): apply migrate_061 first', coalesce(owner_, 'nobody: it does not exist');
  END IF;
  IF NOT EXISTS (SELECT 1 FROM metadata.schema_migrations WHERE version = '059') THEN
    RAISE EXCEPTION 'migrate_064: migrate_059 is not in the ledger: apply it first (the 25 TEPCO rows the table lacked)';
  END IF;
  IF to_regclass('dbt_prod.substation_mesh') IS NULL THEN
    RAISE EXCEPTION 'migrate_064: dbt_prod.substation_mesh does not exist: trigger the DAG pgdt_dbt by hand once after the pull request of this file merged, then apply';
  END IF;
  SELECT c.relkind, c.relowner::regrole::name INTO prod_kind, owner_ FROM pg_class c WHERE c.oid = 'dbt_prod.substation_mesh'::regclass;
  IF prod_kind <> 'm' THEN
    RAISE EXCEPTION 'migrate_064: dbt_prod.substation_mesh is not a materialized view (relkind %): it was built by code older than this file''s; run the DAG pgdt_dbt at the merged head', prod_kind;
  END IF;
  IF owner_ <> 'dbt_runner' THEN
    RAISE EXCEPTION 'migrate_064: dbt_prod.substation_mesh is owned by %, not by dbt_runner, so dbt could not refresh it', owner_;
  END IF;
  IF NOT (SELECT relispopulated FROM pg_class WHERE oid = 'dbt_prod.substation_mesh'::regclass) THEN
    RAISE EXCEPTION 'migrate_064: dbt_prod.substation_mesh is not populated';
  END IF;
  PERFORM 1 FROM dbt_prod.substation_mesh LIMIT 1;              -- holds ACCESS SHARE to the end: no dbt refresh can start before the swap is done

  SELECT string_agg(a.attname || ' ' || format_type(a.atttypid, a.atttypmod), ', ' ORDER BY a.attnum) INTO prod_cols
    FROM pg_attribute a WHERE a.attrelid = 'dbt_prod.substation_mesh'::regclass AND a.attnum > 0 AND NOT a.attisdropped;
  IF prod_cols IS DISTINCT FROM typed THEN
    RAISE EXCEPTION 'migrate_064: dbt_prod.substation_mesh has the columns (%), expected the builder''s (%)', prod_cols, typed;
  END IF;

  IF to_regclass('canonical.substation_mesh') IS NULL THEN
    RAISE EXCEPTION 'migrate_064: canonical.substation_mesh does not exist';
  END IF;
  SELECT c.relkind INTO kind FROM pg_class c WHERE c.oid = 'canonical.substation_mesh'::regclass;
  IF kind = 'v' THEN
    SELECT string_agg(DISTINCT d.refobjid::regclass::text, ', ') INTO reads
      FROM pg_rewrite w JOIN pg_depend d ON d.objid = w.oid AND d.classid = 'pg_rewrite'::regclass AND d.refclassid = 'pg_class'::regclass
     WHERE w.ev_class = 'canonical.substation_mesh'::regclass AND d.refobjid <> w.ev_class;
    IF reads = 'dbt_prod.substation_mesh' THEN
      RAISE NOTICE 'migrate_064: canonical.substation_mesh is already the view over dbt_prod.substation_mesh';
      RETURN;
    END IF;
    RAISE EXCEPTION 'migrate_064: canonical.substation_mesh is a view over % (expected the builder''s table, or this file''s view over dbt_prod.substation_mesh)', coalesce(reads, 'nothing');
  END IF;
  IF kind IS DISTINCT FROM 'r' THEN
    RAISE EXCEPTION 'migrate_064: canonical.substation_mesh is neither the builder''s table nor the view of this file (relkind %)', kind;
  END IF;

  SELECT ro.rolsuper, c.relowner::regrole::name INTO owner_super, owner_
    FROM pg_class c JOIN pg_roles ro ON ro.oid = c.relowner WHERE c.oid = 'canonical.substation_mesh'::regclass;
  IF NOT owner_super THEN
    RAISE EXCEPTION 'migrate_064: canonical.substation_mesh is owned by %, which is not a superuser; the view would need a grant on dbt_prod', owner_;
  END IF;
  SELECT string_agg(a.attname || ' ' || format_type(a.atttypid, a.atttypmod), ', ' ORDER BY a.attnum) INTO stored_cols
    FROM pg_attribute a WHERE a.attrelid = 'canonical.substation_mesh'::regclass AND a.attnum > 0 AND NOT a.attisdropped;
  IF stored_cols IS DISTINCT FROM typed THEN
    RAISE EXCEPTION 'migrate_064: the columns differ: canonical.substation_mesh has (%), the builder created (%)', stored_cols, typed;
  END IF;

  -- what a view cannot carry over, and what DROP would take with it: refused, not dropped
  IF (SELECT relrowsecurity FROM pg_class WHERE oid = 'canonical.substation_mesh'::regclass) THEN
    RAISE EXCEPTION 'migrate_064: canonical.substation_mesh has row-level security, which a view over dbt_prod would not keep';
  END IF;
  SELECT string_agg(t.tgname, ', ') INTO blocker FROM pg_trigger t WHERE t.tgrelid = 'canonical.substation_mesh'::regclass AND NOT t.tgisinternal;
  IF blocker IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_064: canonical.substation_mesh has the trigger(s) %: something writes through it', blocker;
  END IF;
  SELECT string_agg(DISTINCT w.ev_class::regclass::text, ', ') INTO blocker
    FROM pg_depend d JOIN pg_rewrite w ON w.oid = d.objid AND d.classid = 'pg_rewrite'::regclass
   WHERE d.refclassid = 'pg_class'::regclass AND d.refobjid = 'canonical.substation_mesh'::regclass AND w.ev_class <> d.refobjid;
  IF blocker IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_064: % depend(s) on canonical.substation_mesh: a DROP would stop on it', blocker;
  END IF;
  SELECT string_agg(conname || ' on ' || conrelid::regclass::text, ', ') INTO blocker
    FROM pg_constraint WHERE confrelid = 'canonical.substation_mesh'::regclass;
  IF blocker IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_064: the foreign key(s) % reference canonical.substation_mesh', blocker;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM metadata.table_catalog WHERE schema_name = 'canonical' AND table_name = 'substation_mesh') THEN
    RAISE EXCEPTION 'migrate_064: canonical.substation_mesh has no catalogue row in metadata.table_catalog (contract C28 holds one)';
  END IF;

  LOCK TABLE canonical.substation_mesh IN SHARE ROW EXCLUSIVE MODE;   -- no other writer until the end; readers go on until the DROP

  SELECT count(*), count(DISTINCT (utility, station_id)) INTO n_rows, n_keys FROM dbt_prod.substation_mesh;
  IF n_rows = 0 OR n_rows <> n_keys THEN
    RAISE EXCEPTION 'migrate_064: dbt_prod.substation_mesh has % rows over % keys (expected one row per key, and some rows)', n_rows, n_keys;
  END IF;

  -- the model's rows are current: its keys are the register's distribution substations with coordinates, both ways
  SELECT count(*) INTO stale FROM (
    (SELECT utility, station_id FROM dbt_prod.substation_mesh
     EXCEPT SELECT utility, station_id FROM lab_data.substation_master WHERE node_type = 'haihen' AND lon IS NOT NULL)
    UNION ALL
    (SELECT utility, station_id FROM lab_data.substation_master WHERE node_type = 'haihen' AND lon IS NOT NULL
     EXCEPT SELECT utility, station_id FROM dbt_prod.substation_mesh)) d;
  IF stale <> 0 THEN
    RAISE EXCEPTION 'migrate_064: dbt_prod.substation_mesh and the register differ in % key(s): the build is older than the register; trigger the DAG pgdt_dbt, then apply', stale;
  END IF;

  -- the row count before any write, for the closing assertions (local to this transaction)
  SELECT count(*) INTO n_stored FROM canonical.substation_mesh;
  PERFORM set_config('pgdt.migrate_064_rows_before', n_stored::text, true);

  -- the bound on the difference: none. The same keys both ways, the same rows both ways on all four columns, the same number of rows.
  SELECT count(*) INTO only_one_side FROM (
    (SELECT utility, station_id FROM dbt_prod.substation_mesh
     EXCEPT SELECT utility, station_id FROM canonical.substation_mesh)
    UNION ALL
    (SELECT utility, station_id FROM canonical.substation_mesh
     EXCEPT SELECT utility, station_id FROM dbt_prod.substation_mesh)) k;
  IF only_one_side <> 0 THEN
    RAISE EXCEPTION 'migrate_064: % key(s) are in one of dbt_prod.substation_mesh and canonical.substation_mesh only: the difference must be zero; measure it again', only_one_side;
  END IF;
  SELECT count(*) INTO rows_differ FROM (
    (SELECT utility, station_id, mesh_1km, mesh_500m FROM dbt_prod.substation_mesh
     EXCEPT SELECT utility, station_id, mesh_1km, mesh_500m FROM canonical.substation_mesh)
    UNION ALL
    (SELECT utility, station_id, mesh_1km, mesh_500m FROM canonical.substation_mesh
     EXCEPT SELECT utility, station_id, mesh_1km, mesh_500m FROM dbt_prod.substation_mesh)) d;
  IF rows_differ <> 0 THEN
    RAISE EXCEPTION 'migrate_064: % row(s) differ between dbt_prod.substation_mesh and canonical.substation_mesh in a mesh code: the difference must be zero; measure it again', rows_differ;
  END IF;
  IF n_stored <> n_rows THEN
    RAISE EXCEPTION 'migrate_064: canonical.substation_mesh holds % rows and dbt_prod.substation_mesh % over the same keys: a duplicate in the table; measure it again', n_stored, n_rows;
  END IF;

  -- who may read it today: kept as it is, by role, after the swap
  SELECT coalesce(array_agg(DISTINCT a.grantee::regrole::text), ARRAY[]::text[]) INTO readers
    FROM pg_class c, aclexplode(c.relacl) a
   WHERE c.oid = 'canonical.substation_mesh'::regclass AND a.grantee <> c.relowner AND a.privilege_type = 'SELECT' AND a.grantee <> 0;

  DROP TABLE canonical.substation_mesh;
  CREATE VIEW canonical.substation_mesh AS
   SELECT utility, station_id, mesh_1km, mesh_500m
     FROM dbt_prod.substation_mesh;
  EXECUTE format('ALTER VIEW canonical.substation_mesh OWNER TO %I', owner_);

  COMMENT ON VIEW canonical.substation_mesh IS
    'Each distribution substation''s JIS regional mesh code: mesh_1km (third order, 8 digits) and mesh_500m (quarter, 9 digits), a deterministic function of its latitude and longitude in the register (node_type haihen, with coordinates). A view over dbt_prod.substation_mesh, the dbt model substation_mesh (dbt/models/substation_mesh.sql) as the prod target builds it, which a manual run of the Airflow DAG pgdt_dbt does. Computed from the register alone (no answer key, no held device). migrate_064.';
  REVOKE ALL ON canonical.substation_mesh FROM PUBLIC;

  -- canonical's default privileges may give a role writes on every new relation: no one but the owner keeps a write on the view
  SELECT coalesce(array_agg(DISTINCT a.grantee::regrole::text), ARRAY[]::text[]) INTO writers
    FROM pg_class c, aclexplode(c.relacl) a
   WHERE c.oid = 'canonical.substation_mesh'::regclass AND a.grantee <> c.relowner AND a.grantee <> 0
     AND a.privilege_type IN ('INSERT', 'UPDATE', 'DELETE', 'TRUNCATE', 'REFERENCES', 'TRIGGER');
  FOREACH r IN ARRAY writers LOOP
    EXECUTE format('REVOKE INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER ON canonical.substation_mesh FROM %I', r);
  END LOOP;
  FOREACH r IN ARRAY readers LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
      EXECUTE format('GRANT SELECT ON canonical.substation_mesh TO %I', r);
    END IF;
  END LOOP;

  INSERT INTO canonical.correction_log (actor, target, action, reason) VALUES
    ('migrate_064', 'canonical.substation_mesh',
     format('replaced the hand-built table by a view over dbt_prod.substation_mesh; %s row(s), none different', n_rows),
     'one writer per relation: the dbt model substation_mesh is the definition (decision 0049); the hand-run builder dt/foundation/build_mesh_foundation.py and the strangler proof that compared the two are retired');

  UPDATE metadata.table_catalog
     SET description = 'Each distribution substation''s JIS regional mesh code, 1 km and 500 m, from its coordinates in the register: a view over the dbt model substation_mesh as the prod target builds it, rebuilt by a manual Airflow run after a write to the register. No answer key',
         source = 'migrate_064'
   WHERE schema_name = 'canonical' AND table_name = 'substation_mesh';
END $$;

-- 2. the assertions, on every run
DO $$
DECLARE
  typed constant text := 'utility text, station_id text, mesh_1km text, mesh_500m text';
  v record;
  bad text;
  cols text;
  prod_cols text;
  r text;
  seen boolean;
  rows_before text;
  n_now bigint;
  n_register bigint;
  extra bigint;
BEGIN
  SELECT c.relkind, c.reloptions, ro.rolsuper, c.relowner INTO v
    FROM pg_class c JOIN pg_roles ro ON ro.oid = c.relowner WHERE c.oid = 'canonical.substation_mesh'::regclass;
  IF v.relkind <> 'v' THEN
    RAISE EXCEPTION 'migrate_064: canonical.substation_mesh is not a view (relkind %)', v.relkind;
  END IF;
  IF NOT v.rolsuper THEN
    RAISE EXCEPTION 'migrate_064: canonical.substation_mesh is not owned by a superuser, so its readers could not read dbt_prod through it';
  END IF;
  IF v.reloptions IS NOT NULL AND EXISTS (SELECT 1 FROM unnest(v.reloptions) o WHERE o ILIKE 'security_invoker=%' AND o NOT ILIKE 'security_invoker=false') THEN
    RAISE EXCEPTION 'migrate_064: canonical.substation_mesh is a security_invoker view: its readers would need a grant on dbt_prod';
  END IF;

  -- it reads dbt_prod.substation_mesh and nothing else
  SELECT string_agg(DISTINCT d.refobjid::regclass::text, ', ') INTO bad
    FROM pg_rewrite w JOIN pg_depend d ON d.objid = w.oid AND d.classid = 'pg_rewrite'::regclass AND d.refclassid = 'pg_class'::regclass
   WHERE w.ev_class = 'canonical.substation_mesh'::regclass AND d.refobjid <> w.ev_class;
  IF bad IS DISTINCT FROM 'dbt_prod.substation_mesh' THEN
    RAISE EXCEPTION 'migrate_064: canonical.substation_mesh reads % (expected dbt_prod.substation_mesh alone)', coalesce(bad, 'nothing');
  END IF;
  IF (SELECT relkind FROM pg_class WHERE oid = 'dbt_prod.substation_mesh'::regclass) <> 'm' THEN
    RAISE EXCEPTION 'migrate_064: dbt_prod.substation_mesh is not a materialized view';
  END IF;
  IF (SELECT relowner::regrole::name FROM pg_class WHERE oid = 'dbt_prod.substation_mesh'::regclass) <> 'dbt_runner' THEN
    RAISE EXCEPTION 'migrate_064: dbt_prod.substation_mesh is not owned by dbt_runner';
  END IF;

  -- the builder's four columns, in order, with their types, on the view and on the model
  SELECT string_agg(a.attname || ' ' || format_type(a.atttypid, a.atttypmod), ', ' ORDER BY a.attnum) INTO cols
    FROM pg_attribute a WHERE a.attrelid = 'canonical.substation_mesh'::regclass AND a.attnum > 0 AND NOT a.attisdropped;
  SELECT string_agg(a.attname || ' ' || format_type(a.atttypid, a.atttypmod), ', ' ORDER BY a.attnum) INTO prod_cols
    FROM pg_attribute a WHERE a.attrelid = 'dbt_prod.substation_mesh'::regclass AND a.attnum > 0 AND NOT a.attisdropped;
  IF cols IS DISTINCT FROM typed THEN
    RAISE EXCEPTION 'migrate_064: canonical.substation_mesh has the columns (%), expected the builder''s (%)', cols, typed;
  END IF;
  IF prod_cols IS DISTINCT FROM typed THEN
    RAISE EXCEPTION 'migrate_064: the view (%) and dbt_prod.substation_mesh (%) differ in their columns or types', cols, prod_cols;
  END IF;

  -- no write held by anyone but the owner, nothing for PUBLIC; dbt_prod and its relation stay closed
  SELECT string_agg(DISTINCT CASE WHEN a.grantee = 0 THEN 'PUBLIC' ELSE a.grantee::regrole::text END || ':' || a.privilege_type, ' ') INTO bad
    FROM pg_class c, aclexplode(c.relacl) a
   WHERE c.oid = 'canonical.substation_mesh'::regclass AND a.grantee <> c.relowner
     AND (a.grantee = 0 OR a.privilege_type IN ('INSERT', 'UPDATE', 'DELETE', 'TRUNCATE', 'REFERENCES', 'TRIGGER'));
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_064: canonical.substation_mesh grants more than SELECT, or anything to PUBLIC: %', bad;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_class c, aclexplode(c.relacl) a WHERE c.oid = 'dbt_prod.substation_mesh'::regclass AND a.grantee = 0) THEN
    RAISE EXCEPTION 'migrate_064: PUBLIC holds a privilege on dbt_prod.substation_mesh';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_namespace n, aclexplode(n.nspacl) a WHERE n.nspname = 'dbt_prod' AND a.grantee <> n.nspowner) THEN
    RAISE EXCEPTION 'migrate_064: a role other than dbt_runner holds a privilege on the schema dbt_prod';
  END IF;

  -- the grant of migrate_049 survives the swap: dbt_runner holds SELECT on the name it has declared (C43)
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dbt_runner') AND NOT has_table_privilege('dbt_runner', 'canonical.substation_mesh', 'SELECT') THEN
    RAISE EXCEPTION 'migrate_064: dbt_runner cannot read canonical.substation_mesh (the grant of migrate_049)';
  END IF;

  -- readable, not only granted: every role that holds SELECT and could read before (USAGE on canonical) reads a row as itself, where the owner sees one
  IF EXISTS (SELECT 1 FROM canonical.substation_mesh) THEN
    FOR r IN SELECT DISTINCT a.grantee::regrole::text FROM pg_class c, aclexplode(c.relacl) a
              WHERE c.oid = 'canonical.substation_mesh'::regclass AND a.grantee <> c.relowner AND a.grantee <> 0 AND a.privilege_type = 'SELECT'
                AND has_schema_privilege(a.grantee, 'canonical', 'USAGE') LOOP
      EXECUTE format('SET LOCAL ROLE %I', r);
      EXECUTE 'SELECT EXISTS (SELECT 1 FROM canonical.substation_mesh)' INTO seen;
      RESET ROLE;
      IF NOT seen THEN
        RAISE EXCEPTION 'migrate_064: % holds SELECT on canonical.substation_mesh but reads no row of it', r;
      END IF;
    END LOOP;
  END IF;

  -- dbt_runner builds the rows and nothing more: not the view's owner nor a member of it, no CREATE in canonical
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dbt_runner') THEN
    IF pg_has_role('dbt_runner', v.relowner, 'USAGE') THEN
      RAISE EXCEPTION 'migrate_064: dbt_runner owns canonical.substation_mesh or is a member of its owner';
    END IF;
    IF has_schema_privilege('dbt_runner', 'canonical', 'CREATE') THEN
      RAISE EXCEPTION 'migrate_064: dbt_runner can create objects in canonical';
    END IF;
  END IF;

  -- one row per register station with coordinates and nothing else; on the run that swapped, the row count as before
  SELECT count(*) INTO n_now FROM canonical.substation_mesh;
  SELECT count(*) INTO n_register FROM lab_data.substation_master WHERE node_type = 'haihen' AND lon IS NOT NULL;
  SELECT count(*) INTO extra FROM canonical.substation_mesh s
   WHERE NOT EXISTS (SELECT 1 FROM lab_data.substation_master m
                      WHERE m.utility = s.utility AND m.station_id = s.station_id AND m.node_type = 'haihen' AND m.lon IS NOT NULL);
  IF n_now <> n_register OR extra <> 0 THEN
    RAISE EXCEPTION 'migrate_064: canonical.substation_mesh holds % rows, % of them not a register station with coordinates; the register has %: trigger the DAG pgdt_dbt', n_now, extra, n_register;
  END IF;
  rows_before := current_setting('pgdt.migrate_064_rows_before', true);
  IF rows_before IS NOT NULL AND rows_before <> '' AND n_now <> rows_before::bigint THEN
    RAISE EXCEPTION 'migrate_064: canonical.substation_mesh holds % rows; before the swap it held %', n_now, rows_before;
  END IF;

  IF NOT EXISTS (SELECT 1 FROM canonical.correction_log WHERE actor = 'migrate_064' AND target = 'canonical.substation_mesh') THEN
    RAISE EXCEPTION 'migrate_064: canonical.correction_log has no line for migrate_064';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM metadata.table_catalog WHERE schema_name = 'canonical' AND table_name = 'substation_mesh' AND source = 'migrate_064') THEN
    RAISE EXCEPTION 'migrate_064: the catalogue row of canonical.substation_mesh does not name migrate_064';
  END IF;
END $$;
