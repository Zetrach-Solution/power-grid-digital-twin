-- migrate_pub_012: metadata.schema_migrations of pgdt_pub becomes a view over Flyway's history (decision 0064, point 3; issue #550, slice 3 of #478)
--
-- Why. Decision 0064 hands pgdt_pub's migrations to Flyway, which records them in metadata.flyway_schema_history. The readers of the ledger
-- (db/pub/apply_pub.py, db/pub/make_snapshot.py, db/pub/archive_pub.py, db/pub/restore_drill.py) ask metadata.schema_migrations, so that name stays
-- and becomes a view with the table's four columns. The same change as the warehouse's migrate_077.
--
-- What it does:
--   * renames the table metadata.schema_migrations to metadata.schema_migrations_before_flyway: the history up to the baseline (pub_011);
--   * creates the view metadata.schema_migrations (version, filename, sha256, applied_at): the rows of that table, then Flyway's successful
--     versioned SQL rows (type SQL, success true, a version), version written pub_NNN as db/pub/apply_pub.py's version_of writes it (Flyway's
--     version, zero-padded to three digits, after "pub_"), filename from script, sha256 null (Flyway keeps its own checksum, not a sha256),
--     applied_at from installed_on (a timestamp without time zone, read in the session's zone). Flyway's BASELINE row is not shown;
--   * an INSTEAD OF DELETE trigger: a DELETE of a row of the history table deletes it there (the reversal lines of pub_002 to pub_011 keep
--     working); a DELETE of a Flyway row is refused, because Flyway Community has no undo: a reversal is a new migration. INSERT and UPDATE
--     through the view are refused by PostgreSQL itself, so db/apply_pub.py, whose ledger row is an INSERT, can no longer apply a file: Flyway does.
--   * no grant: no migration grants any role SELECT on the table (migrate_pub_003 and db/pub/grants.yml name it for no role; its readers are the
--     administrative role), so the view, like the table, is its owner's. The closing assertions check that every role that can read the table can
--     read the view.
--   The objects belong to pub_owner, as every object of pgdt_pub does (migrate_pub_001): pub_owner reads Flyway's history (SELECT granted here by
--   its owner, pgdt_migrator, the role that runs this file) and owns the view and the trigger function.
--
-- Who runs it. Flyway, as pgdt_migrator (db/flyway/migrate.py), after db/flyway/handover_pub.sql made pgdt_migrator a member of pub_owner, and after
-- the baseline (pub_011) created metadata.flyway_schema_history. Not for db/pub/apply_pub.py: its ledger insert would be refused by the view.
--
-- Lock. The rename takes ACCESS EXCLUSIVE on the table; lock_timeout makes the migration fail, not queue, if a session holds it.
--
-- It runs only in the database pgdt_pub. Ends with assertions: a view with the four columns in order, owned by pub_owner, the table with every row it
-- had, the view's rows the table's and Flyway's with each version once, the trigger, a DELETE of a history row that works and of a Flyway row that
-- is refused (both rolled back), not insertable, and the grants.
--
-- No transaction control in this file: Flyway runs it in one transaction with its history row.
-- Reversal (no Flyway row may be lost: run it only while metadata.flyway_schema_history holds no row above the baseline but this one's, then
--           delete this one's row there):
--   DROP VIEW metadata.schema_migrations;  DROP FUNCTION metadata.schema_migrations_delete();
--   ALTER TABLE metadata.schema_migrations_before_flyway RENAME TO schema_migrations;  REVOKE SELECT ON metadata.flyway_schema_history FROM pub_owner;

-- 0. the refusal: this is the publication database and nothing else
DO $$
BEGIN
  IF current_database() <> 'pgdt_pub' THEN
    RAISE EXCEPTION 'migrate_pub_012 refuses to run in database %: it runs only in pgdt_pub', current_database();
  END IF;
END $$;

SET LOCAL lock_timeout = '10s';

-- 1. the preconditions: the ledger is still migrate_pub_001's table with its four columns, the new name is free, Flyway's history exists; the row count is kept
DO $$
DECLARE
  cols text[];
  n bigint;
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'pub_owner') THEN
    RAISE EXCEPTION 'migrate_pub_012: the role pub_owner does not exist (migrate_pub_001 has not been applied)';
  END IF;
  IF to_regclass('metadata.schema_migrations') IS NULL THEN
    RAISE EXCEPTION 'migrate_pub_012: metadata.schema_migrations does not exist (migrate_pub_001 has not been applied)';
  END IF;
  IF (SELECT relkind FROM pg_class WHERE oid = 'metadata.schema_migrations'::regclass) <> 'r' THEN
    RAISE EXCEPTION 'migrate_pub_012: metadata.schema_migrations is not a table; it has already been replaced';
  END IF;
  SELECT array_agg(attname::text ORDER BY attnum) INTO cols FROM pg_attribute
   WHERE attrelid = 'metadata.schema_migrations'::regclass AND attnum > 0 AND NOT attisdropped;
  IF cols IS DISTINCT FROM ARRAY['version', 'filename', 'sha256', 'applied_at'] THEN
    RAISE EXCEPTION 'migrate_pub_012: metadata.schema_migrations has the columns %, not migrate_pub_001''s four', cols;
  END IF;
  IF to_regclass('metadata.schema_migrations_before_flyway') IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_pub_012: metadata.schema_migrations_before_flyway already exists';
  END IF;
  IF to_regclass('metadata.flyway_schema_history') IS NULL THEN
    RAISE EXCEPTION 'migrate_pub_012: metadata.flyway_schema_history does not exist (Flyway has not been baselined on this database)';
  END IF;
  SELECT count(*) INTO n FROM metadata.schema_migrations;
  PERFORM set_config('migrate_pub_012.rows', n::text, true);
END $$;

-- 2. the view's owner reads Flyway's history (granted by the history table's owner, the role that runs this file)
GRANT SELECT ON metadata.flyway_schema_history TO pub_owner;

SET ROLE pub_owner;

-- 3. the history up to the baseline keeps its rows under its new name
ALTER TABLE metadata.schema_migrations RENAME TO schema_migrations_before_flyway;
COMMENT ON TABLE metadata.schema_migrations_before_flyway IS
  'The migrations applied by db/pub/apply_pub.py, up to Flyway''s baseline (pub_011). Read through the view metadata.schema_migrations, which adds Flyway''s rows (decision 0064). migrate_pub_012.';

-- 4. the view every reader asks
CREATE VIEW metadata.schema_migrations AS
  SELECT b.version, b.filename, b.sha256, b.applied_at
    FROM metadata.schema_migrations_before_flyway b
  UNION ALL
  SELECT 'pub_' || CASE WHEN length(f.version) < 3 THEN lpad(f.version, 3, '0') ELSE f.version END,
         f.script::text,
         NULL::text,
         f.installed_on::timestamptz
    FROM metadata.flyway_schema_history f
   WHERE f.type = 'SQL' AND f.success AND f.version IS NOT NULL;

COMMENT ON VIEW metadata.schema_migrations IS
  'The migration ledger of pgdt_pub: the rows of metadata.schema_migrations_before_flyway (up to the baseline, pub_011), then Flyway''s successful versioned SQL migrations as pub_NNN (sha256 null). DELETE removes a row of the history table and refuses a Flyway row: a reversal is a new migration. decision 0064, migrate_pub_012.';

-- 5. a DELETE through the view: a history row goes, a Flyway row is refused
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

RESET ROLE;

-- 6. the assertions
DO $$
DECLARE
  cols text[];
  bad text;
  before_rows bigint := current_setting('migrate_pub_012.rows')::bigint;
  n bigint;
  flyway_rows bigint;
  probe text;
  deleted boolean := false;
  refused boolean := false;
BEGIN
  IF (SELECT relkind FROM pg_class WHERE oid = to_regclass('metadata.schema_migrations')) IS DISTINCT FROM 'v' THEN
    RAISE EXCEPTION 'migrate_pub_012: metadata.schema_migrations is not a view';
  END IF;
  IF (SELECT relowner::regrole::text FROM pg_class WHERE oid = 'metadata.schema_migrations'::regclass) <> 'pub_owner'
     OR (SELECT relowner::regrole::text FROM pg_class WHERE oid = 'metadata.schema_migrations_before_flyway'::regclass) <> 'pub_owner'
     OR (SELECT proowner::regrole::text FROM pg_proc WHERE oid = 'metadata.schema_migrations_delete()'::regprocedure) <> 'pub_owner' THEN
    RAISE EXCEPTION 'migrate_pub_012: the view, the history table or the trigger function is not owned by pub_owner';
  END IF;
  SELECT array_agg(a.attname || ' ' || format_type(a.atttypid, a.atttypmod) ORDER BY a.attnum) INTO cols FROM pg_attribute a
   WHERE a.attrelid = 'metadata.schema_migrations'::regclass AND a.attnum > 0 AND NOT a.attisdropped;
  IF cols IS DISTINCT FROM ARRAY['version text', 'filename text', 'sha256 text', 'applied_at timestamp with time zone'] THEN
    RAISE EXCEPTION 'migrate_pub_012: the view has the columns %, not the table''s four', cols;
  END IF;

  SELECT count(*) INTO n FROM metadata.schema_migrations_before_flyway;
  IF n <> before_rows THEN
    RAISE EXCEPTION 'migrate_pub_012: the history table holds % rows, the ledger held %', n, before_rows;
  END IF;
  SELECT count(*) INTO flyway_rows FROM metadata.flyway_schema_history WHERE type = 'SQL' AND success AND version IS NOT NULL;
  SELECT count(*) INTO n FROM metadata.schema_migrations;
  IF n <> before_rows + flyway_rows THEN
    RAISE EXCEPTION 'migrate_pub_012: the view shows % rows, not the % of the history table and the % of Flyway', n, before_rows, flyway_rows;
  END IF;
  SELECT string_agg(version, ', ') INTO bad FROM (SELECT version FROM metadata.schema_migrations GROUP BY version HAVING count(*) > 1) d;
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_pub_012: these versions are both in the history table and in Flyway''s: %', bad;
  END IF;

  IF NOT EXISTS (SELECT 1 FROM pg_trigger t WHERE t.tgrelid = 'metadata.schema_migrations'::regclass AND t.tgname = 'schema_migrations_delete'
                    AND NOT t.tgisinternal AND t.tgfoid = 'metadata.schema_migrations_delete()'::regprocedure) THEN
    RAISE EXCEPTION 'migrate_pub_012: the INSTEAD OF DELETE trigger is missing';
  END IF;
  IF (SELECT is_insertable_into FROM information_schema.tables WHERE table_schema = 'metadata' AND table_name = 'schema_migrations') <> 'NO'
     OR (SELECT is_trigger_insertable_into || is_trigger_updatable FROM information_schema.views WHERE table_schema = 'metadata' AND table_name = 'schema_migrations') <> 'NONO'
     OR (SELECT is_trigger_deletable FROM information_schema.views WHERE table_schema = 'metadata' AND table_name = 'schema_migrations') <> 'YES' THEN
    RAISE EXCEPTION 'migrate_pub_012: the view takes INSERT or UPDATE, or no DELETE';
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
      RAISE EXCEPTION 'migrate_pub_012: a DELETE of version % through the view did not remove it from the history table', probe;
    END IF;
  END IF;
  -- a DELETE of a Flyway row is refused by the trigger (only its own message counts)
  SELECT max(version) INTO probe FROM metadata.flyway_schema_history WHERE type = 'SQL' AND success AND version IS NOT NULL;
  IF probe IS NOT NULL THEN
    probe := 'pub_' || CASE WHEN length(probe) < 3 THEN lpad(probe, 3, '0') ELSE probe END;
    <<flyway_probe>>
    BEGIN
      DELETE FROM metadata.schema_migrations WHERE version = probe AND sha256 IS NULL;
      RAISE EXCEPTION 'probe-flyway-delete-accepted';
    EXCEPTION WHEN raise_exception THEN
      refused := (SQLERRM LIKE 'metadata.schema_migrations: version % was applied by Flyway%');
    END flyway_probe;
    IF NOT refused THEN
      RAISE EXCEPTION 'migrate_pub_012: a DELETE of Flyway''s version % through the view was not refused', probe;
    END IF;
  END IF;
  IF (SELECT count(*) FROM metadata.schema_migrations_before_flyway) <> before_rows THEN
    RAISE EXCEPTION 'migrate_pub_012: a probe changed the history table';
  END IF;

  -- the grants: every role that can read the table can read the view, and no API or log role can read either
  SELECT string_agg(rolname, ', ') INTO bad FROM pg_roles
   WHERE rolname !~ '^pg_' AND has_table_privilege(oid, 'metadata.schema_migrations_before_flyway', 'SELECT')
     AND NOT has_table_privilege(oid, 'metadata.schema_migrations', 'SELECT');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_pub_012: these roles can read the history table and not the view: %', bad;
  END IF;
  SELECT string_agg(r, ', ') INTO bad FROM unnest(ARRAY['pub_api_ro', 'pub_api_internal', 'pub_log_w', 'pub_log_r']) r
   WHERE EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) AND has_table_privilege(r, 'metadata.schema_migrations', 'SELECT,INSERT,UPDATE,DELETE');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_pub_012: an API or log role holds a privilege on metadata.schema_migrations: %', bad;
  END IF;
END $$;
