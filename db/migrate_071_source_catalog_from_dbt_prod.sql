-- migrate_071: canonical.source_catalog becomes a view over the prod target's build of the dbt seed source_catalog, dbt_prod.source_catalog (2026-12-01)
--
-- Why. Backlog row 57, one catalogue (decision 0049: dbt defines a dataset). The 18 rows that say which document each src_* id of canonical.haihen_roster
-- names (T1, K1, ...) had one home in code, a literal list in dt/foundation/build_canonical_roster.py that its live build upserted, and the same page
-- addresses again in dbt/catalogue_facts.yml (utility_list_years.<utility>.link). The list now lives in dbt/seeds/source_catalog.csv, which dbt loads into
-- dbt_prod.source_catalog; the builder's block is retired in the same pull request. This file keeps the readers' name, its eight columns in the same order
-- with the same types, and their grants, and points the name at the seed. No code in the repository reads the table; people read it by SQL, and
-- canonical.haihen_roster holds its ids as text (no foreign key).
--
-- What it does, in one transaction:
--   * preconditions: dbt_prod exists and is owned by dbt_runner (migrate_061); dbt_prod.source_catalog exists as dbt loads a seed (a table owned by
--     dbt_runner, with the eight columns and types pinned below); canonical.source_catalog is still the builder's table (the same eight columns and types),
--     owned by a superuser, with no row-level security, no trigger, no view over it and no foreign key to it. A failed precondition changes nothing.
--   * the guard: the two relations hold the same 18 rows (the builder's list, and the table's count in decision 0049's inventory of 2026-11-24), equal on all
--     eight columns both ways except in six named cells, `allowed` below: the seed names no person and no lab (the naming rule, the Lead's ruling of
--     2026-12-01), so L1's kind, title and publisher, M1's title and publisher and B1's publisher are neutral descriptions of the document. Each named cell
--     must differ, and nothing else may: any other count or difference refuses, and the difference is measured again before anything is dropped.
--   * the swap: DROP TABLE canonical.source_catalog (RESTRICT); CREATE VIEW over the eight columns of dbt_prod.source_catalog; the owner is the table's owner,
--     a superuser, so the view reads dbt_prod without any grant on it and dbt_prod stays closed to every other role (migrate_061); PUBLIC revoked, every
--     write a default privilege of canonical gave the new relation revoked, SELECT granted again to exactly the roles that held it; one
--     canonical.correction_log line; the catalogue row, where there is one, names this file.
--
-- Who reloads. A manual run of the Airflow DAG pgdt_dbt builds the whole project, seeds included. The seed is configured with full_refresh false, so dbt
-- truncates dbt_prod.source_catalog and inserts the CSV again, and never drops it: a drop would end in CASCADE and take this view with it.
--
-- The firewall is unchanged: the seed reads nothing, and this file reads the two relations it compares and the catalogue.
--
-- Order. Merge the pull request that carries this file, let the Airflow clone take the merged dbt project, trigger pgdt_dbt by hand once (it loads the
-- seed), then apply this file. Refuses to run on any server but pgdt-db (the same pin as 030 to 070). Idempotent: a second run finds the view over
-- dbt_prod.source_catalog, skips the swap and still runs the assertions.
--
-- No transaction control in this file, so governance/migration_engine_reads.py can rehearse it inside a rolled-back transaction, and db/apply_migrations.py
-- runs it in one transaction with its ledger row (db/migration_txn.py).
-- Reversal: db/rollback/071_source_catalog_from_dbt_prod_before.sql (the builder's table again, filled from dbt_prod.source_catalog), run BEFORE the code of
--           this pull request is reverted.

-- 0. the refusal: only the development server
DO $$
DECLARE
  got text;
BEGIN
  SELECT system_identifier::text INTO got FROM pg_control_system();
  IF got IS DISTINCT FROM '7652183840304943142' THEN
    RAISE EXCEPTION 'migrate_071 refuses to run: this server''s system_identifier is % and pgdt-db''s is 7652183840304943142.', got;
  END IF;
END $$;

SET LOCAL lock_timeout = '10s';

-- 1. the preconditions, the guard and the swap. A second run finds the view over dbt_prod and goes straight to the assertions.
DO $$
DECLARE
  -- the builder's columns of canonical.source_catalog, in order, with their types: the readers' shape, kept by the view
  typed constant text := 'source_id text, kind text, title text, publisher text, doc_date date, url text, local_path text, note text';
  pinned constant bigint := 18;
  -- the cells the seed rewords on purpose, as source_id.column; every other cell is equal
  allowed constant text[] := ARRAY['L1.kind', 'L1.title', 'L1.publisher', 'M1.title', 'M1.publisher', 'B1.publisher'];
  kind_ "char";
  owner_ name;
  owner_super boolean;
  reads text;
  cols text;
  blocker text;
  n_seed bigint;
  n_ids bigint;
  n_stored bigint;
  rows_differ bigint;
  cells_differ bigint;
  readers text[];
  writers text[];
  r text;
BEGIN
  SELECT ro.rolname INTO owner_ FROM pg_namespace n JOIN pg_roles ro ON ro.oid = n.nspowner WHERE n.nspname = 'dbt_prod';
  IF owner_ IS DISTINCT FROM 'dbt_runner' THEN
    RAISE EXCEPTION 'migrate_071: dbt_prod is owned by % (expected dbt_runner): apply migrate_061 first', coalesce(owner_, 'nobody: it does not exist');
  END IF;
  IF to_regclass('dbt_prod.source_catalog') IS NULL THEN
    RAISE EXCEPTION 'migrate_071: dbt_prod.source_catalog does not exist: trigger the DAG pgdt_dbt by hand once after the pull request of this file merged, then apply';
  END IF;
  SELECT c.relkind, c.relowner::regrole::name INTO kind_, owner_ FROM pg_class c WHERE c.oid = 'dbt_prod.source_catalog'::regclass;
  IF kind_ <> 'r' OR owner_ <> 'dbt_runner' THEN
    RAISE EXCEPTION 'migrate_071: dbt_prod.source_catalog is relkind % owned by % (expected the table dbt_runner loads from the seed)', kind_, owner_;
  END IF;
  PERFORM 1 FROM dbt_prod.source_catalog LIMIT 1;              -- holds ACCESS SHARE to the end: no seed load can truncate it before the swap is done
  SELECT string_agg(a.attname || ' ' || format_type(a.atttypid, a.atttypmod), ', ' ORDER BY a.attnum) INTO cols
    FROM pg_attribute a WHERE a.attrelid = 'dbt_prod.source_catalog'::regclass AND a.attnum > 0 AND NOT a.attisdropped;
  IF cols IS DISTINCT FROM typed THEN
    RAISE EXCEPTION 'migrate_071: dbt_prod.source_catalog has the columns (%), expected the builder''s (%)', cols, typed;
  END IF;

  IF to_regclass('canonical.source_catalog') IS NULL THEN
    RAISE EXCEPTION 'migrate_071: canonical.source_catalog does not exist';
  END IF;
  SELECT c.relkind INTO kind_ FROM pg_class c WHERE c.oid = 'canonical.source_catalog'::regclass;
  IF kind_ = 'v' THEN
    SELECT string_agg(DISTINCT d.refobjid::regclass::text, ', ') INTO reads
      FROM pg_rewrite w JOIN pg_depend d ON d.objid = w.oid AND d.classid = 'pg_rewrite'::regclass AND d.refclassid = 'pg_class'::regclass
     WHERE w.ev_class = 'canonical.source_catalog'::regclass AND d.refobjid <> w.ev_class;
    IF reads = 'dbt_prod.source_catalog' THEN
      RAISE NOTICE 'migrate_071: canonical.source_catalog is already the view over dbt_prod.source_catalog';
      RETURN;
    END IF;
    RAISE EXCEPTION 'migrate_071: canonical.source_catalog is a view over % (expected the builder''s table, or this file''s view)', coalesce(reads, 'nothing');
  END IF;
  IF kind_ IS DISTINCT FROM 'r' THEN
    RAISE EXCEPTION 'migrate_071: canonical.source_catalog is neither the builder''s table nor the view of this file (relkind %)', kind_;
  END IF;

  SELECT ro.rolsuper, c.relowner::regrole::name INTO owner_super, owner_
    FROM pg_class c JOIN pg_roles ro ON ro.oid = c.relowner WHERE c.oid = 'canonical.source_catalog'::regclass;
  IF NOT owner_super THEN
    RAISE EXCEPTION 'migrate_071: canonical.source_catalog is owned by %, which is not a superuser; the view would need a grant on dbt_prod', owner_;
  END IF;
  SELECT string_agg(a.attname || ' ' || format_type(a.atttypid, a.atttypmod), ', ' ORDER BY a.attnum) INTO cols
    FROM pg_attribute a WHERE a.attrelid = 'canonical.source_catalog'::regclass AND a.attnum > 0 AND NOT a.attisdropped;
  IF cols IS DISTINCT FROM typed THEN
    RAISE EXCEPTION 'migrate_071: canonical.source_catalog has the columns (%), the builder created (%)', cols, typed;
  END IF;

  -- what a view cannot carry over, and what DROP would take with it: refused, not dropped
  IF (SELECT relrowsecurity FROM pg_class WHERE oid = 'canonical.source_catalog'::regclass) THEN
    RAISE EXCEPTION 'migrate_071: canonical.source_catalog has row-level security, which a view over dbt_prod would not keep';
  END IF;
  SELECT string_agg(t.tgname, ', ') INTO blocker FROM pg_trigger t WHERE t.tgrelid = 'canonical.source_catalog'::regclass AND NOT t.tgisinternal;
  IF blocker IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_071: canonical.source_catalog has the trigger(s) %', blocker;
  END IF;
  SELECT string_agg(DISTINCT w.ev_class::regclass::text, ', ') INTO blocker
    FROM pg_depend d JOIN pg_rewrite w ON w.oid = d.objid AND d.classid = 'pg_rewrite'::regclass
   WHERE d.refclassid = 'pg_class'::regclass AND d.refobjid = 'canonical.source_catalog'::regclass AND w.ev_class <> d.refobjid;
  IF blocker IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_071: % depend(s) on canonical.source_catalog: a DROP would stop on it', blocker;
  END IF;
  SELECT string_agg(conname || ' on ' || conrelid::regclass::text, ', ') INTO blocker
    FROM pg_constraint WHERE confrelid = 'canonical.source_catalog'::regclass;
  IF blocker IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_071: the foreign key(s) % reference canonical.source_catalog', blocker;
  END IF;

  LOCK TABLE canonical.source_catalog IN SHARE ROW EXCLUSIVE MODE;   -- no other writer until the end; readers go on until the DROP

  -- the guard: the same rows at the pinned count, equal on every cell both ways once each row's named cells are set aside (the row as jsonb, less those keys), and each named cell different
  SELECT count(*), count(DISTINCT source_id) INTO n_seed, n_ids FROM dbt_prod.source_catalog;
  SELECT count(*) INTO n_stored FROM canonical.source_catalog;
  IF n_seed <> pinned OR n_ids <> pinned OR n_stored <> pinned THEN
    RAISE EXCEPTION 'migrate_071: dbt_prod.source_catalog holds % rows over % ids and canonical.source_catalog % rows (expected % each): measure it again',
      n_seed, n_ids, n_stored, pinned;
  END IF;
  SELECT count(*) INTO rows_differ FROM (
    (SELECT to_jsonb(d) - ARRAY(SELECT split_part(n.cell, '.', 2) FROM unnest(allowed) n(cell) WHERE split_part(n.cell, '.', 1) = d.source_id) FROM dbt_prod.source_catalog d
     EXCEPT
     SELECT to_jsonb(c) - ARRAY(SELECT split_part(n.cell, '.', 2) FROM unnest(allowed) n(cell) WHERE split_part(n.cell, '.', 1) = c.source_id) FROM canonical.source_catalog c)
    UNION ALL
    (SELECT to_jsonb(c) - ARRAY(SELECT split_part(n.cell, '.', 2) FROM unnest(allowed) n(cell) WHERE split_part(n.cell, '.', 1) = c.source_id) FROM canonical.source_catalog c
     EXCEPT
     SELECT to_jsonb(d) - ARRAY(SELECT split_part(n.cell, '.', 2) FROM unnest(allowed) n(cell) WHERE split_part(n.cell, '.', 1) = d.source_id) FROM dbt_prod.source_catalog d)) x;
  IF rows_differ <> 0 THEN
    RAISE EXCEPTION 'migrate_071: % row(s) differ between dbt_prod.source_catalog and canonical.source_catalog outside the named cells: the difference must be zero; measure it again', rows_differ;
  END IF;
  SELECT count(*) INTO cells_differ
    FROM unnest(allowed) a(cell)
    JOIN dbt_prod.source_catalog p ON p.source_id = split_part(a.cell, '.', 1)
    JOIN canonical.source_catalog t ON t.source_id = p.source_id
   WHERE (to_jsonb(p) -> split_part(a.cell, '.', 2)) IS DISTINCT FROM (to_jsonb(t) -> split_part(a.cell, '.', 2));
  IF cells_differ <> cardinality(allowed) THEN
    RAISE EXCEPTION 'migrate_071: % of the % named cells differ (expected all of them): the table or the seed is not the state this file was written for; measure it again',
      cells_differ, cardinality(allowed);
  END IF;

  -- who may read it today: kept as it is, by role, after the swap
  SELECT coalesce(array_agg(DISTINCT a.grantee::regrole::text), ARRAY[]::text[]) INTO readers
    FROM pg_class c, aclexplode(c.relacl) a
   WHERE c.oid = 'canonical.source_catalog'::regclass AND a.grantee <> c.relowner AND a.privilege_type = 'SELECT' AND a.grantee <> 0;

  DROP TABLE canonical.source_catalog;
  CREATE VIEW canonical.source_catalog AS
   SELECT source_id, kind, title, publisher, doc_date, url, local_path, note
     FROM dbt_prod.source_catalog;
  EXECUTE format('ALTER VIEW canonical.source_catalog OWNER TO %I', owner_);

  COMMENT ON VIEW canonical.source_catalog IS
    'The documents the register''s values rest on, one row per source id held by the src_* columns of canonical.haihen_roster. A view over dbt_prod.source_catalog, the dbt seed dbt/seeds/source_catalog.csv as a manual run of the Airflow DAG pgdt_dbt loads it. migrate_071.';
  REVOKE ALL ON canonical.source_catalog FROM PUBLIC;

  -- canonical's default privileges may give a role writes on every new relation: no one but the owner keeps a write on the view
  SELECT coalesce(array_agg(DISTINCT a.grantee::regrole::text), ARRAY[]::text[]) INTO writers
    FROM pg_class c, aclexplode(c.relacl) a
   WHERE c.oid = 'canonical.source_catalog'::regclass AND a.grantee <> c.relowner AND a.grantee <> 0
     AND a.privilege_type IN ('INSERT', 'UPDATE', 'DELETE', 'TRUNCATE', 'REFERENCES', 'TRIGGER');
  FOREACH r IN ARRAY writers LOOP
    EXECUTE format('REVOKE INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER ON canonical.source_catalog FROM %I', r);
  END LOOP;
  FOREACH r IN ARRAY readers LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
      EXECUTE format('GRANT SELECT ON canonical.source_catalog TO %I', r);
    END IF;
  END LOOP;

  INSERT INTO canonical.correction_log (actor, target, action, reason) VALUES
    ('migrate_071', 'canonical.source_catalog',
     format('replaced the builder''s table by a view over dbt_prod.source_catalog; %s row(s); the named cell(s) %s reworded; no other difference', n_seed, array_to_string(allowed, ', ')),
     'one writer per relation: the dbt seed dbt/seeds/source_catalog.csv is the one home of the rows (decision 0049, backlog row 57); the builder''s list in dt/foundation/build_canonical_roster.py is retired');

  UPDATE metadata.table_catalog
     SET description = 'The documents the register''s values rest on, one row per src_* id: a view over the dbt seed source_catalog as the prod target loads it',
         source = 'migrate_071'
   WHERE schema_name = 'canonical' AND table_name = 'source_catalog';
END $$;

-- 2. the assertions, on every run
DO $$
DECLARE
  typed constant text := 'source_id text, kind text, title text, publisher text, doc_date date, url text, local_path text, note text';
  v record;
  bad text;
  cols text;
  prod_cols text;
  r text;
  seen boolean;
BEGIN
  SELECT c.relkind, c.reloptions, ro.rolsuper, c.relowner INTO v
    FROM pg_class c JOIN pg_roles ro ON ro.oid = c.relowner WHERE c.oid = 'canonical.source_catalog'::regclass;
  IF v.relkind <> 'v' THEN
    RAISE EXCEPTION 'migrate_071: canonical.source_catalog is not a view (relkind %)', v.relkind;
  END IF;
  IF NOT v.rolsuper THEN
    RAISE EXCEPTION 'migrate_071: canonical.source_catalog is not owned by a superuser, so its readers could not read dbt_prod through it';
  END IF;
  IF v.reloptions IS NOT NULL AND EXISTS (SELECT 1 FROM unnest(v.reloptions) o WHERE o ILIKE 'security_invoker=%' AND o NOT ILIKE 'security_invoker=false') THEN
    RAISE EXCEPTION 'migrate_071: canonical.source_catalog is a security_invoker view: its readers would need a grant on dbt_prod';
  END IF;

  -- it reads dbt_prod.source_catalog and nothing else
  SELECT string_agg(DISTINCT d.refobjid::regclass::text, ', ') INTO bad
    FROM pg_rewrite w JOIN pg_depend d ON d.objid = w.oid AND d.classid = 'pg_rewrite'::regclass AND d.refclassid = 'pg_class'::regclass
   WHERE w.ev_class = 'canonical.source_catalog'::regclass AND d.refobjid <> w.ev_class;
  IF bad IS DISTINCT FROM 'dbt_prod.source_catalog' THEN
    RAISE EXCEPTION 'migrate_071: canonical.source_catalog reads % (expected dbt_prod.source_catalog alone)', coalesce(bad, 'nothing');
  END IF;

  SELECT string_agg(a.attname || ' ' || format_type(a.atttypid, a.atttypmod), ', ' ORDER BY a.attnum) INTO cols
    FROM pg_attribute a WHERE a.attrelid = 'canonical.source_catalog'::regclass AND a.attnum > 0 AND NOT a.attisdropped;
  SELECT string_agg(a.attname || ' ' || format_type(a.atttypid, a.atttypmod), ', ' ORDER BY a.attnum) INTO prod_cols
    FROM pg_attribute a WHERE a.attrelid = 'dbt_prod.source_catalog'::regclass AND a.attnum > 0 AND NOT a.attisdropped;
  IF cols IS DISTINCT FROM typed OR prod_cols IS DISTINCT FROM typed THEN
    RAISE EXCEPTION 'migrate_071: the view has (%) and dbt_prod.source_catalog (%), expected the builder''s (%)', cols, prod_cols, typed;
  END IF;

  -- no write held by anyone but the owner, nothing for PUBLIC; dbt_prod and its relation stay closed
  SELECT string_agg(DISTINCT CASE WHEN a.grantee = 0 THEN 'PUBLIC' ELSE a.grantee::regrole::text END || ':' || a.privilege_type, ' ') INTO bad
    FROM pg_class c, aclexplode(c.relacl) a
   WHERE c.oid = 'canonical.source_catalog'::regclass AND a.grantee <> c.relowner
     AND (a.grantee = 0 OR a.privilege_type IN ('INSERT', 'UPDATE', 'DELETE', 'TRUNCATE', 'REFERENCES', 'TRIGGER'));
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_071: canonical.source_catalog grants more than SELECT, or anything to PUBLIC: %', bad;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_class c, aclexplode(c.relacl) a WHERE c.oid = 'dbt_prod.source_catalog'::regclass AND a.grantee = 0) THEN
    RAISE EXCEPTION 'migrate_071: PUBLIC holds a privilege on dbt_prod.source_catalog';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_namespace n, aclexplode(n.nspacl) a WHERE n.nspname = 'dbt_prod' AND a.grantee <> n.nspowner) THEN
    RAISE EXCEPTION 'migrate_071: a role other than dbt_runner holds a privilege on the schema dbt_prod';
  END IF;

  -- readable, not only granted: every role that holds SELECT and has USAGE on canonical reads a row as itself
  FOR r IN SELECT DISTINCT a.grantee::regrole::text FROM pg_class c, aclexplode(c.relacl) a
            WHERE c.oid = 'canonical.source_catalog'::regclass AND a.grantee <> c.relowner AND a.grantee <> 0 AND a.privilege_type = 'SELECT'
              AND has_schema_privilege(a.grantee, 'canonical', 'USAGE') LOOP
    EXECUTE format('SET LOCAL ROLE %I', r);
    EXECUTE 'SELECT EXISTS (SELECT 1 FROM canonical.source_catalog)' INTO seen;
    RESET ROLE;
    IF NOT seen THEN
      RAISE EXCEPTION 'migrate_071: % holds SELECT on canonical.source_catalog but reads no row of it', r;
    END IF;
  END LOOP;

  -- dbt_runner loads the rows and nothing more: not the view's owner nor a member of it, no CREATE in canonical
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dbt_runner') THEN
    IF pg_has_role('dbt_runner', v.relowner, 'USAGE') THEN
      RAISE EXCEPTION 'migrate_071: dbt_runner owns canonical.source_catalog or is a member of its owner';
    END IF;
    IF has_schema_privilege('dbt_runner', 'canonical', 'CREATE') THEN
      RAISE EXCEPTION 'migrate_071: dbt_runner can create objects in canonical';
    END IF;
  END IF;

  IF NOT EXISTS (SELECT 1 FROM canonical.source_catalog) THEN
    RAISE EXCEPTION 'migrate_071: canonical.source_catalog holds no row: trigger the DAG pgdt_dbt, which loads the seed';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM canonical.correction_log WHERE actor = 'migrate_071' AND target = 'canonical.source_catalog') THEN
    RAISE EXCEPTION 'migrate_071: canonical.correction_log has no line for migrate_071';
  END IF;
END $$;
