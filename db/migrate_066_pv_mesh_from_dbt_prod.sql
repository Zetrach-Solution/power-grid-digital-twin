-- migrate_066: canonical.mesh_city_map, staging.fit_pv_city_solar and public_data.pv_mesh_1km become views over the prod target's builds of their dbt models,
-- dbt_prod.mesh_city_map, dbt_prod.fit_pv_city_solar and dbt_prod.pv_mesh_1km; canonical.v_fit_pv_city_solar, the view the retired strangler proof compared
-- through, is dropped (2026-11-28)
--
-- Why. Convergence lane A, one writer per relation. The three relations had two writers each: the hand-run dt/foundation/build_pv_mesh_dasymetric.py (its
-- steps 1 to 3: an INSERT into the city map, a DROP and CREATE of the city totals, a DROP and CREATE of the residential PV allocation) and the dbt models
-- mesh_city_map, fit_pv_city_solar and pv_mesh_1km, built into dbt_prod by the Airflow DAG pgdt_dbt alone (migrate_061). One definition is enough (decision 0049:
-- dbt defines a dataset). This file keeps each reader's name, its columns in the same order with the same types, and its grants, and points the name at the
-- model; the builder and the three strangler proofs that compared the two are retired in the same pull request. The builder wrote nothing else that remains:
-- its snapshot staging.pv_mesh_hh_bak is gone since migrate_022, and its canonical.correction_log lines stay as history.
--
-- Who reads them, all read only. canonical.mesh_city_map: dt/publish/lens_inputs.py (the lens), dt/foundation/build_national_atlas.py (the map), the
-- calibration analysis dt/calib/p3_meti_spatial.py, dt/foundation/pv1_haihen_alloc.py, and dbt_runner (migrate_051). staging.fit_pv_city_solar: the map builder
-- and a legacy page. public_data.pv_mesh_1km: dt/foundation/build_substation_pv.py, which builds canonical.substation_pv, an input the engine reads; the lens;
-- the map; and dbt_runner (migrate_030). No engine query names any of the three (governance/migration_engine_reads.py --queries), so the rehearsal of that tool
-- does not apply; and since the rows are equal, row for row, before the swap, every reader reads what it read before. The validation firewall's reach check
-- (C17) follows the three models in place of the builder (governance/firewall_scope.py, dbt:<model> producers).
--
-- What it does, in one transaction:
--   * preconditions: dbt_prod exists and is owned by dbt_runner (migrate_061); migrate_052 is in the ledger; either all three names are already this file's
--     views and canonical.v_fit_pv_city_solar is gone (a second run: straight to the assertions), or none is; for each relation, the model exists as dbt builds
--     it (a materialized view owned by dbt_runner, populated, with the pinned columns and types, one row per key) and the stored relation is still the
--     builder's table (the same columns and types), owned by a superuser, with no row-level security, no trigger, no foreign key to it and no view over it but
--     canonical.v_fit_pv_city_solar over staging.fit_pv_city_solar; canonical.mesh_city_map has its catalogue row (C28); canonical.v_fit_pv_city_solar is
--     migrate_052's view (it reads staging.fit_pv_city_solar alone, nothing depends on it, nobody holds more than SELECT on it, PUBLIC nothing); and each
--     model and its table hold the same rows: no key in one only, no row in one only on every column, the same row count. The difference must be zero rows:
--     the Lead counts it read only on pgdt-db before applying, and any difference, of any size, refuses. A failed precondition stops the file and changes
--     nothing.
--   * the swap, in dependency order: DROP VIEW canonical.v_fit_pv_city_solar (its one grant, dbt_runner's SELECT, goes with it); then for the city map, the
--     city totals and the residential PV, in that order: DROP TABLE (RESTRICT: a relation that depends on it stops the file); CREATE VIEW of the same columns
--     over the model; the owner is the table's owner, a superuser, so the view reads dbt_prod without any grant on it and dbt_prod stays closed to every
--     other role (migrate_061); PUBLIC revoked, every write a default privilege gave the new relation revoked, and SELECT granted again to exactly the roles
--     that held it. One canonical.correction_log line per relation; the catalogue rows say so (source migrate_066), and the dropped view's row, if any, goes.
--
-- Who rebuilds. Airflow: a manual run of the DAG pgdt_dbt builds the whole project, these models among it, as dbt_runner. A scheduled run (every 15 minutes)
-- selects only what reads the flow input, which these models do not, so after a load of an input (the feed-in-tariff municipal sheet public_data.fit_b_city,
-- the census mesh tables, the administrative boundaries or the national grid) the DAG is triggered by hand (RUNBOOK.md), and canonical.substation_pv is
-- rebuilt after it as before. dbt keeps each relation across builds (a refresh, never a replace: materialized_view with full_refresh false), so these views
-- survive every build; a replace would end in DROP ... CASCADE and take the view with it. A refresh holds ACCESS EXCLUSIVE on its relation while it runs, so a
-- reader of the view waits for it.
--
-- The firewall is unchanged: the models read the feed-in-tariff municipal sheet, the crosswalk through canonical.v_fit_city_xwalk, the two census mesh
-- tables, the administrative boundaries and the national grid, as the builder did. This file reads the relations it compares, the migration ledger and the
-- catalogue: nothing of the answer key or the held data.
--
-- Lock. The three tables are locked in SHARE ROW EXCLUSIVE mode before they are compared (no other writer; readers go on until the DROP), and the first read
-- of each model holds ACCESS SHARE to the end, so no dbt refresh can interleave; lock_timeout makes the file fail, not queue, if any is busy. Apply it when no
-- dbt run is in progress.
--
-- Order. Needs 030 and 051 (dbt_runner reads two of the names), 052 (the view it drops), 061 (the schema) and one prod build of the three models as
-- materialized views at the merged head: merge the pull request that carries this file, let the Airflow clone take the merged DAG and dbt project, trigger
-- pgdt_dbt by hand once (dbt replaces the tables it built before by the materialized views; nothing depends on them yet), count the difference read only,
-- then apply this file. Refuses to run on any server but pgdt-db (the same pin as 030 to 064). Idempotent: a second run finds the three views over
-- dbt_prod and no canonical.v_fit_pv_city_solar, skips the swap and still runs the assertions.
-- Ends with assertions, per relation: the view, its owner a superuser, reading its model and nothing else, the pinned columns and types on the view and on the
-- model, not a security_invoker view, no write held by anyone, nothing for PUBLIC on the view or on the model, every role that holds SELECT and has USAGE on
-- the view's schema reads a row as itself, dbt_runner neither owner nor member of the owner, on the run that swapped the row count unchanged, the
-- correction_log line and the catalogue row; and once: nothing for anyone but dbt_runner on dbt_prod, dbt_runner's SELECT on canonical.mesh_city_map
-- (migrate_051) and public_data.pv_mesh_1km (migrate_030), no CREATE for it in canonical, public_data or staging, no USAGE on staging, and no
-- canonical.v_fit_pv_city_solar.
--
-- No transaction control in this file, so governance/migration_engine_reads.py can rehearse it inside a rolled-back transaction, and db/apply_migrations.py runs it in one
-- transaction with its ledger row (db/migration_txn.py).
-- Reversal: db/rollback/066_pv_mesh_from_dbt_prod_before.sql (the builder's three tables again, filled from the models, with their keys and the readers'
--           grants, migrate_052's view and its grant, correction_log lines, the catalogue rows, the ledger row), run BEFORE the code of this pull request is
--           reverted: reverted code builds the models as tables, and that replace would drop these views.

-- 0. the refusal: only the development server
DO $$
DECLARE
  got text;
BEGIN
  SELECT system_identifier::text INTO got FROM pg_control_system();
  IF got IS DISTINCT FROM '7652183840304943142' THEN
    RAISE EXCEPTION 'migrate_066 refuses to run: this server''s system_identifier is % and pgdt-db''s is 7652183840304943142.', got;
  END IF;
END $$;

SET LOCAL lock_timeout = '10s';

-- 1. the preconditions and the swap. A second run finds the three views over dbt_prod and goes straight to the assertions.
DO $$
DECLARE
  -- the readers' names, the models, and the builder's columns of each, in order, with their types: the shape each view keeps. In dependency order.
  stored constant text[] := ARRAY['canonical.mesh_city_map', 'staging.fit_pv_city_solar', 'public_data.pv_mesh_1km'];
  model constant text[] := ARRAY['dbt_prod.mesh_city_map', 'dbt_prod.fit_pv_city_solar', 'dbt_prod.pv_mesh_1km'];
  typed constant text[] := ARRAY['mesh_1km text, city_code text, city_key text, method text',
                                 'city_key text, res_kw numeric, com_kw numeric, res_cnt numeric, com_cnt numeric',
                                 'mesh_1km text, pv_res_kw numeric, city_key text, method text'];
  cols constant text[] := ARRAY['mesh_1km, city_code, city_key, method',
                                'city_key, res_kw, com_kw, res_cnt, com_cnt',
                                'mesh_1km, pv_res_kw, city_key, method'];
  keys constant text[] := ARRAY['mesh_1km', 'city_key', 'mesh_1km'];
  i int;
  kind "char";
  owner_ name;
  owner_super boolean;
  owners text[] := ARRAY[]::text[];
  reads oid[];
  got text;
  blocker text;
  n_rows bigint;
  n_keys bigint;
  n_stored bigint;
  diff bigint;
  swapped int := 0;
  readers jsonb := '{}'::jsonb;
  writers text[];
  r text;
BEGIN
  SELECT ro.rolname INTO owner_ FROM pg_namespace n JOIN pg_roles ro ON ro.oid = n.nspowner WHERE n.nspname = 'dbt_prod';
  IF owner_ IS DISTINCT FROM 'dbt_runner' THEN
    RAISE EXCEPTION 'migrate_066: dbt_prod is owned by % (expected dbt_runner): apply migrate_061 first', coalesce(owner_, 'nobody: it does not exist');
  END IF;
  IF NOT EXISTS (SELECT 1 FROM metadata.schema_migrations WHERE version = '052') THEN
    RAISE EXCEPTION 'migrate_066: migrate_052 is not in the ledger: the view this file drops, and dbt_runner''s reads of the inputs, come from it';
  END IF;

  -- a second run: all three names are this file's views and the compared view is gone. A mixture is a state no run of this file leaves.
  FOR i IN 1 .. 3 LOOP
    IF to_regclass(stored[i]) IS NOT NULL AND (SELECT relkind FROM pg_class WHERE oid = to_regclass(stored[i])) = 'v' THEN
      SELECT array_agg(DISTINCT d.refobjid) INTO reads
        FROM pg_rewrite w JOIN pg_depend d ON d.objid = w.oid AND d.classid = 'pg_rewrite'::regclass AND d.refclassid = 'pg_class'::regclass
       WHERE w.ev_class = to_regclass(stored[i]) AND d.refobjid <> w.ev_class;
      IF to_regclass(model[i]) IS NULL OR reads IS DISTINCT FROM ARRAY[to_regclass(model[i])::oid] THEN
        RAISE EXCEPTION 'migrate_066: % is a view, but not this file''s view over %', stored[i], model[i];
      END IF;
      swapped := swapped + 1;
    END IF;
  END LOOP;
  IF swapped = 3 AND to_regclass('canonical.v_fit_pv_city_solar') IS NULL THEN
    RAISE NOTICE 'migrate_066: the three names are already the views over dbt_prod';
    RETURN;
  END IF;
  IF swapped <> 0 THEN
    RAISE EXCEPTION 'migrate_066: % of the three names are already views over dbt_prod and the rest are not (or canonical.v_fit_pv_city_solar is still there): a state no run of this file leaves; look before going on', swapped;
  END IF;

  FOR i IN 1 .. 3 LOOP
    -- the model, as dbt builds it
    IF to_regclass(model[i]) IS NULL THEN
      RAISE EXCEPTION 'migrate_066: % does not exist: trigger the DAG pgdt_dbt by hand once after the pull request of this file merged, then apply', model[i];
    END IF;
    SELECT c.relkind, c.relowner::regrole::name INTO kind, owner_ FROM pg_class c WHERE c.oid = to_regclass(model[i]);
    IF kind <> 'm' THEN
      RAISE EXCEPTION 'migrate_066: % is not a materialized view (relkind %): it was built by code older than this file''s; run the DAG pgdt_dbt at the merged head', model[i], kind;
    END IF;
    IF owner_ <> 'dbt_runner' THEN
      RAISE EXCEPTION 'migrate_066: % is owned by %, not by dbt_runner, so dbt could not refresh it', model[i], owner_;
    END IF;
    IF NOT (SELECT relispopulated FROM pg_class WHERE oid = to_regclass(model[i])) THEN
      RAISE EXCEPTION 'migrate_066: % is not populated', model[i];
    END IF;
    EXECUTE format('SELECT 1 FROM %s LIMIT 1', model[i]);        -- holds ACCESS SHARE to the end: no dbt refresh can start before the swap is done
    SELECT string_agg(a.attname || ' ' || format_type(a.atttypid, a.atttypmod), ', ' ORDER BY a.attnum) INTO got
      FROM pg_attribute a WHERE a.attrelid = to_regclass(model[i]) AND a.attnum > 0 AND NOT a.attisdropped;
    IF got IS DISTINCT FROM typed[i] THEN
      RAISE EXCEPTION 'migrate_066: % has the columns (%), expected the builder''s (%)', model[i], got, typed[i];
    END IF;

    -- the stored relation, still the builder's table
    IF to_regclass(stored[i]) IS NULL THEN
      RAISE EXCEPTION 'migrate_066: % does not exist', stored[i];
    END IF;
    SELECT c.relkind, ro.rolsuper, c.relowner::regrole::name INTO kind, owner_super, owner_
      FROM pg_class c JOIN pg_roles ro ON ro.oid = c.relowner WHERE c.oid = to_regclass(stored[i]);
    IF kind <> 'r' THEN
      RAISE EXCEPTION 'migrate_066: % is neither the builder''s table nor this file''s view (relkind %)', stored[i], kind;
    END IF;
    IF NOT owner_super THEN
      RAISE EXCEPTION 'migrate_066: % is owned by %, which is not a superuser; the view would need a grant on dbt_prod', stored[i], owner_;
    END IF;
    owners := owners || owner_::text;
    SELECT string_agg(a.attname || ' ' || format_type(a.atttypid, a.atttypmod), ', ' ORDER BY a.attnum) INTO got
      FROM pg_attribute a WHERE a.attrelid = to_regclass(stored[i]) AND a.attnum > 0 AND NOT a.attisdropped;
    IF got IS DISTINCT FROM typed[i] THEN
      RAISE EXCEPTION 'migrate_066: the columns differ: % has (%), the builder created (%)', stored[i], got, typed[i];
    END IF;

    -- what a view cannot carry over, and what DROP would take with it: refused, not dropped
    IF (SELECT relrowsecurity FROM pg_class WHERE oid = to_regclass(stored[i])) THEN
      RAISE EXCEPTION 'migrate_066: % has row-level security, which a view over dbt_prod would not keep', stored[i];
    END IF;
    SELECT string_agg(t.tgname, ', ') INTO blocker FROM pg_trigger t WHERE t.tgrelid = to_regclass(stored[i]) AND NOT t.tgisinternal;
    IF blocker IS NOT NULL THEN
      RAISE EXCEPTION 'migrate_066: % has the trigger(s) %: something writes through it', stored[i], blocker;
    END IF;
    SELECT string_agg(DISTINCT w.ev_class::regclass::text, ', ') INTO blocker
      FROM pg_depend d JOIN pg_rewrite w ON w.oid = d.objid AND d.classid = 'pg_rewrite'::regclass
     WHERE d.refclassid = 'pg_class'::regclass AND d.refobjid = to_regclass(stored[i]) AND w.ev_class <> d.refobjid
       AND NOT (i = 2 AND w.ev_class = to_regclass('canonical.v_fit_pv_city_solar'));
    IF blocker IS NOT NULL THEN
      RAISE EXCEPTION 'migrate_066: % depend(s) on %: a DROP would stop on it', blocker, stored[i];
    END IF;
    SELECT string_agg(conname || ' on ' || conrelid::regclass::text, ', ') INTO blocker
      FROM pg_constraint WHERE confrelid = to_regclass(stored[i]);
    IF blocker IS NOT NULL THEN
      RAISE EXCEPTION 'migrate_066: the foreign key(s) % reference %', blocker, stored[i];
    END IF;
  END LOOP;
  IF NOT EXISTS (SELECT 1 FROM metadata.table_catalog WHERE schema_name = 'canonical' AND table_name = 'mesh_city_map') THEN
    RAISE EXCEPTION 'migrate_066: canonical.mesh_city_map has no catalogue row in metadata.table_catalog (contract C28 holds one)';
  END IF;

  -- the view the retired strangler proof compared through: migrate_052's, and nothing else
  IF to_regclass('canonical.v_fit_pv_city_solar') IS NULL THEN
    RAISE EXCEPTION 'migrate_066: canonical.v_fit_pv_city_solar does not exist, but the three tables are still the builder''s: a state no run of this file leaves';
  END IF;
  SELECT c.relkind, ro.rolsuper INTO kind, owner_super FROM pg_class c JOIN pg_roles ro ON ro.oid = c.relowner WHERE c.oid = 'canonical.v_fit_pv_city_solar'::regclass;
  IF kind <> 'v' OR NOT owner_super THEN
    RAISE EXCEPTION 'migrate_066: canonical.v_fit_pv_city_solar is not migrate_052''s view (relkind %, superuser owner %)', kind, owner_super;
  END IF;
  SELECT array_agg(DISTINCT d.refobjid) INTO reads
    FROM pg_rewrite w JOIN pg_depend d ON d.objid = w.oid AND d.classid = 'pg_rewrite'::regclass AND d.refclassid = 'pg_class'::regclass
   WHERE w.ev_class = 'canonical.v_fit_pv_city_solar'::regclass AND d.refobjid <> w.ev_class;
  IF reads IS DISTINCT FROM ARRAY['staging.fit_pv_city_solar'::regclass::oid] THEN
    RAISE EXCEPTION 'migrate_066: canonical.v_fit_pv_city_solar does not read staging.fit_pv_city_solar alone';
  END IF;
  SELECT string_agg(DISTINCT w.ev_class::regclass::text, ', ') INTO blocker
    FROM pg_depend d JOIN pg_rewrite w ON w.oid = d.objid AND d.classid = 'pg_rewrite'::regclass
   WHERE d.refclassid = 'pg_class'::regclass AND d.refobjid = 'canonical.v_fit_pv_city_solar'::regclass AND w.ev_class <> d.refobjid;
  IF blocker IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_066: % depend(s) on canonical.v_fit_pv_city_solar: a DROP would stop on it', blocker;
  END IF;
  SELECT string_agg(DISTINCT CASE WHEN a.grantee = 0 THEN 'PUBLIC' ELSE a.grantee::regrole::text END || ':' || a.privilege_type, ' ') INTO blocker
    FROM pg_class c, aclexplode(c.relacl) a
   WHERE c.oid = 'canonical.v_fit_pv_city_solar'::regclass AND a.grantee <> c.relowner AND (a.grantee = 0 OR a.privilege_type <> 'SELECT');
  IF blocker IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_066: canonical.v_fit_pv_city_solar grants more than SELECT, or anything to PUBLIC: %', blocker;
  END IF;

  LOCK TABLE canonical.mesh_city_map, staging.fit_pv_city_solar, public_data.pv_mesh_1km IN SHARE ROW EXCLUSIVE MODE;   -- no other writer until the end; readers go on until the DROP

  FOR i IN 1 .. 3 LOOP
    EXECUTE format('SELECT count(*), count(DISTINCT (%s)) FROM %s', keys[i], model[i]) INTO n_rows, n_keys;
    IF n_rows = 0 OR n_rows <> n_keys THEN
      RAISE EXCEPTION 'migrate_066: % has % rows over % keys (expected one row per key, and some rows)', model[i], n_rows, n_keys;
    END IF;

    -- the row count before any write, for the closing assertions (local to this transaction)
    EXECUTE format('SELECT count(*) FROM %s', stored[i]) INTO n_stored;
    PERFORM set_config('pgdt.migrate_066_rows_' || i, n_stored::text, true);

    -- the bound on the difference: none. The same keys both ways, the same rows both ways on every column, the same number of rows.
    EXECUTE format('SELECT count(*) FROM ((SELECT %1$s FROM %2$s EXCEPT SELECT %1$s FROM %3$s) UNION ALL (SELECT %1$s FROM %3$s EXCEPT SELECT %1$s FROM %2$s)) k',
                   keys[i], model[i], stored[i]) INTO diff;
    IF diff <> 0 THEN
      RAISE EXCEPTION 'migrate_066: % key(s) are in one of % and % only: the difference must be zero; measure it again', diff, model[i], stored[i];
    END IF;
    EXECUTE format('SELECT count(*) FROM ((SELECT %1$s FROM %2$s EXCEPT SELECT %1$s FROM %3$s) UNION ALL (SELECT %1$s FROM %3$s EXCEPT SELECT %1$s FROM %2$s)) d',
                   cols[i], model[i], stored[i]) INTO diff;
    IF diff <> 0 THEN
      RAISE EXCEPTION 'migrate_066: % row(s) differ between % and % in a column: the difference must be zero; measure it again', diff, model[i], stored[i];
    END IF;
    IF n_stored <> n_rows THEN
      RAISE EXCEPTION 'migrate_066: % holds % rows and % % over the same keys: a duplicate in the table; measure it again', stored[i], n_stored, model[i], n_rows;
    END IF;

    -- who may read it today: kept as it is, by role, after the swap
    readers := readers || jsonb_build_object(stored[i], (
      SELECT coalesce(jsonb_agg(DISTINCT a.grantee::regrole::text), '[]'::jsonb)
        FROM pg_class c, aclexplode(c.relacl) a
       WHERE c.oid = to_regclass(stored[i]) AND a.grantee <> c.relowner AND a.privilege_type = 'SELECT' AND a.grantee <> 0));
  END LOOP;

  -- the swap, in dependency order
  DROP VIEW canonical.v_fit_pv_city_solar;

  DROP TABLE canonical.mesh_city_map;
  CREATE VIEW canonical.mesh_city_map AS
   SELECT mesh_1km, city_code, city_key, method
     FROM dbt_prod.mesh_city_map;
  COMMENT ON VIEW canonical.mesh_city_map IS
    'The city each 1 km mesh cell belongs to (N03 boundaries): the city whose polygon contains the cell''s centroid (method contains), or for a coastal cell the nearest city (method nearest); city_key is the prefecture name followed by the city name, so a designated city''s wards share the city''s key. A view over dbt_prod.mesh_city_map, the dbt model mesh_city_map (dbt/models/mesh_city_map.sql) as the prod target builds it, which a manual run of the Airflow DAG pgdt_dbt does. Public geography only. migrate_066.';

  DROP TABLE staging.fit_pv_city_solar;
  CREATE VIEW staging.fit_pv_city_solar AS
   SELECT city_key, res_kw, com_kw, res_cnt, com_cnt
     FROM dbt_prod.fit_pv_city_solar;
  COMMENT ON VIEW staging.fit_pv_city_solar IS
    'The feed-in-tariff solar totals of each city for the latest data month: certified capacity (kW) and number of certifications, below 10 kW (res_) and from 10 kW (com_). A view over dbt_prod.fit_pv_city_solar, the dbt model fit_pv_city_solar (dbt/models/fit_pv_city_solar.sql) as the prod target builds it, which a manual run of the Airflow DAG pgdt_dbt does. Public feed-in-tariff figures only. migrate_066.';

  DROP TABLE public_data.pv_mesh_1km;
  CREATE VIEW public_data.pv_mesh_1km AS
   SELECT mesh_1km, pv_res_kw, city_key, method
     FROM dbt_prod.pv_mesh_1km;
  COMMENT ON VIEW public_data.pv_mesh_1km IS
    'Residential PV capacity (FIT certified under 10 kW, kW) of each 1 km mesh cell: each city''s total spread over its cells by the share of detached households, falling back to households in a city with none, so each city''s total is conserved. A view over dbt_prod.pv_mesh_1km, the dbt model pv_mesh_1km (dbt/models/pv_mesh_1km.sql) as the prod target builds it, which a manual run of the Airflow DAG pgdt_dbt does. Public feed-in-tariff figures and census counts only. migrate_066.';

  FOR i IN 1 .. 3 LOOP
    EXECUTE format('ALTER VIEW %s OWNER TO %I', stored[i], owners[i]);
    EXECUTE format('REVOKE ALL ON %s FROM PUBLIC', stored[i]);
    -- a schema's default privileges may give a role writes on every new relation: no one but the owner keeps a write on the view
    SELECT coalesce(array_agg(DISTINCT a.grantee::regrole::text), ARRAY[]::text[]) INTO writers
      FROM pg_class c, aclexplode(c.relacl) a
     WHERE c.oid = to_regclass(stored[i]) AND a.grantee <> c.relowner AND a.grantee <> 0
       AND a.privilege_type IN ('INSERT', 'UPDATE', 'DELETE', 'TRUNCATE', 'REFERENCES', 'TRIGGER');
    FOREACH r IN ARRAY writers LOOP
      EXECUTE format('REVOKE INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER ON %s FROM %I', stored[i], r);
    END LOOP;
    FOR r IN SELECT jsonb_array_elements_text(readers -> stored[i]) LOOP
      IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
        EXECUTE format('GRANT SELECT ON %s TO %I', stored[i], r);
      END IF;
    END LOOP;
    INSERT INTO canonical.correction_log (actor, target, action, reason) VALUES
      ('migrate_066', stored[i],
       format('replaced the hand-built table by a view over %s; %s row(s), none different', model[i], current_setting('pgdt.migrate_066_rows_' || i)),
       'one writer per relation: the dbt model is the definition (decision 0049); the hand-run builder dt/foundation/build_pv_mesh_dasymetric.py and the strangler proof that compared the two are retired');
  END LOOP;
  INSERT INTO canonical.correction_log (actor, target, action, reason) VALUES
    ('migrate_066', 'canonical.v_fit_pv_city_solar', 'dropped the view over staging.fit_pv_city_solar, and dbt_runner''s SELECT on it with it',
     'its one reader was the strangler proof of fit_pv_city_solar, retired with the builder; staging.fit_pv_city_solar is now a view over the model itself');

  UPDATE metadata.table_catalog
     SET description = 'The city each 1 km mesh cell belongs to (N03 boundaries; coastal cells take the nearest city): a view over the dbt model mesh_city_map as the prod target builds it, rebuilt by a manual Airflow run. Public geography only',
         source = 'migrate_066'
   WHERE schema_name = 'canonical' AND table_name = 'mesh_city_map';
  UPDATE metadata.table_catalog
     SET description = 'The feed-in-tariff solar totals of each city for the latest data month: a view over the dbt model fit_pv_city_solar as the prod target builds it, rebuilt by a manual Airflow run. Public feed-in-tariff figures only',
         source = 'migrate_066'
   WHERE schema_name = 'staging' AND table_name = 'fit_pv_city_solar';
  UPDATE metadata.table_catalog
     SET description = 'Residential PV capacity (FIT under 10 kW) of each 1 km mesh cell, spread within each city by detached households: a view over the dbt model pv_mesh_1km as the prod target builds it, rebuilt by a manual Airflow run. Public feed-in-tariff figures and census counts only',
         source = 'migrate_066'
   WHERE schema_name = 'public_data' AND table_name = 'pv_mesh_1km';
  DELETE FROM metadata.table_catalog WHERE schema_name = 'canonical' AND table_name = 'v_fit_pv_city_solar';
END $$;

-- 2. the assertions, on every run
DO $$
DECLARE
  stored constant text[] := ARRAY['canonical.mesh_city_map', 'staging.fit_pv_city_solar', 'public_data.pv_mesh_1km'];
  model constant text[] := ARRAY['dbt_prod.mesh_city_map', 'dbt_prod.fit_pv_city_solar', 'dbt_prod.pv_mesh_1km'];
  typed constant text[] := ARRAY['mesh_1km text, city_code text, city_key text, method text',
                                 'city_key text, res_kw numeric, com_kw numeric, res_cnt numeric, com_cnt numeric',
                                 'mesh_1km text, pv_res_kw numeric, city_key text, method text'];
  i int;
  v record;
  reads oid[];
  bad text;
  cols text;
  r text;
  seen boolean;
  has_row boolean;
  rows_before text;
  n_now bigint;
BEGIN
  FOR i IN 1 .. 3 LOOP
    SELECT c.relkind, c.reloptions, ro.rolsuper, c.relowner, n.nspname INTO v
      FROM pg_class c JOIN pg_roles ro ON ro.oid = c.relowner JOIN pg_namespace n ON n.oid = c.relnamespace WHERE c.oid = to_regclass(stored[i]);
    IF v.relkind IS DISTINCT FROM 'v' THEN
      RAISE EXCEPTION 'migrate_066: % is not a view (relkind %)', stored[i], v.relkind;
    END IF;
    IF NOT v.rolsuper THEN
      RAISE EXCEPTION 'migrate_066: % is not owned by a superuser, so its readers could not read dbt_prod through it', stored[i];
    END IF;
    IF v.reloptions IS NOT NULL AND EXISTS (SELECT 1 FROM unnest(v.reloptions) o WHERE o ILIKE 'security_invoker=%' AND o NOT ILIKE 'security_invoker=false') THEN
      RAISE EXCEPTION 'migrate_066: % is a security_invoker view: its readers would need a grant on dbt_prod', stored[i];
    END IF;

    -- it reads its model and nothing else; the model is dbt's materialized view
    SELECT array_agg(DISTINCT d.refobjid) INTO reads
      FROM pg_rewrite w JOIN pg_depend d ON d.objid = w.oid AND d.classid = 'pg_rewrite'::regclass AND d.refclassid = 'pg_class'::regclass
     WHERE w.ev_class = to_regclass(stored[i]) AND d.refobjid <> w.ev_class;
    IF to_regclass(model[i]) IS NULL OR reads IS DISTINCT FROM ARRAY[to_regclass(model[i])::oid] THEN
      RAISE EXCEPTION 'migrate_066: % does not read % alone', stored[i], model[i];
    END IF;
    IF (SELECT relkind FROM pg_class WHERE oid = to_regclass(model[i])) <> 'm' THEN
      RAISE EXCEPTION 'migrate_066: % is not a materialized view', model[i];
    END IF;
    IF (SELECT relowner::regrole::name FROM pg_class WHERE oid = to_regclass(model[i])) <> 'dbt_runner' THEN
      RAISE EXCEPTION 'migrate_066: % is not owned by dbt_runner', model[i];
    END IF;

    -- the builder's columns, in order, with their types, on the view and on the model
    SELECT string_agg(a.attname || ' ' || format_type(a.atttypid, a.atttypmod), ', ' ORDER BY a.attnum) INTO cols
      FROM pg_attribute a WHERE a.attrelid = to_regclass(stored[i]) AND a.attnum > 0 AND NOT a.attisdropped;
    IF cols IS DISTINCT FROM typed[i] THEN
      RAISE EXCEPTION 'migrate_066: % has the columns (%), expected the builder''s (%)', stored[i], cols, typed[i];
    END IF;
    SELECT string_agg(a.attname || ' ' || format_type(a.atttypid, a.atttypmod), ', ' ORDER BY a.attnum) INTO cols
      FROM pg_attribute a WHERE a.attrelid = to_regclass(model[i]) AND a.attnum > 0 AND NOT a.attisdropped;
    IF cols IS DISTINCT FROM typed[i] THEN
      RAISE EXCEPTION 'migrate_066: the view % and % differ in their columns or types (%)', stored[i], model[i], cols;
    END IF;

    -- no write held by anyone but the owner, nothing for PUBLIC; the model stays closed
    SELECT string_agg(DISTINCT CASE WHEN a.grantee = 0 THEN 'PUBLIC' ELSE a.grantee::regrole::text END || ':' || a.privilege_type, ' ') INTO bad
      FROM pg_class c, aclexplode(c.relacl) a
     WHERE c.oid = to_regclass(stored[i]) AND a.grantee <> c.relowner
       AND (a.grantee = 0 OR a.privilege_type IN ('INSERT', 'UPDATE', 'DELETE', 'TRUNCATE', 'REFERENCES', 'TRIGGER'));
    IF bad IS NOT NULL THEN
      RAISE EXCEPTION 'migrate_066: % grants more than SELECT, or anything to PUBLIC: %', stored[i], bad;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_class c, aclexplode(c.relacl) a WHERE c.oid = to_regclass(model[i]) AND a.grantee = 0) THEN
      RAISE EXCEPTION 'migrate_066: PUBLIC holds a privilege on %', model[i];
    END IF;

    -- readable, not only granted: every role that holds SELECT and could read before (USAGE on the schema) reads a row as itself, where the owner sees one
    EXECUTE format('SELECT EXISTS (SELECT 1 FROM %s)', stored[i]) INTO has_row;
    IF has_row THEN
      FOR r IN SELECT DISTINCT a.grantee::regrole::text FROM pg_class c, aclexplode(c.relacl) a
                WHERE c.oid = to_regclass(stored[i]) AND a.grantee <> c.relowner AND a.grantee <> 0 AND a.privilege_type = 'SELECT'
                  AND has_schema_privilege(a.grantee, v.nspname, 'USAGE') LOOP
        EXECUTE format('SET LOCAL ROLE %I', r);
        EXECUTE format('SELECT EXISTS (SELECT 1 FROM %s)', stored[i]) INTO seen;
        RESET ROLE;
        IF NOT seen THEN
          RAISE EXCEPTION 'migrate_066: % holds SELECT on % but reads no row of it', r, stored[i];
        END IF;
      END LOOP;
    END IF;

    -- dbt_runner builds the rows and nothing more: not the view's owner nor a member of it
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dbt_runner') AND pg_has_role('dbt_runner', v.relowner, 'USAGE') THEN
      RAISE EXCEPTION 'migrate_066: dbt_runner owns % or is a member of its owner', stored[i];
    END IF;

    -- on the run that swapped, the row count as before
    EXECUTE format('SELECT count(*) FROM %s', stored[i]) INTO n_now;
    rows_before := current_setting('pgdt.migrate_066_rows_' || i, true);
    IF rows_before IS NOT NULL AND rows_before <> '' AND n_now <> rows_before::bigint THEN
      RAISE EXCEPTION 'migrate_066: % holds % rows; before the swap it held %', stored[i], n_now, rows_before;
    END IF;
    IF n_now = 0 THEN
      RAISE EXCEPTION 'migrate_066: % holds no row: trigger the DAG pgdt_dbt', stored[i];
    END IF;

    IF NOT EXISTS (SELECT 1 FROM canonical.correction_log WHERE actor = 'migrate_066' AND target = stored[i]) THEN
      RAISE EXCEPTION 'migrate_066: canonical.correction_log has no line for % from migrate_066', stored[i];
    END IF;
    IF EXISTS (SELECT 1 FROM metadata.table_catalog WHERE schema_name || '.' || table_name = stored[i] AND source IS DISTINCT FROM 'migrate_066') THEN
      RAISE EXCEPTION 'migrate_066: the catalogue row of % does not name migrate_066', stored[i];
    END IF;
  END LOOP;

  IF NOT EXISTS (SELECT 1 FROM metadata.table_catalog WHERE schema_name = 'canonical' AND table_name = 'mesh_city_map' AND source = 'migrate_066') THEN
    RAISE EXCEPTION 'migrate_066: canonical.mesh_city_map has no catalogue row naming migrate_066 (contract C28 holds one)';
  END IF;
  IF to_regclass('canonical.v_fit_pv_city_solar') IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_066: canonical.v_fit_pv_city_solar still exists';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_namespace n, aclexplode(n.nspacl) a WHERE n.nspname = 'dbt_prod' AND a.grantee <> n.nspowner) THEN
    RAISE EXCEPTION 'migrate_066: a role other than dbt_runner holds a privilege on the schema dbt_prod';
  END IF;

  -- the grants of migrate_051 and migrate_030 survive the swap: dbt_runner holds SELECT on the names it has declared (C43), and gains nothing else
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dbt_runner') THEN
    IF NOT has_table_privilege('dbt_runner', 'canonical.mesh_city_map', 'SELECT') THEN
      RAISE EXCEPTION 'migrate_066: dbt_runner cannot read canonical.mesh_city_map (the grant of migrate_051)';
    END IF;
    IF NOT has_table_privilege('dbt_runner', 'public_data.pv_mesh_1km', 'SELECT') THEN
      RAISE EXCEPTION 'migrate_066: dbt_runner cannot read public_data.pv_mesh_1km (the grant of migrate_030)';
    END IF;
    IF has_schema_privilege('dbt_runner', 'canonical', 'CREATE') OR has_schema_privilege('dbt_runner', 'public_data', 'CREATE') OR has_schema_privilege('dbt_runner', 'staging', 'CREATE') THEN
      RAISE EXCEPTION 'migrate_066: dbt_runner can create objects in canonical, public_data or staging';
    END IF;
    IF has_schema_privilege('dbt_runner', 'staging', 'USAGE') THEN
      RAISE EXCEPTION 'migrate_066: dbt_runner can enter the schema staging';
    END IF;
  END IF;
END $$;
