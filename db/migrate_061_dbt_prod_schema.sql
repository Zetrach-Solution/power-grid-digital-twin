-- migrate_061: the schema dbt_prod, where the dbt project's prod target builds, owned by dbt_runner as dbt_dev is (2026-11-27)
--
-- Why. dbt keeps development and production apart by target (dbt/profiles.yml): the default target, dev, writes dbt_dev and is what an agent's manual run
-- uses; the prod target writes dbt_prod and is used by the Airflow DAG pgdt_dbt alone (dbt/macros/guards.sql refuses it anywhere else). Until now every
-- build landed in dbt_dev and production read it (migrate_058), so an agent's manual run rebuilt what the readers see. dbt_runner holds no CREATE on the
-- database, so dbt cannot create the schema itself: this file does, before the first prod run.
--
-- What it creates, and nothing else (dbt/grants.yml, owns_schema_by_migration "061"):
--   * the schema dbt_prod, owned by dbt_runner, with no privilege for PUBLIC and for no other role: what migrate_030 did for dbt_dev. What the role may
--     read is granted per relation (030 to 057) and is the same for both targets, so no read is granted here, and no other role is given USAGE: a production
--     object reads dbt_prod through a view owned by a superuser (migrate_062), as public_data.input_coverage reads dbt_dev today.
-- Nothing reads dbt_prod until migrate_062, and the schema is empty until the DAG's first prod run: expand only, safe to apply as soon as the pull request
-- that carries it merged.
--
-- Preconditions: the role dbt_runner exists and is not a superuser (migrate_030); dbt_dev exists and is owned by it (030); a dbt_prod that already exists is
-- owned by dbt_runner (a second run), otherwise the file stops. Refuses to run on any server but pgdt-db (the same pin as 030 to 059).
-- Ends with assertions: dbt_prod owned by dbt_runner, nothing on it for PUBLIC or any other role, no default privilege of dbt_runner that would give a new
-- relation to another role, dbt_runner creates in exactly dbt_dev and dbt_prod and writes no relation outside them, and holds no CREATE on the database.
--
-- No transaction control in this file, so governance/migration_engine_reads.py can rehearse it inside a rolled-back transaction, and db/apply_migrations.py runs it in one
-- transaction with its ledger row (db/migration_txn.py).
-- Reversal: db/rollback/061_dbt_prod_schema_before.sql (drops dbt_prod and what dbt built in it, once nothing outside it depends on it: roll back migrate_062
--           first), run AFTER the code of this pull request is reverted, so no prod run follows.

-- 0. the refusal: only the development server
DO $$
DECLARE
  got text;
BEGIN
  SELECT system_identifier::text INTO got FROM pg_control_system();
  IF got IS DISTINCT FROM '7652183840304943142' THEN
    RAISE EXCEPTION 'migrate_061 refuses to run: this server''s system_identifier is % and pgdt-db''s is 7652183840304943142.', got;
  END IF;
END $$;

-- 1. the preconditions
DO $$
DECLARE
  owner_ name;
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dbt_runner') THEN
    RAISE EXCEPTION 'migrate_061: the role dbt_runner does not exist (migrate_030 has not been applied)';
  END IF;
  IF (SELECT rolsuper FROM pg_roles WHERE rolname = 'dbt_runner') THEN
    RAISE EXCEPTION 'migrate_061: dbt_runner is a superuser; migrate_030 made it NOSUPERUSER';
  END IF;
  SELECT r.rolname INTO owner_ FROM pg_namespace n JOIN pg_roles r ON r.oid = n.nspowner WHERE n.nspname = 'dbt_dev';
  IF owner_ IS DISTINCT FROM 'dbt_runner' THEN
    RAISE EXCEPTION 'migrate_061: dbt_dev is owned by % (expected dbt_runner, migrate_030)', coalesce(owner_, 'nobody: it does not exist');
  END IF;
  SELECT r.rolname INTO owner_ FROM pg_namespace n JOIN pg_roles r ON r.oid = n.nspowner WHERE n.nspname = 'dbt_prod';
  IF owner_ IS NOT NULL AND owner_ <> 'dbt_runner' THEN
    RAISE EXCEPTION 'migrate_061: dbt_prod already exists and is owned by %, not by dbt_runner', owner_;
  END IF;
END $$;

-- 2. the schema the prod target owns
CREATE SCHEMA IF NOT EXISTS dbt_prod AUTHORIZATION dbt_runner;
REVOKE ALL ON SCHEMA dbt_prod FROM PUBLIC;
COMMENT ON SCHEMA dbt_prod IS
  'The dbt project''s prod target (dbt/profiles.yml): built by the Airflow DAG pgdt_dbt alone, as dbt_runner, which owns it. Production objects read it through views a superuser owns (migrate_062). Agents'' manual runs build dbt_dev. migrate_061.';

-- 3. the assertions
DO $$
DECLARE
  bad text;
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_namespace n JOIN pg_roles r ON r.oid = n.nspowner WHERE n.nspname = 'dbt_prod' AND r.rolname = 'dbt_runner') THEN
    RAISE EXCEPTION 'migrate_061: dbt_prod is not owned by dbt_runner';
  END IF;

  -- nothing on the schema for PUBLIC or for any role but its owner
  SELECT string_agg(DISTINCT CASE WHEN a.grantee = 0 THEN 'PUBLIC' ELSE a.grantee::regrole::text END || ':' || a.privilege_type, ' ') INTO bad
    FROM pg_namespace n, aclexplode(n.nspacl) a
   WHERE n.nspname = 'dbt_prod' AND a.grantee <> n.nspowner;
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_061: a role other than dbt_runner holds a privilege on dbt_prod: %', bad;
  END IF;

  -- no default privilege of dbt_runner gives a relation it creates to another role (a model built in dbt_prod stays closed, as in dbt_dev)
  SELECT string_agg(DISTINCT CASE WHEN a.grantee = 0 THEN 'PUBLIC' ELSE a.grantee::regrole::text END || ':' || a.privilege_type, ' ') INTO bad
    FROM pg_default_acl d, aclexplode(d.defaclacl) a
   WHERE d.defaclrole = 'dbt_runner'::regrole AND a.grantee <> d.defaclrole;
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_061: a default privilege of dbt_runner gives what it creates to another role: %', bad;
  END IF;

  -- it creates in its two schemas and nowhere else, and writes no relation outside them
  SELECT string_agg(nspname, ', ') INTO bad FROM pg_namespace
   WHERE nspname NOT IN ('dbt_dev', 'dbt_prod', 'pg_toast') AND nspname !~ '^pg_temp' AND has_schema_privilege('dbt_runner', oid, 'CREATE');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_061: dbt_runner can create objects in schemas it does not own: %', bad;
  END IF;
  SELECT string_agg(n.nspname || '.' || c.relname, ', ') INTO bad
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname NOT IN ('dbt_dev', 'dbt_prod', 'pg_catalog', 'information_schema', 'pg_toast') AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
     AND has_table_privilege('dbt_runner', c.oid, 'INSERT,UPDATE,DELETE,TRUNCATE');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_061: dbt_runner can write outside dbt_dev and dbt_prod: %', bad;
  END IF;
  IF has_database_privilege('dbt_runner', current_database(), 'CREATE') THEN
    RAISE EXCEPTION 'migrate_061: dbt_runner can create schemas in this database';
  END IF;
END $$;
