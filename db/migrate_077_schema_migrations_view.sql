-- migrate_077: metadata.schema_migrations becomes a view over Flyway's history (decision 0064, point 3; issue #550, slice 3 of #478)
--
-- Why. Decision 0064 hands the warehouse's migrations to Flyway, which records them in metadata.flyway_schema_history. Every reader of the ledger
-- asks metadata.schema_migrations (governance/check_contracts.py, db/apply_migrations.py, the rollbacks under db/rollback/), so that name stays and
-- becomes a view with the table's six columns. Nothing that reads it changes.
--
-- What it does:
--   * renames the table metadata.schema_migrations to metadata.schema_migrations_before_flyway: the history up to the baseline (072), kept as it is;
--   * creates the view metadata.schema_migrations (version, filename, sha256, applied_at, applied_by, note): the rows of that table, then Flyway's
--     successful versioned SQL rows (type SQL, success true, a version): version zero-padded to three digits, filename from script, sha256 null
--     (Flyway keeps its own checksum, not a sha256), applied_at from installed_on (a timestamp without time zone, read in the session's zone),
--     applied_by from installed_by, note from description. Flyway's BASELINE row is not a migration and is not shown;
--   * an INSTEAD OF DELETE trigger, so the files under db/rollback/ keep working unchanged (they are records and are not edited): a DELETE of a row
--     of the history table deletes it there; a DELETE of a Flyway row is refused, because Flyway Community has no undo: a reversal is a new
--     migration. INSERT and UPDATE through the view are refused by PostgreSQL itself (a UNION view is not updatable and has no trigger for them),
--     so db/apply_migrations.py, whose ledger row is an INSERT, can no longer apply a file once this one is in: Flyway applies them;
--   * SELECT on the view for every role that holds SELECT on the table, as the migrations grant it: student_ro, researcher_rw and pi_admin
--     (db/init/03_roles.sql: every table of metadata, and the superuser's default privileges there), pgdt_platform (migrate_018, every table of
--     metadata) and pgdt_ci_ro (migrate_072, every table of metadata). This file grants no write on the view (the default privileges of metadata
--     give researcher_rw and pi_admin the writes they hold on the table, db/init/03_roles.sql); the renamed table keeps its own grants.
--     The closing assertions also check, from the catalogue, that every role that can read the table can read the view.
--
-- Who runs it. Flyway, as pgdt_migrator (db/flyway/migrate.py), after db/flyway/handover_warehouse.sql gave pgdt_migrator the schema metadata and the
-- table, and after the baseline (072) created metadata.flyway_schema_history. The view and the function belong to the role that runs this file, the
-- table's owner. Not for db/apply_migrations.py: its ledger insert, appended to this file, would be refused by the view this file makes.
--
-- Lock. The rename takes ACCESS EXCLUSIVE on the table; lock_timeout makes the migration fail, not queue, if a session holds it.
--
-- Needs: the table of migrate_000 with its six columns; no relation named metadata.schema_migrations_before_flyway; Flyway's history table. It
-- refuses to run on any server but the warehouse of record, pgdt-db on ESI (system_identifier 7715257019992313899, the pin of dbt/dbt_project.yml).
-- Ends with assertions: a view with the six columns in order, the table with every row it had, the view's rows the table's and Flyway's with each
-- version once, the trigger, a DELETE of a history row that works and of a Flyway row that is refused (both rolled back), not insertable, and the
-- grants.
--
-- No transaction control in this file: Flyway runs it in one transaction with its history row.
-- Reversal (no Flyway row may be lost: run it only while metadata.flyway_schema_history holds no row above the baseline but this one's, then
--           delete this one's row there):
--   DROP VIEW metadata.schema_migrations;  DROP FUNCTION metadata.schema_migrations_delete();
--   ALTER TABLE metadata.schema_migrations_before_flyway RENAME TO schema_migrations;

-- 0. the refusal: only the warehouse of record
DO $$
DECLARE
  got text;
BEGIN
  SELECT system_identifier::text INTO got FROM pg_control_system();
  IF got IS DISTINCT FROM '7715257019992313899' THEN
    RAISE EXCEPTION 'migrate_077 refuses to run: this server''s system_identifier is % and pgdt-db''s is 7715257019992313899.', got;
  END IF;
END $$;

SET LOCAL lock_timeout = '10s';

-- 1. the preconditions: the ledger is still migrate_000's table with its six columns, the new name is free, Flyway's history exists; the row count is kept
DO $$
DECLARE
  cols text[];
  n bigint;
BEGIN
  IF to_regclass('metadata.schema_migrations') IS NULL THEN
    RAISE EXCEPTION 'migrate_077: metadata.schema_migrations does not exist (migrate_000 has not been applied)';
  END IF;
  IF (SELECT relkind FROM pg_class WHERE oid = 'metadata.schema_migrations'::regclass) <> 'r' THEN
    RAISE EXCEPTION 'migrate_077: metadata.schema_migrations is not a table; it has already been replaced';
  END IF;
  SELECT array_agg(attname::text ORDER BY attnum) INTO cols FROM pg_attribute
   WHERE attrelid = 'metadata.schema_migrations'::regclass AND attnum > 0 AND NOT attisdropped;
  IF cols IS DISTINCT FROM ARRAY['version', 'filename', 'sha256', 'applied_at', 'applied_by', 'note'] THEN
    RAISE EXCEPTION 'migrate_077: metadata.schema_migrations has the columns %, not migrate_000''s six', cols;
  END IF;
  IF to_regclass('metadata.schema_migrations_before_flyway') IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_077: metadata.schema_migrations_before_flyway already exists';
  END IF;
  IF to_regclass('metadata.flyway_schema_history') IS NULL THEN
    RAISE EXCEPTION 'migrate_077: metadata.flyway_schema_history does not exist (Flyway has not been baselined on this server)';
  END IF;
  SELECT count(*) INTO n FROM metadata.schema_migrations;
  PERFORM set_config('migrate_077.rows', n::text, true);
END $$;

-- 2. the history up to the baseline keeps its rows under its new name
ALTER TABLE metadata.schema_migrations RENAME TO schema_migrations_before_flyway;
COMMENT ON TABLE metadata.schema_migrations_before_flyway IS
  'The migrations applied by db/apply_migrations.py, up to Flyway''s baseline (072). Read through the view metadata.schema_migrations, which adds Flyway''s rows (decision 0064). migrate_077.';

-- 3. the view every reader asks
CREATE VIEW metadata.schema_migrations AS
  SELECT b.version, b.filename, b.sha256, b.applied_at, b.applied_by, b.note
    FROM metadata.schema_migrations_before_flyway b
  UNION ALL
  SELECT CASE WHEN length(f.version) < 3 THEN lpad(f.version, 3, '0') ELSE f.version END::text,
         f.script::text,
         NULL::text,
         f.installed_on::timestamptz,
         f.installed_by::text,
         f.description::text
    FROM metadata.flyway_schema_history f
   WHERE f.type = 'SQL' AND f.success AND f.version IS NOT NULL;

COMMENT ON VIEW metadata.schema_migrations IS
  'The migration ledger: the rows of metadata.schema_migrations_before_flyway (up to the baseline, 072), then Flyway''s successful versioned SQL migrations (sha256 null). DELETE removes a row of the history table and refuses a Flyway row: a reversal is a new migration. decision 0064, migrate_077.';

-- 4. a DELETE through the view: a history row goes, a Flyway row is refused
CREATE FUNCTION metadata.schema_migrations_delete() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $f$
BEGIN
  DELETE FROM metadata.schema_migrations_before_flyway
   WHERE version = OLD.version AND filename = OLD.filename AND applied_at = OLD.applied_at;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'metadata.schema_migrations: version % was applied by Flyway, which has no undo; a reversal is a new migration', OLD.version;
  END IF;
  RETURN OLD;
END
$f$;

CREATE TRIGGER schema_migrations_delete INSTEAD OF DELETE ON metadata.schema_migrations
  FOR EACH ROW EXECUTE FUNCTION metadata.schema_migrations_delete();

-- 5. who reads it: the roles that read the table, as the migrations grant it (a role that does not exist here gets no grant, and a NOTICE)
DO $$
DECLARE
  r text;
BEGIN
  FOREACH r IN ARRAY ARRAY['student_ro', 'researcher_rw', 'pi_admin', 'pgdt_platform', 'pgdt_ci_ro'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
      EXECUTE format('GRANT SELECT ON metadata.schema_migrations TO %I', r);
    ELSE
      RAISE NOTICE 'migrate_077: the role % does not exist here; no grant', r;
    END IF;
  END LOOP;
END $$;

-- 6. the assertions
DO $$
DECLARE
  cols text[];
  bad text;
  before_rows bigint := current_setting('migrate_077.rows')::bigint;
  n bigint;
  flyway_rows bigint;
  probe text;
  deleted boolean := false;
  refused boolean := false;
BEGIN
  IF (SELECT relkind FROM pg_class WHERE oid = to_regclass('metadata.schema_migrations')) IS DISTINCT FROM 'v' THEN
    RAISE EXCEPTION 'migrate_077: metadata.schema_migrations is not a view';
  END IF;
  SELECT array_agg(a.attname || ' ' || format_type(a.atttypid, a.atttypmod) ORDER BY a.attnum) INTO cols FROM pg_attribute a
   WHERE a.attrelid = 'metadata.schema_migrations'::regclass AND a.attnum > 0 AND NOT a.attisdropped;
  IF cols IS DISTINCT FROM ARRAY['version text', 'filename text', 'sha256 text', 'applied_at timestamp with time zone', 'applied_by text', 'note text'] THEN
    RAISE EXCEPTION 'migrate_077: the view has the columns %, not the table''s six', cols;
  END IF;

  SELECT count(*) INTO n FROM metadata.schema_migrations_before_flyway;
  IF n <> before_rows THEN
    RAISE EXCEPTION 'migrate_077: the history table holds % rows, the ledger held %', n, before_rows;
  END IF;
  SELECT count(*) INTO flyway_rows FROM metadata.flyway_schema_history WHERE type = 'SQL' AND success AND version IS NOT NULL;
  SELECT count(*) INTO n FROM metadata.schema_migrations;
  IF n <> before_rows + flyway_rows THEN
    RAISE EXCEPTION 'migrate_077: the view shows % rows, not the % of the history table and the % of Flyway', n, before_rows, flyway_rows;
  END IF;
  SELECT string_agg(version, ', ') INTO bad FROM (SELECT version FROM metadata.schema_migrations GROUP BY version HAVING count(*) > 1) d;
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_077: these versions are both in the history table and in Flyway''s: %', bad;
  END IF;

  IF NOT EXISTS (SELECT 1 FROM pg_trigger t WHERE t.tgrelid = 'metadata.schema_migrations'::regclass AND t.tgname = 'schema_migrations_delete'
                    AND NOT t.tgisinternal AND t.tgfoid = 'metadata.schema_migrations_delete()'::regprocedure) THEN
    RAISE EXCEPTION 'migrate_077: the INSTEAD OF DELETE trigger is missing';
  END IF;
  IF (SELECT is_insertable_into FROM information_schema.tables WHERE table_schema = 'metadata' AND table_name = 'schema_migrations') <> 'NO'
     OR (SELECT is_trigger_insertable_into || is_trigger_updatable FROM information_schema.views WHERE table_schema = 'metadata' AND table_name = 'schema_migrations') <> 'NONO'
     OR (SELECT is_trigger_deletable FROM information_schema.views WHERE table_schema = 'metadata' AND table_name = 'schema_migrations') <> 'YES' THEN
    RAISE EXCEPTION 'migrate_077: the view takes INSERT or UPDATE, or no DELETE';
  END IF;

  -- a DELETE of the newest history row removes it from the table (rolled back by the exception that ends the sub-block)
  SELECT max(version) INTO probe FROM metadata.schema_migrations_before_flyway;
  IF probe IS NOT NULL THEN
    <<delete_probe>>
    BEGIN
      DELETE FROM metadata.schema_migrations WHERE version = probe;
      deleted := NOT EXISTS (SELECT 1 FROM metadata.schema_migrations_before_flyway WHERE version = probe);
      RAISE EXCEPTION 'probe-delete-done';
    EXCEPTION WHEN raise_exception THEN
      IF SQLERRM <> 'probe-delete-done' THEN
        deleted := false;
      END IF;
    END delete_probe;
    IF NOT deleted THEN
      RAISE EXCEPTION 'migrate_077: a DELETE of version % through the view did not remove it from the history table', probe;
    END IF;
  END IF;
  -- a DELETE of a Flyway row is refused by the trigger (only its own message counts)
  SELECT max(version) INTO probe FROM metadata.flyway_schema_history WHERE type = 'SQL' AND success AND version IS NOT NULL;
  IF probe IS NOT NULL THEN
    probe := CASE WHEN length(probe) < 3 THEN lpad(probe, 3, '0') ELSE probe END;
    <<flyway_probe>>
    BEGIN
      DELETE FROM metadata.schema_migrations WHERE version = probe AND sha256 IS NULL;
      RAISE EXCEPTION 'probe-flyway-delete-accepted';
    EXCEPTION WHEN raise_exception THEN
      refused := (SQLERRM LIKE 'metadata.schema_migrations: version % was applied by Flyway%');
    END flyway_probe;
    IF NOT refused THEN
      RAISE EXCEPTION 'migrate_077: a DELETE of Flyway''s version % through the view was not refused', probe;
    END IF;
  END IF;
  IF (SELECT count(*) FROM metadata.schema_migrations_before_flyway) <> before_rows THEN
    RAISE EXCEPTION 'migrate_077: a probe changed the history table';
  END IF;

  -- the grants: each role of the migrations that exists here, and every role that can read the table, can read the view; pgdt_ci_ro writes nothing
  SELECT string_agg(r, ', ') INTO bad FROM unnest(ARRAY['student_ro', 'researcher_rw', 'pi_admin', 'pgdt_platform', 'pgdt_ci_ro']) r
   WHERE EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) AND NOT has_table_privilege(r, 'metadata.schema_migrations', 'SELECT');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_077: these roles cannot read the view: %', bad;
  END IF;
  SELECT string_agg(rolname, ', ') INTO bad FROM pg_roles
   WHERE rolname !~ '^pg_' AND has_table_privilege(oid, 'metadata.schema_migrations_before_flyway', 'SELECT')
     AND NOT has_table_privilege(oid, 'metadata.schema_migrations', 'SELECT');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_077: these roles can read the history table and not the view: %', bad;
  END IF;
  IF has_table_privilege('pgdt_ci_ro', 'metadata.schema_migrations', 'INSERT,UPDATE,DELETE,TRUNCATE') THEN
    RAISE EXCEPTION 'migrate_077: pgdt_ci_ro can write metadata.schema_migrations';
  END IF;
END $$;
