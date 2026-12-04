-- migrate_072: the read-only role pgdt_ci_ro, the database identity of the CI contracts job and of agent sessions that only read (2026-12-01)
--
-- Why. Least privilege (migration step A6, gap S3): a session that only reads reaches the warehouse as a role that can only read, not as the
-- superuser. The CI contracts job already connects as pgdt_ci_ro (.github/workflows/gates.yml checks current_user); the role was made by the
-- draft migrate_053 of #1756, which never reached main, so no file in the repository created it. This file is that role's one definition,
-- brought up to the current schemas. It replaces the draft's table-by-table list with schema-wide reads and default privileges, so a table
-- added later in a schema the role reads is readable without another migration, as migrate_018 does for pgdt_estimation and pgdt_platform.
--
-- What the role is:
--   * LOGIN, with no password in this file. Re-running it never touches a password already set: the project lead sets one in an interactive
--     prompt (\password pgdt_ci_ro) and writes it to the connecting account's pgpass file, never to the repository. The DSN, with no password,
--     is in the file the session's environment variable PGDT_CI_RO_DSN_FILE names; dt/db reads it for DT_DB_ROLE=pgdt_ci_ro and never
--     falls back to DT_DSN or to docker exec (RUNBOOK.md, "The read-only role").
--   * NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT, a member of no role, CONNECTION LIMIT 8 (two CI runners and the
--     agent sessions that read), and default_transaction_read_only on.
--   * USAGE on canonical, grid, lab_data, metadata, public_data and validation; SELECT on every table, view and materialized view in them,
--     now and later (default privileges for the tables the superuser creates there, and for those pgdt_platform creates in public_data, the
--     one of the six where migrate_018 gives it CREATE). The views over dbt_prod run with their owner's rights, so nothing on dbt_prod is
--     needed. metadata.raw_ingestion is the exception: four columns only (target_schema, target_table, status, loaded_at, what contract C15's
--     freshness gate reads), not who loaded a source or the free-text notes.
--   * a SELECT policy on each table with row-level security (lab_data.estimation_run, lab_data.substation_master): without one the role sees
--     no row. The names are the draft's, so where the draft was applied by hand they are replaced, not doubled.
--   * nothing on proprietary (the paid NDA smart-meter data, C12 and C13): no USAGE, no SELECT, revoked out loud; nothing on any schema not
--     named above (archive, dbt_dev, dbt_prod, digital_twin, exp_estimation, raw_data, release, staging); no write, no CREATE anywhere.
--   Reading validation is allowed: truth may be read to analyse and score (CLAUDE.md, discipline 1; decision 0003). A grant cannot tell
--   analysis from use, so the firewall stays in code, contract C17 and governance/firewall_scope.py, unchanged here (as migrate_018 says).
--
-- It runs on pgdt-db and nowhere else (the pin of migrate_030; the frozen baseline is never written), takes no lock longer than 10 s
-- (CREATE POLICY locks its table), and asserts the result before the ledger row is written. No transaction control in this file:
-- apply_migrations.py runs it in one transaction with its ledger row. Applied by the Lead: DT_DB_CONTAINER=pgdt-db python
-- db/apply_migrations.py --apply.
--
-- Reversal (run as a superuser, in one transaction; CI and the agents that read go back to their DT_DSN first):
--   DROP POLICY p_run_pgdt_ci_ro_read ON lab_data.estimation_run;  DROP POLICY p_sub_pgdt_ci_ro_read ON lab_data.substation_master;
--   DROP OWNED BY pgdt_ci_ro;  DROP ROLE pgdt_ci_ro;
--   DELETE FROM metadata.schema_migrations WHERE version = '072';

-- 0. the refusal: only the development server
DO $$
DECLARE
  got text;
BEGIN
  SELECT system_identifier::text INTO got FROM pg_control_system();
  IF got IS DISTINCT FROM '7652183840304943142' THEN
    RAISE EXCEPTION 'migrate_072 refuses to run: this server''s system_identifier is % and pgdt-db''s is 7652183840304943142.', got;
  END IF;
END $$;

SET LOCAL lock_timeout = '10s';

-- 1. the preconditions: the schemas, the role that creates tables in public_data, the two tables with row-level security and the four columns
DO $$
DECLARE
  missing text;
BEGIN
  SELECT string_agg(s, ', ') INTO missing
    FROM unnest(ARRAY['canonical', 'grid', 'lab_data', 'metadata', 'public_data', 'validation']) s
   WHERE NOT EXISTS (SELECT 1 FROM pg_namespace n WHERE n.nspname = s);
  IF missing IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_072: these schemas do not exist: %', missing;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'pgdt_platform') THEN
    RAISE EXCEPTION 'migrate_072: the role pgdt_platform does not exist; apply migrate_018 first';
  END IF;
  SELECT string_agg(r, ', ') INTO missing
    FROM unnest(ARRAY['lab_data.estimation_run', 'lab_data.substation_master', 'metadata.raw_ingestion']) r
   WHERE to_regclass(r) IS NULL;
  IF missing IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_072: these relations do not exist: %', missing;
  END IF;
  SELECT string_agg(c, ', ') INTO missing
    FROM unnest(ARRAY['target_schema', 'target_table', 'status', 'loaded_at']) c
   WHERE NOT EXISTS (SELECT 1 FROM pg_attribute a WHERE a.attrelid = 'metadata.raw_ingestion'::regclass AND a.attname = c
                       AND a.attnum > 0 AND NOT a.attisdropped);
  IF missing IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_072: metadata.raw_ingestion has no column(s) %', missing;
  END IF;
END $$;

-- 2. the role: created when missing, its attributes set either way, no password
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'pgdt_ci_ro') THEN
    CREATE ROLE pgdt_ci_ro LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT CONNECTION LIMIT 8;
  END IF;
END $$;
ALTER ROLE pgdt_ci_ro LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT CONNECTION LIMIT 8;
ALTER ROLE pgdt_ci_ro SET default_transaction_read_only = on;
COMMENT ON ROLE pgdt_ci_ro IS
  'Read-only: the CI contracts job and agent sessions that only read. SELECT on canonical, grid, lab_data, metadata (four columns of raw_ingestion), public_data and validation, now and later; nothing on proprietary, no write. No password in the repository. migrate_072.';

-- 3. what it reads
GRANT USAGE ON SCHEMA canonical, grid, lab_data, metadata, public_data, validation TO pgdt_ci_ro;
GRANT SELECT ON ALL TABLES IN SCHEMA canonical, grid, lab_data, metadata, public_data, validation TO pgdt_ci_ro;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA canonical, grid, lab_data, metadata, public_data, validation
  GRANT SELECT ON TABLES TO pgdt_ci_ro;
ALTER DEFAULT PRIVILEGES FOR ROLE pgdt_platform IN SCHEMA public_data
  GRANT SELECT ON TABLES TO pgdt_ci_ro;
REVOKE ALL ON metadata.raw_ingestion FROM pgdt_ci_ro;
GRANT SELECT (target_schema, target_table, status, loaded_at) ON metadata.raw_ingestion TO pgdt_ci_ro;

DROP POLICY IF EXISTS p_run_pgdt_ci_ro_read ON lab_data.estimation_run;
CREATE POLICY p_run_pgdt_ci_ro_read ON lab_data.estimation_run FOR SELECT TO pgdt_ci_ro USING (true);
DROP POLICY IF EXISTS p_sub_pgdt_ci_ro_read ON lab_data.substation_master;
CREATE POLICY p_sub_pgdt_ci_ro_read ON lab_data.substation_master FOR SELECT TO pgdt_ci_ro USING (true);

-- 4. what it never reads, said out loud: proprietary (already absent; recorded here as the rule)
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_namespace WHERE nspname = 'proprietary') THEN
    REVOKE ALL ON SCHEMA proprietary FROM pgdt_ci_ro;
    REVOKE ALL ON ALL TABLES IN SCHEMA proprietary FROM pgdt_ci_ro;
  END IF;
END $$;

-- 5. the assertions
DO $$
DECLARE
  bad text;
  rel text;
  owner_seen boolean;
  seen boolean;
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'pgdt_ci_ro' AND rolcanlogin AND NOT rolsuper AND NOT rolcreatedb AND NOT rolcreaterole
                 AND NOT rolreplication AND NOT rolbypassrls AND NOT rolinherit) THEN
    RAISE EXCEPTION 'migrate_072: pgdt_ci_ro has the wrong attributes';
  END IF;
  SELECT string_agg(m.roleid::regrole::text, ', ') INTO bad FROM pg_auth_members m WHERE m.member = 'pgdt_ci_ro'::regrole;
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_072: pgdt_ci_ro is a member of %, and would hold its privileges', bad;
  END IF;

  -- every relation of the six schemas is readable, metadata.raw_ingestion as a whole excepted
  SELECT string_agg(n.nspname || '.' || c.relname, ', ') INTO bad
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname IN ('canonical', 'grid', 'lab_data', 'metadata', 'public_data', 'validation') AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
     AND c.oid <> 'metadata.raw_ingestion'::regclass
     AND NOT has_table_privilege('pgdt_ci_ro', c.oid, 'SELECT');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_072: pgdt_ci_ro cannot read: %', bad;
  END IF;
  SELECT string_agg(a.attname, ', ') INTO bad FROM pg_attribute a
   WHERE a.attrelid = 'metadata.raw_ingestion'::regclass AND a.attnum > 0 AND NOT a.attisdropped
     AND has_column_privilege('pgdt_ci_ro', a.attrelid, a.attnum, 'SELECT') <> (a.attname IN ('target_schema', 'target_table', 'status', 'loaded_at'));
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_072: pgdt_ci_ro column privileges on metadata.raw_ingestion differ from the four declared ones at: %', bad;
  END IF;
  IF has_table_privilege('pgdt_ci_ro', 'metadata.raw_ingestion', 'SELECT') THEN
    RAISE EXCEPTION 'migrate_072: pgdt_ci_ro can read all of metadata.raw_ingestion';
  END IF;

  -- tables added later: the default privileges are in place for both creators
  SELECT string_agg(s, ', ') INTO bad
    FROM unnest(ARRAY['canonical', 'grid', 'lab_data', 'metadata', 'public_data', 'validation']) s
   WHERE NOT EXISTS (SELECT 1 FROM pg_default_acl d JOIN pg_namespace n ON n.oid = d.defaclnamespace
                      WHERE n.nspname = s AND d.defaclrole = 'postgres'::regrole AND d.defaclobjtype = 'r'
                        AND EXISTS (SELECT 1 FROM aclexplode(d.defaclacl) x
                                     WHERE x.grantee = 'pgdt_ci_ro'::regrole AND x.privilege_type = 'SELECT'));
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_072: no default SELECT for pgdt_ci_ro on the superuser''s new tables in: %', bad;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_default_acl d JOIN pg_namespace n ON n.oid = d.defaclnamespace
                  WHERE n.nspname = 'public_data' AND d.defaclrole = 'pgdt_platform'::regrole AND d.defaclobjtype = 'r'
                    AND EXISTS (SELECT 1 FROM aclexplode(d.defaclacl) x WHERE x.grantee = 'pgdt_ci_ro'::regrole AND x.privilege_type = 'SELECT')) THEN
    RAISE EXCEPTION 'migrate_072: no default SELECT for pgdt_ci_ro on the tables pgdt_platform creates in public_data';
  END IF;

  -- nothing on proprietary, nothing written, nothing created
  IF EXISTS (SELECT 1 FROM pg_namespace WHERE nspname = 'proprietary') THEN
    IF has_schema_privilege('pgdt_ci_ro', 'proprietary', 'USAGE') THEN
      RAISE EXCEPTION 'migrate_072: pgdt_ci_ro has USAGE on proprietary';
    END IF;
    SELECT string_agg(c.relname, ', ') INTO bad
      FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
     WHERE n.nspname = 'proprietary' AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
       AND has_table_privilege('pgdt_ci_ro', c.oid, 'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER');
    IF bad IS NOT NULL THEN
      RAISE EXCEPTION 'migrate_072: pgdt_ci_ro holds a privilege on proprietary: %', bad;
    END IF;
  END IF;
  SELECT string_agg(s, ', ') INTO bad
    FROM unnest(ARRAY['archive', 'dbt_dev', 'dbt_prod', 'digital_twin', 'exp_estimation', 'raw_data', 'release', 'staging']) s
   WHERE EXISTS (SELECT 1 FROM pg_namespace n WHERE n.nspname = s) AND has_schema_privilege('pgdt_ci_ro', s, 'USAGE');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_072: pgdt_ci_ro has USAGE on schemas it does not read: %', bad;
  END IF;
  SELECT string_agg(n.nspname || '.' || c.relname, ', ') INTO bad
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname NOT IN ('pg_catalog', 'information_schema', 'pg_toast') AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
     AND has_table_privilege('pgdt_ci_ro', c.oid, 'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_072: pgdt_ci_ro can write: %', bad;
  END IF;
  SELECT string_agg(n.nspname, ', ') INTO bad FROM pg_namespace n
   WHERE n.nspname NOT LIKE 'pg_%' AND has_schema_privilege('pgdt_ci_ro', n.oid, 'CREATE');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_072: pgdt_ci_ro can create objects in: %', bad;
  END IF;

  -- dt/db's frozen-baseline guard asks the server for pg_control_system() as the DSN's own user; without EXECUTE it fails closed
  IF NOT has_function_privilege('pgdt_ci_ro', 'pg_control_system()', 'EXECUTE') THEN
    RAISE EXCEPTION 'migrate_072: pgdt_ci_ro cannot read pg_control_system(), so dt/db''s frozen-baseline guard would refuse every session';
  END IF;

  -- readable, not only granted: where row-level security is on, the role sees a row wherever the owner sees one
  FOR rel IN SELECT format('%I.%I', n.nspname, c.relname) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
              WHERE n.nspname IN ('canonical', 'grid', 'lab_data', 'metadata', 'public_data', 'validation') AND c.relrowsecurity
                AND c.oid <> 'metadata.raw_ingestion'::regclass
  LOOP
    EXECUTE format('SELECT EXISTS (SELECT 1 FROM %s)', rel) INTO owner_seen;
    SET LOCAL ROLE pgdt_ci_ro;
    EXECUTE format('SELECT EXISTS (SELECT 1 FROM %s)', rel) INTO seen;
    RESET ROLE;
    IF owner_seen AND NOT seen THEN
      RAISE EXCEPTION 'migrate_072: pgdt_ci_ro is granted % but reads no row of it (row-level security with no policy for the role)', rel;
    END IF;
  END LOOP;
END $$;
