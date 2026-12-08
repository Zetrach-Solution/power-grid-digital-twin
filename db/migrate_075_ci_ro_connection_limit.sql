-- migrate_075: the connection limit of pgdt_ci_ro, sized from the runner cap (issue #583, E40 step 3)
--
-- Why. migrate_072 gave the role CONNECTION LIMIT 8 for "two CI runners and the agent sessions that read". The pool now allows up to 6 database runners
-- (orchestration/runners/scaler.py --max-database-runners) and every one connects as pgdt_ci_ro: the gates' database job (the contracts, current_user checked,
-- and dbt's `ci` target) and the agent jobs' `work` step. On 2026-12-08 eleven pull requests were updated at once and every database job failed on
-- `too many connections for role "pgdt_ci_ro"`, which read as a code failure on all of them.
--
-- The size. 6 runners x 3 connections = 18: one for dbt (the ci target has threads: 1, dbt/profiles.yml) and two for the job's own sessions (the contracts
-- run and dt/db). Plus a quarter of headroom for a session opened by hand: 24. When --max-database-runners or the ci target's threads change, this number
-- changes in a new migration, in the same pull request. The server's max_connections (default 100) holds it with room.
--
-- It runs on pgdt-db and nowhere else (the frozen baseline is never written), changes the one attribute and nothing else, and asserts the result.
-- No transaction control in this file: apply_migrations.py runs it in one transaction with its ledger row.
-- Reversal (as a superuser): ALTER ROLE pgdt_ci_ro CONNECTION LIMIT 8;  DELETE FROM metadata.schema_migrations WHERE version = '075';

-- 0. the refusal: only the development server
DO $$
DECLARE
  got text;
BEGIN
  SELECT system_identifier::text INTO got FROM pg_control_system();
  IF got IS DISTINCT FROM '7715257019992313899' THEN
    RAISE EXCEPTION 'migrate_075 refuses to run: this server''s system_identifier is % and pgdt-db''s is 7715257019992313899.', got;
  END IF;
END $$;

SET LOCAL lock_timeout = '10s';

-- 1. the precondition: the role exists (migrate_072)
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'pgdt_ci_ro') THEN
    RAISE EXCEPTION 'migrate_075: the role pgdt_ci_ro does not exist; apply migrate_072 first';
  END IF;
END $$;

-- 2. the limit
ALTER ROLE pgdt_ci_ro CONNECTION LIMIT 24;

-- 3. the assertion
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'pgdt_ci_ro' AND rolconnlimit = 24 AND rolcanlogin AND NOT rolsuper) THEN
    RAISE EXCEPTION 'migrate_075: pgdt_ci_ro does not have connection limit 24';
  END IF;
END $$;
