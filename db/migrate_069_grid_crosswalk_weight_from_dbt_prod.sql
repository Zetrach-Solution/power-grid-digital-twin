-- migrate_069: grid.crosswalk_utility_area and grid.pv_cell_weight become views over the prod target's builds of their dbt models,
-- dbt_prod.crosswalk_utility_area and dbt_prod.pv_cell_weight (2026-11-28)
--
-- Why. Convergence lane A, one writer per relation, the mechanism of migrate_067. The two relations had two definitions each: the migrations that created
-- and filled them once as tables (migrate_027, its last INSERT, and migrate_033, its step 1; there was never a Python builder), and the dbt models of the
-- same names, built into dbt_prod by the Airflow DAG pgdt_dbt alone (migrate_061) and compared with the tables by two strangler proofs. One definition is
-- enough (decision 0049: dbt defines a dataset). This file keeps each reader's name, its columns in the same order with the same types, and its grants,
-- and points the name at the model; the two strangler proofs are retired in the same pull request. migrate_027 and migrate_033 stay as history: they are
-- in the ledger and are never run again. canonical.substation_pv, the engine's input and the last relation a strangler proof compares, is not touched.
--
-- Who reads them, all read only. No code in dt/, governance/, orchestration/, pipelines/, web/ or experiments/ queries either name (grep of the
-- repository, 2026-11-28; of the migrations, 027 and 033 create them, 034 grants them, and no other names them in its code); what names them is:
--   * grid.crosswalk_utility_area: SELECT for pgdt_estimation and pgdt_platform (migrate_027) and for dbt_runner (migrate_034, the source declaration in
--     dbt/models/sources.yml that the declared-table contract C43 needs; after this file no model or test reads the source); governance/firewall_scope.py
--     TABLE_PROVENANCE, which declares its producer (a declaration, not a query); dbt/catalogue_facts.yml and the catalogue text generated from it.
--   * grid.pv_cell_weight: SELECT for pgdt_estimation and pgdt_platform (migrate_033) and for dbt_runner (migrate_034, the source declaration, read by no
--     model or test after this file); its metadata.table_catalog row (usage reference, migrate_033); dbt/catalogue_facts.yml.
--   * the strangler proofs dbt/tests/strangler_crosswalk_utility_area_identical.sql and dbt/tests/strangler_pv_cell_weight_identical.sql, retired here.
-- The dbt model pv_cell_weight reads the model pv_capacity_cell by ref and grid.crosswalk_substation by source, and the dbt tests of both models read the
-- models by ref, not these names. No view, rule, trigger or foreign key depends on either in the migrations: migrate_033's grid.v_pv_generation_station
-- reads grid.pv_station_weight and lab_data, not the cell weights. No engine query names either (governance/migration_engine_reads.py --queries: the
-- engine reads no relation of the grid schema), so the rehearsal of that tool does not apply; and since the rows are equal before the swap, every reader
-- reads what it read before.
--
-- What it does, in one transaction:
--   * preconditions: dbt_prod exists and is owned by dbt_runner (migrate_061); migrate_027, migrate_033 and migrate_034 are in the ledger; either both
--     names are already this file's views (a second run: straight to the assertions), or neither is; for each relation, the model exists as dbt builds it
--     (a materialized view owned by dbt_runner, populated, with the pinned columns and types, one row per key) and the stored relation is still the table
--     its migration created (the same columns and types), owned by a superuser, with no row-level security, no trigger, no foreign key to it and no view
--     over it; and each model and its table hold the same rows, bounded below. A failed precondition stops the file and changes nothing.
--   * the bound on the difference, per relation: no key in one only, both ways; the same row count; every column equal. The utility areas are compared
--     exactly on both columns, both directions of EXCEPT (a cell code and a utility name: any difference is a finding). The cell weights hold two double
--     precision values over sums whose rows arrive in no fixed order (cap_kw a sum, w_cell a sum over a sum), so two builds of the same rows can differ in
--     the last digits: there the two are compared to the strangler macro's relative 1e-12 (dbt/macros/strangler.sql, the Lead's decision of 2026-11-19, as
--     migrate_063 compared its averages and migrate_067 the roll-up's sums), a null equal only to a null, and the keys and the three label columns exactly.
--     No count of differing rows is pinned: the bound is zero rows outside it. The Lead counts the differences read only on pgdt-db before applying; any
--     difference outside the bound, of any size, refuses. The number of keys whose rows differ only in those last digits is recorded in the
--     correction_log line.
--   * the swap, the utility areas first (neither depends on the other): DROP TABLE (RESTRICT: a relation that depends on it stops the file); CREATE VIEW of
--     the same columns over the model; the owner is the table's owner, a superuser, so the view reads dbt_prod without any grant on it and dbt_prod stays
--     closed to every other role (migrate_061); PUBLIC revoked, every write a default privilege gave the new relation revoked, and SELECT granted again to
--     exactly the roles that held it. One canonical.correction_log line per relation; a catalogue row, where one exists, says so (source migrate_069).
--
-- Who rebuilds. Airflow: a manual run of the DAG pgdt_dbt builds the whole project, these models among it, as dbt_runner. A scheduled run (every 15 minutes)
-- selects only what reads the flow input, which these models do not, so after a load of an input (the substation crosswalk grid.crosswalk_substation, or,
-- for the cell weights, the residential and commercial PV meshes and the grid registry behind the model pv_capacity_cell) the DAG is triggered by hand
-- (RUNBOOK.md). dbt keeps each relation across builds (a refresh, never a replace: materialized_view with full_refresh false), so these views survive every
-- build; a replace would end in DROP ... CASCADE and take the view with it. A refresh holds ACCESS EXCLUSIVE on its relation while it runs, so a reader of
-- the view waits for it. The model pv_cell_weight reads the model pv_capacity_cell: as a materialized view it depends on that relation, so a migration that
-- replaces dbt_prod.pv_capacity_cell replaces it with it.
--
-- The firewall is unchanged: the models read the substation crosswalk grid.crosswalk_substation (its utility, cell and overlap; never its station_key
-- column) and, for the cell weights, the model pv_capacity_cell, as migrate_027 and migrate_033 did; neither name is on the estimating side's FORBIDDEN list
-- (governance/firewall_scope.py). This file reads the relations it compares, the migration ledger and the catalogue: nothing of the answer key or the held
-- data.
--
-- Lock. The two tables are locked in SHARE ROW EXCLUSIVE mode before they are compared (no other writer; readers go on until the DROP), and the first read
-- of each model holds ACCESS SHARE to the end, so no dbt refresh can interleave; lock_timeout makes the file fail, not queue, if any is busy. Apply it when no
-- dbt run is in progress.
--
-- Order. Needs 027 and 033 (the tables), 034 (dbt_runner reads them), 061 (the schema) and one prod build of the two models as materialized views at the
-- merged head: merge the pull request that carries this file, let the Airflow clone take the merged DAG and dbt project, trigger pgdt_dbt by hand once (dbt
-- replaces the tables it built before by the materialized views; nothing outside dbt_prod depends on them yet), count the difference read only, then apply
-- this file. It does not need migrate_067 to be applied: the model pv_cell_weight reads the model pv_capacity_cell, never the name grid.pv_capacity_cell.
-- Refuses to run on any server but pgdt-db (the same pin as 030 to 068). Idempotent: a second run finds the two views over dbt_prod, skips the swap and
-- still runs the assertions.
-- Ends with assertions, per relation: the view, its owner a superuser, reading its model and nothing else, the pinned columns and types on the view and on the
-- model, not a security_invoker view, no write held by anyone, nothing for PUBLIC on the view or on the model, every role that holds SELECT and has USAGE on
-- grid reads a row as itself, dbt_runner neither owner nor member of the owner, on the run that swapped the row count unchanged, the correction_log line and,
-- where one exists, the catalogue row; and once: nothing for anyone but dbt_runner on dbt_prod, dbt_runner's SELECT on the two names (migrate_034), and no
-- CREATE for it in grid.
--
-- No transaction control in this file, so governance/migration_engine_reads.py can rehearse it inside a rolled-back transaction, and db/apply_migrations.py runs it in one
-- transaction with its ledger row (db/migration_txn.py).
-- Reversal: db/rollback/069_grid_crosswalk_weight_from_dbt_prod_before.sql (the tables of migrate_027 and migrate_033 again, with their columns, constraints,
--           keys and index, filled from the models, with the readers' grants, correction_log lines, the catalogue rows where they exist, the ledger row), run
--           BEFORE the code of this pull request is reverted: reverted code builds the models as tables, and that replace would drop these views.

-- 0. the refusal: only the development server
DO $$
DECLARE
  got text;
BEGIN
  SELECT system_identifier::text INTO got FROM pg_control_system();
  IF got IS DISTINCT FROM '7652183840304943142' THEN
    RAISE EXCEPTION 'migrate_069 refuses to run: this server''s system_identifier is % and pgdt-db''s is 7652183840304943142.', got;
  END IF;
END $$;

SET LOCAL lock_timeout = '10s';

-- 1. the preconditions and the swap. A second run finds the two views over dbt_prod and goes straight to the assertions.
DO $$
DECLARE
  -- the readers' names, the models, the migration that created each table, and its columns, in order, with their types: the shape each view keeps
  stored constant text[] := ARRAY['grid.crosswalk_utility_area', 'grid.pv_cell_weight'];
  model constant text[] := ARRAY['dbt_prod.crosswalk_utility_area', 'dbt_prod.pv_cell_weight'];
  origin constant text[] := ARRAY['migrate_027', 'migrate_033'];
  typed constant text[] := ARRAY['mesh_code text, utility_area text',
                                 'utility_area text, mesh_code text, cap_kw double precision, w_cell double precision, native_resolution text, derivation text, basis_source text'];
  cols constant text[] := ARRAY['mesh_code, utility_area',
                                'utility_area, mesh_code, cap_kw, w_cell, native_resolution, derivation, basis_source'];
  keys constant text[] := ARRAY['mesh_code', 'utility_area, mesh_code'];
  -- the columns that are neither a key nor a floating-point value over a sum, compared exactly, and those values, compared to the relative 1e-12; the
  -- utility areas have neither: both their columns are compared exactly by EXCEPT
  exact constant text[] := ARRAY['', 'native_resolution, derivation, basis_source'];
  approx constant text[] := ARRAY['', 'cap_kw, w_cell'];
  i int;
  col text;
  kind "char";
  owner_ name;
  owner_super boolean;
  owners text[] := ARRAY[]::text[];
  reads oid[];
  got text;
  blocker text;
  outside text;
  n_rows bigint;
  n_keys bigint;
  n_stored bigint;
  diff bigint;
  last_digits bigint;
  swapped int := 0;
  readers jsonb := '{}'::jsonb;
  writers text[];
  r text;
BEGIN
  SELECT ro.rolname INTO owner_ FROM pg_namespace n JOIN pg_roles ro ON ro.oid = n.nspowner WHERE n.nspname = 'dbt_prod';
  IF owner_ IS DISTINCT FROM 'dbt_runner' THEN
    RAISE EXCEPTION 'migrate_069: dbt_prod is owned by % (expected dbt_runner): apply migrate_061 first', coalesce(owner_, 'nobody: it does not exist');
  END IF;
  IF NOT EXISTS (SELECT 1 FROM metadata.schema_migrations WHERE version = '027') THEN
    RAISE EXCEPTION 'migrate_069: migrate_027 is not in the ledger: the table grid.crosswalk_utility_area this file replaces comes from it';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM metadata.schema_migrations WHERE version = '033') THEN
    RAISE EXCEPTION 'migrate_069: migrate_033 is not in the ledger: the table grid.pv_cell_weight this file replaces comes from it';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM metadata.schema_migrations WHERE version = '034') THEN
    RAISE EXCEPTION 'migrate_069: migrate_034 is not in the ledger: dbt_runner''s SELECT on the two names, which the views keep, comes from it';
  END IF;

  -- a second run: both names are this file's views. A mixture is a state no run of this file leaves.
  FOR i IN 1 .. 2 LOOP
    IF to_regclass(stored[i]) IS NOT NULL AND (SELECT relkind FROM pg_class WHERE oid = to_regclass(stored[i])) = 'v' THEN
      SELECT array_agg(DISTINCT d.refobjid) INTO reads
        FROM pg_rewrite w JOIN pg_depend d ON d.objid = w.oid AND d.classid = 'pg_rewrite'::regclass AND d.refclassid = 'pg_class'::regclass
       WHERE w.ev_class = to_regclass(stored[i]) AND d.refobjid <> w.ev_class;
      IF to_regclass(model[i]) IS NULL OR reads IS DISTINCT FROM ARRAY[to_regclass(model[i])::oid] THEN
        RAISE EXCEPTION 'migrate_069: % is a view, but not this file''s view over %', stored[i], model[i];
      END IF;
      swapped := swapped + 1;
    END IF;
  END LOOP;
  IF swapped = 2 THEN
    RAISE NOTICE 'migrate_069: the two names are already the views over dbt_prod';
    RETURN;
  END IF;
  IF swapped <> 0 THEN
    RAISE EXCEPTION 'migrate_069: % of the two names is already a view over dbt_prod and the other is not: a state no run of this file leaves; look before going on', swapped;
  END IF;

  FOR i IN 1 .. 2 LOOP
    -- the model, as dbt builds it
    IF to_regclass(model[i]) IS NULL THEN
      RAISE EXCEPTION 'migrate_069: % does not exist: trigger the DAG pgdt_dbt by hand once after the pull request of this file merged, then apply', model[i];
    END IF;
    SELECT c.relkind, c.relowner::regrole::name INTO kind, owner_ FROM pg_class c WHERE c.oid = to_regclass(model[i]);
    IF kind <> 'm' THEN
      RAISE EXCEPTION 'migrate_069: % is not a materialized view (relkind %): it was built by code older than this file''s; run the DAG pgdt_dbt at the merged head', model[i], kind;
    END IF;
    IF owner_ <> 'dbt_runner' THEN
      RAISE EXCEPTION 'migrate_069: % is owned by %, not by dbt_runner, so dbt could not refresh it', model[i], owner_;
    END IF;
    IF NOT (SELECT relispopulated FROM pg_class WHERE oid = to_regclass(model[i])) THEN
      RAISE EXCEPTION 'migrate_069: % is not populated', model[i];
    END IF;
    EXECUTE format('SELECT 1 FROM %s LIMIT 1', model[i]);        -- holds ACCESS SHARE to the end: no dbt refresh can start before the swap is done
    SELECT string_agg(a.attname || ' ' || format_type(a.atttypid, a.atttypmod), ', ' ORDER BY a.attnum) INTO got
      FROM pg_attribute a WHERE a.attrelid = to_regclass(model[i]) AND a.attnum > 0 AND NOT a.attisdropped;
    IF got IS DISTINCT FROM typed[i] THEN
      RAISE EXCEPTION 'migrate_069: % has the columns (%), expected %''s (%)', model[i], got, origin[i], typed[i];
    END IF;

    -- the stored relation, still the table its migration created
    IF to_regclass(stored[i]) IS NULL THEN
      RAISE EXCEPTION 'migrate_069: % does not exist', stored[i];
    END IF;
    SELECT c.relkind, ro.rolsuper, c.relowner::regrole::name INTO kind, owner_super, owner_
      FROM pg_class c JOIN pg_roles ro ON ro.oid = c.relowner WHERE c.oid = to_regclass(stored[i]);
    IF kind <> 'r' THEN
      RAISE EXCEPTION 'migrate_069: % is neither %''s table nor this file''s view (relkind %)', stored[i], origin[i], kind;
    END IF;
    IF NOT owner_super THEN
      RAISE EXCEPTION 'migrate_069: % is owned by %, which is not a superuser; the view would need a grant on dbt_prod', stored[i], owner_;
    END IF;
    owners := owners || owner_::text;
    SELECT string_agg(a.attname || ' ' || format_type(a.atttypid, a.atttypmod), ', ' ORDER BY a.attnum) INTO got
      FROM pg_attribute a WHERE a.attrelid = to_regclass(stored[i]) AND a.attnum > 0 AND NOT a.attisdropped;
    IF got IS DISTINCT FROM typed[i] THEN
      RAISE EXCEPTION 'migrate_069: the columns differ: % has (%), % created (%)', stored[i], got, origin[i], typed[i];
    END IF;

    -- what a view cannot carry over, and what DROP would take with it: refused, not dropped
    IF (SELECT relrowsecurity FROM pg_class WHERE oid = to_regclass(stored[i])) THEN
      RAISE EXCEPTION 'migrate_069: % has row-level security, which a view over dbt_prod would not keep', stored[i];
    END IF;
    SELECT string_agg(t.tgname, ', ') INTO blocker FROM pg_trigger t WHERE t.tgrelid = to_regclass(stored[i]) AND NOT t.tgisinternal;
    IF blocker IS NOT NULL THEN
      RAISE EXCEPTION 'migrate_069: % has the trigger(s) %: something writes through it', stored[i], blocker;
    END IF;
    SELECT string_agg(DISTINCT w.ev_class::regclass::text, ', ') INTO blocker
      FROM pg_depend d JOIN pg_rewrite w ON w.oid = d.objid AND d.classid = 'pg_rewrite'::regclass
     WHERE d.refclassid = 'pg_class'::regclass AND d.refobjid = to_regclass(stored[i]) AND w.ev_class <> d.refobjid;
    IF blocker IS NOT NULL THEN
      RAISE EXCEPTION 'migrate_069: % depend(s) on %: a DROP would stop on it', blocker, stored[i];
    END IF;
    SELECT string_agg(conname || ' on ' || conrelid::regclass::text, ', ') INTO blocker
      FROM pg_constraint WHERE confrelid = to_regclass(stored[i]);
    IF blocker IS NOT NULL THEN
      RAISE EXCEPTION 'migrate_069: the foreign key(s) % reference %', blocker, stored[i];
    END IF;
  END LOOP;

  LOCK TABLE grid.crosswalk_utility_area, grid.pv_cell_weight IN SHARE ROW EXCLUSIVE MODE;   -- no other writer until the end; readers go on until the DROP

  FOR i IN 1 .. 2 LOOP
    EXECUTE format('SELECT count(*), count(DISTINCT (%s)) FROM %s', keys[i], model[i]) INTO n_rows, n_keys;
    IF n_rows = 0 OR n_rows <> n_keys THEN
      RAISE EXCEPTION 'migrate_069: % has % rows over % keys (expected one row per key, and some rows)', model[i], n_rows, n_keys;
    END IF;

    -- the row count before any write, for the closing assertions (local to this transaction)
    EXECUTE format('SELECT count(*) FROM %s', stored[i]) INTO n_stored;
    PERFORM set_config('pgdt.migrate_069_rows_' || i, n_stored::text, true);

    -- the bound on the difference, 1: the same keys both ways, and the same number of rows
    EXECUTE format('SELECT count(*) FROM ((SELECT %1$s FROM %2$s EXCEPT SELECT %1$s FROM %3$s) UNION ALL (SELECT %1$s FROM %3$s EXCEPT SELECT %1$s FROM %2$s)) k',
                   keys[i], model[i], stored[i]) INTO diff;
    IF diff <> 0 THEN
      RAISE EXCEPTION 'migrate_069: % key(s) are in one of % and % only: the difference must be zero; measure it again', diff, model[i], stored[i];
    END IF;
    IF n_stored <> n_rows THEN
      RAISE EXCEPTION 'migrate_069: % holds % rows and % % over the same keys: a duplicate in the table; measure it again', stored[i], n_stored, model[i], n_rows;
    END IF;

    -- the bound on the difference, 2: every column. The rows that differ anywhere, both directions of EXCEPT over every column
    EXECUTE format('SELECT count(*) FROM ((SELECT %1$s FROM %2$s EXCEPT SELECT %1$s FROM %3$s) UNION ALL (SELECT %1$s FROM %3$s EXCEPT SELECT %1$s FROM %2$s)) d',
                   cols[i], model[i], stored[i]) INTO last_digits;
    IF approx[i] = '' THEN
      IF last_digits <> 0 THEN
        RAISE EXCEPTION 'migrate_069: % row(s) differ between % and % in a column: the difference must be zero; measure it again', last_digits, model[i], stored[i];
      END IF;
    ELSE
      -- a row may differ only in the last digits of a value over a sum: the exact columns equal, each such value within a relative 1e-12 (a null equals only a null)
      outside := 'false';
      FOREACH col IN ARRAY string_to_array(exact[i], ', ') LOOP
        outside := outside || format(' OR s.%1$I IS DISTINCT FROM d.%1$I', col);
      END LOOP;
      FOREACH col IN ARRAY string_to_array(approx[i], ', ') LOOP
        outside := outside || format(' OR (s.%1$I IS NULL) <> (d.%1$I IS NULL) OR abs(s.%1$I - d.%1$I) > 1e-12 * greatest(abs(s.%1$I), abs(d.%1$I))', col);
      END LOOP;
      EXECUTE format('SELECT count(*) FROM %s s JOIN %s d USING (%s) WHERE %s', stored[i], model[i], keys[i], outside) INTO diff;
      IF diff <> 0 THEN
        RAISE EXCEPTION 'migrate_069: % row(s) differ between % and % beyond the last digits of a sum (an exact column, or a value by more than a relative 1e-12): the difference must be zero; measure it again', diff, model[i], stored[i];
      END IF;
    END IF;
    -- each key that differs is a row in each direction of EXCEPT (the keys and the row counts are equal), so the keys that differ are half the rows
    PERFORM set_config('pgdt.migrate_069_last_digits_' || i, (last_digits / 2)::text, true);

    -- who may read it today: kept as it is, by role, after the swap
    readers := readers || jsonb_build_object(stored[i], (
      SELECT coalesce(jsonb_agg(DISTINCT a.grantee::regrole::text), '[]'::jsonb)
        FROM pg_class c, aclexplode(c.relacl) a
       WHERE c.oid = to_regclass(stored[i]) AND a.grantee <> c.relowner AND a.privilege_type = 'SELECT' AND a.grantee <> 0));
  END LOOP;

  -- the swap
  DROP TABLE grid.crosswalk_utility_area;
  CREATE VIEW grid.crosswalk_utility_area AS
   SELECT mesh_code, utility_area
     FROM dbt_prod.crosswalk_utility_area;
  COMMENT ON VIEW grid.crosswalk_utility_area IS
    'Grid cell to utility area: the utility whose stations'' service-area polygons cover the largest share of the cell (ties to the lower name). One row per cell. Derived from grid.crosswalk_substation, which is valid because the Voronoi polygons do not overlap. A view over dbt_prod.crosswalk_utility_area, the dbt model crosswalk_utility_area (dbt/models/crosswalk_utility_area.sql) as the prod target builds it, which a manual run of the Airflow DAG pgdt_dbt does. Geometry overlaps only. migrate_069.';

  DROP TABLE grid.pv_cell_weight;
  CREATE VIEW grid.pv_cell_weight AS
   SELECT utility_area, mesh_code, cap_kw, w_cell, native_resolution, derivation, basis_source
     FROM dbt_prod.pv_cell_weight;
  COMMENT ON VIEW grid.pv_cell_weight IS
    'A 500 m cell''s share of the certified PV capacity of a utility area: the cell''s certified capacity (grid.pv_capacity_cell, residential + commercial, itself an equal split of the public FIT 1 km table: native_resolution 1km, derivation equal_split) times the area''s share of the cell (overlap / covered area), over the area total. A view over dbt_prod.pv_cell_weight, the dbt model pv_cell_weight (dbt/models/pv_cell_weight.sql) as the prod target builds it, which a manual run of the Airflow DAG pgdt_dbt does. Public data only; usage reference. migrate_069.';

  FOR i IN 1 .. 2 LOOP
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
      ('migrate_069', stored[i],
       format('replaced the table %s built by a view over %s; %s row(s), none different beyond the last digits of a floating-point value over a sum (%s key(s) differ there, within a relative 1e-12)',
              origin[i], model[i], current_setting('pgdt.migrate_069_rows_' || i), current_setting('pgdt.migrate_069_last_digits_' || i)),
       format('one writer per relation: the dbt model is the definition (decision 0049); the strangler proof that compared the model with the table %s built is retired', origin[i]));
  END LOOP;

  UPDATE metadata.table_catalog
     SET description = 'Each 500 m cell''s utility area, the utility whose service areas cover the largest share of the cell: a view over the dbt model crosswalk_utility_area as the prod target builds it, rebuilt by a manual Airflow run. The substation crosswalk''s overlaps only',
         source = 'migrate_069'
   WHERE schema_name = 'grid' AND table_name = 'crosswalk_utility_area';
  UPDATE metadata.table_catalog
     SET description = 'A 500 m cell''s share of its utility area''s certified PV capacity: a view over the dbt model pv_cell_weight as the prod target builds it, rebuilt by a manual Airflow run. Public feed-in-tariff figures and the grid only. A comparison table',
         source = 'migrate_069'
   WHERE schema_name = 'grid' AND table_name = 'pv_cell_weight';
END $$;

-- 2. the assertions, on every run
DO $$
DECLARE
  stored constant text[] := ARRAY['grid.crosswalk_utility_area', 'grid.pv_cell_weight'];
  model constant text[] := ARRAY['dbt_prod.crosswalk_utility_area', 'dbt_prod.pv_cell_weight'];
  origin constant text[] := ARRAY['migrate_027', 'migrate_033'];
  typed constant text[] := ARRAY['mesh_code text, utility_area text',
                                 'utility_area text, mesh_code text, cap_kw double precision, w_cell double precision, native_resolution text, derivation text, basis_source text'];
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
  FOR i IN 1 .. 2 LOOP
    SELECT c.relkind, c.reloptions, ro.rolsuper, c.relowner, n.nspname INTO v
      FROM pg_class c JOIN pg_roles ro ON ro.oid = c.relowner JOIN pg_namespace n ON n.oid = c.relnamespace WHERE c.oid = to_regclass(stored[i]);
    IF v.relkind IS DISTINCT FROM 'v' THEN
      RAISE EXCEPTION 'migrate_069: % is not a view (relkind %)', stored[i], v.relkind;
    END IF;
    IF NOT v.rolsuper THEN
      RAISE EXCEPTION 'migrate_069: % is not owned by a superuser, so its readers could not read dbt_prod through it', stored[i];
    END IF;
    IF v.reloptions IS NOT NULL AND EXISTS (SELECT 1 FROM unnest(v.reloptions) o WHERE o ILIKE 'security_invoker=%' AND o NOT ILIKE 'security_invoker=false') THEN
      RAISE EXCEPTION 'migrate_069: % is a security_invoker view: its readers would need a grant on dbt_prod', stored[i];
    END IF;

    -- it reads its model and nothing else; the model is dbt's materialized view
    SELECT array_agg(DISTINCT d.refobjid) INTO reads
      FROM pg_rewrite w JOIN pg_depend d ON d.objid = w.oid AND d.classid = 'pg_rewrite'::regclass AND d.refclassid = 'pg_class'::regclass
     WHERE w.ev_class = to_regclass(stored[i]) AND d.refobjid <> w.ev_class;
    IF to_regclass(model[i]) IS NULL OR reads IS DISTINCT FROM ARRAY[to_regclass(model[i])::oid] THEN
      RAISE EXCEPTION 'migrate_069: % does not read % alone', stored[i], model[i];
    END IF;
    IF (SELECT relkind FROM pg_class WHERE oid = to_regclass(model[i])) <> 'm' THEN
      RAISE EXCEPTION 'migrate_069: % is not a materialized view', model[i];
    END IF;
    IF (SELECT relowner::regrole::name FROM pg_class WHERE oid = to_regclass(model[i])) <> 'dbt_runner' THEN
      RAISE EXCEPTION 'migrate_069: % is not owned by dbt_runner', model[i];
    END IF;

    -- the columns its migration created, in order, with their types, on the view and on the model
    SELECT string_agg(a.attname || ' ' || format_type(a.atttypid, a.atttypmod), ', ' ORDER BY a.attnum) INTO cols
      FROM pg_attribute a WHERE a.attrelid = to_regclass(stored[i]) AND a.attnum > 0 AND NOT a.attisdropped;
    IF cols IS DISTINCT FROM typed[i] THEN
      RAISE EXCEPTION 'migrate_069: % has the columns (%), expected %''s (%)', stored[i], cols, origin[i], typed[i];
    END IF;
    SELECT string_agg(a.attname || ' ' || format_type(a.atttypid, a.atttypmod), ', ' ORDER BY a.attnum) INTO cols
      FROM pg_attribute a WHERE a.attrelid = to_regclass(model[i]) AND a.attnum > 0 AND NOT a.attisdropped;
    IF cols IS DISTINCT FROM typed[i] THEN
      RAISE EXCEPTION 'migrate_069: the view % and % differ in their columns or types (%)', stored[i], model[i], cols;
    END IF;

    -- no write held by anyone but the owner, nothing for PUBLIC; the model stays closed
    SELECT string_agg(DISTINCT CASE WHEN a.grantee = 0 THEN 'PUBLIC' ELSE a.grantee::regrole::text END || ':' || a.privilege_type, ' ') INTO bad
      FROM pg_class c, aclexplode(c.relacl) a
     WHERE c.oid = to_regclass(stored[i]) AND a.grantee <> c.relowner
       AND (a.grantee = 0 OR a.privilege_type IN ('INSERT', 'UPDATE', 'DELETE', 'TRUNCATE', 'REFERENCES', 'TRIGGER'));
    IF bad IS NOT NULL THEN
      RAISE EXCEPTION 'migrate_069: % grants more than SELECT, or anything to PUBLIC: %', stored[i], bad;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_class c, aclexplode(c.relacl) a WHERE c.oid = to_regclass(model[i]) AND a.grantee = 0) THEN
      RAISE EXCEPTION 'migrate_069: PUBLIC holds a privilege on %', model[i];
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
          RAISE EXCEPTION 'migrate_069: % holds SELECT on % but reads no row of it', r, stored[i];
        END IF;
      END LOOP;
    END IF;

    -- dbt_runner builds the rows and nothing more: not the view's owner nor a member of it
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dbt_runner') AND pg_has_role('dbt_runner', v.relowner, 'USAGE') THEN
      RAISE EXCEPTION 'migrate_069: dbt_runner owns % or is a member of its owner', stored[i];
    END IF;

    -- on the run that swapped, the row count as before
    EXECUTE format('SELECT count(*) FROM %s', stored[i]) INTO n_now;
    rows_before := current_setting('pgdt.migrate_069_rows_' || i, true);
    IF rows_before IS NOT NULL AND rows_before <> '' AND n_now <> rows_before::bigint THEN
      RAISE EXCEPTION 'migrate_069: % holds % rows; before the swap it held %', stored[i], n_now, rows_before;
    END IF;
    IF n_now = 0 THEN
      RAISE EXCEPTION 'migrate_069: % holds no row: trigger the DAG pgdt_dbt', stored[i];
    END IF;

    IF NOT EXISTS (SELECT 1 FROM canonical.correction_log WHERE actor = 'migrate_069' AND target = stored[i]) THEN
      RAISE EXCEPTION 'migrate_069: canonical.correction_log has no line for % from migrate_069', stored[i];
    END IF;
    IF EXISTS (SELECT 1 FROM metadata.table_catalog WHERE schema_name || '.' || table_name = stored[i] AND source IS DISTINCT FROM 'migrate_069') THEN
      RAISE EXCEPTION 'migrate_069: the catalogue row of % does not name migrate_069', stored[i];
    END IF;
  END LOOP;

  IF EXISTS (SELECT 1 FROM pg_namespace n, aclexplode(n.nspacl) a WHERE n.nspname = 'dbt_prod' AND a.grantee <> n.nspowner) THEN
    RAISE EXCEPTION 'migrate_069: a role other than dbt_runner holds a privilege on the schema dbt_prod';
  END IF;

  -- the grants of migrate_034 survive the swap: dbt_runner holds SELECT on the names it has declared (C43), and gains nothing else
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dbt_runner') THEN
    FOR i IN 1 .. 2 LOOP
      IF NOT has_table_privilege('dbt_runner', stored[i], 'SELECT') THEN
        RAISE EXCEPTION 'migrate_069: dbt_runner cannot read % (the grant of migrate_034)', stored[i];
      END IF;
    END LOOP;
    IF has_schema_privilege('dbt_runner', 'grid', 'CREATE') THEN
      RAISE EXCEPTION 'migrate_069: dbt_runner can create objects in grid';
    END IF;
  END IF;
END $$;
