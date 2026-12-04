-- migrate_030: the schema dbt_dev and the role dbt_runner, for dbt (IWA-123, decision 0007 point 5)
--
-- GENERATED from dbt/grants.yml by db/generate_migrate_030.py. Do not edit it by hand: edit grants.yml and run
-- the generator (a unit test fails if the two disagree).
--
-- Why. dbt builds a model next to the hand-built table it will replace, in a schema of its own, and proves it
-- identical before anything is replaced. The charter limits what dbt may write; the validation firewall needs
-- a limit on what it may READ. The first line of that limit is this role: a model that names a table the role
-- cannot read fails in the database, whatever the code says (dbt/README.md, "The validation firewall").
--
-- What it creates, and nothing else:
--   * the role dbt_runner: LOGIN, not a superuser, no CREATEDB, no CREATEROLE, no replication, no BYPASSRLS,
--     CONNECTION LIMIT 2, statement_timeout 15min. **No password is set here**: with no password it
--     cannot log in from OUTSIDE the container (pg_hba wants scram-sha-256 for every address but loopback),
--     until the project lead sets one from the Secrets folder
--     (ALTER ROLE dbt_runner PASSWORD ... in a psql session, never in a file in the repository).
--     "Inert without a password" holds from outside the container ONLY: pg_hba trusts the local socket
--     and 127.0.0.1/::1 inside the container for every role, so anyone who can `docker exec` into
--     pgdt-db can connect as dbt_runner (or any role) without one. That is the same reach as the host
--     administrator today; narrowing that trust is a separate decision (D22 option f), not made here;
--   * the schema dbt_dev, owned by dbt_runner, with no privilege for PUBLIC;
--   * USAGE on canonical, public_data and SELECT on exactly the 4 tables dbt declares as sources, read from grants.yml.
-- It grants nothing on validation, proprietary, raw_data, lab_data: not even USAGE.
--
-- It refuses to run on any server but pgdt-db: the first statement compares the server's own identity
-- (pg_control_system().system_identifier, unique per initdb) with the pinned value of the development
-- server, the same pin dbt's guard uses (dbt/dbt_project.yml). The frozen baseline has the
-- same host and database name and a different identity: the role must NEVER exist there, and a dbt_runner row in
-- pg_roles of the frozen server is a finding.
--
-- It ends with assertions, from dbt/README.md, that stop it (nothing is switched on in a migration that
-- failed them) unless the role is exactly what grants.yml says: no privilege on the no_access schemas or on
-- any relation in them, SELECT on exactly the declared tables of the schemas it may use (so none of
-- firewall_scope.FORBIDDEN, none of the others), no write anywhere but dbt_dev, no CREATE on a schema it
-- does not own, the right role attributes, and the identity function readable.
--
-- No transaction control in this file, so governance/migration_engine_reads.py can rehearse it inside a
-- rolled-back transaction: the engine reads nothing it creates.
-- Rehearsed on a throwaway container before it is applied anywhere. It rides a later write window, not D4.
--
-- Reversal (before anything has been built in dbt_dev; DROP OWNED removes the schema and every grant):
--   DROP OWNED BY dbt_runner;  DROP ROLE dbt_runner;  DELETE FROM metadata.schema_migrations WHERE version = '030';

-- 0. the refusal: only the development server
DO $$
DECLARE
  got text;
BEGIN
  SELECT system_identifier::text INTO got FROM pg_control_system();
  IF got IS DISTINCT FROM '7652183840304943142' THEN
    RAISE EXCEPTION 'migrate_030 refuses to run: this server''s system_identifier is % and pgdt-db''s is 7652183840304943142. The role dbt_runner must exist on the development server only, never on the frozen baseline.', got;
  END IF;
END $$;

-- 1. the role (no password: inert until the project lead sets one outside the repository)
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dbt_runner') THEN
    CREATE ROLE dbt_runner LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT CONNECTION LIMIT 2;
  END IF;
END $$;
ALTER ROLE dbt_runner LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT CONNECTION LIMIT 2;
ALTER ROLE dbt_runner SET statement_timeout = '15min';

-- 2. the one schema it owns
CREATE SCHEMA IF NOT EXISTS dbt_dev AUTHORIZATION dbt_runner;
ALTER SCHEMA dbt_dev OWNER TO dbt_runner;
REVOKE ALL ON SCHEMA dbt_dev FROM PUBLIC;

-- 3. what it may read: USAGE on two schemas, SELECT on exactly the declared sources
GRANT USAGE ON SCHEMA canonical, public_data TO dbt_runner;
GRANT SELECT ON canonical.mesh_substation_allocation,
       canonical.substation_pv,
       public_data.pv_mesh_1km,
       public_data.pv_com_mesh_1km
  TO dbt_runner;

-- 4. the assertions: stop unless the role is exactly what dbt/grants.yml says
DO $$
DECLARE
  declared int := 4;
  bad text;
  n int;
BEGIN
  -- attributes
  SELECT string_agg(a, ', ') INTO bad FROM (
    SELECT 'superuser' a FROM pg_roles WHERE rolname = 'dbt_runner' AND rolsuper
    UNION ALL SELECT 'createdb' FROM pg_roles WHERE rolname = 'dbt_runner' AND rolcreatedb
    UNION ALL SELECT 'createrole' FROM pg_roles WHERE rolname = 'dbt_runner' AND rolcreaterole
    UNION ALL SELECT 'replication' FROM pg_roles WHERE rolname = 'dbt_runner' AND rolreplication
    UNION ALL SELECT 'bypassrls' FROM pg_roles WHERE rolname = 'dbt_runner' AND rolbypassrls
    UNION ALL SELECT 'connection limit ' || rolconnlimit FROM pg_roles WHERE rolname = 'dbt_runner' AND rolconnlimit <> 2
    UNION ALL SELECT 'a password is set' FROM pg_authid WHERE rolname = 'dbt_runner' AND rolpassword IS NOT NULL
    UNION ALL SELECT 'member of ' || g.rolname FROM pg_auth_members m JOIN pg_roles g ON g.oid = m.roleid
                JOIN pg_roles r ON r.oid = m.member WHERE r.rolname = 'dbt_runner') x;
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_030: dbt_runner is not what dbt/grants.yml says: %', bad;
  END IF;

  -- no privilege at all on the schemas it must not touch, nor on any relation in them
  SELECT string_agg(s, ', ') INTO bad FROM (VALUES ('validation'), ('proprietary'), ('raw_data'), ('lab_data')) v(s)
   WHERE has_schema_privilege('dbt_runner', s, 'USAGE') OR has_schema_privilege('dbt_runner', s, 'CREATE');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_030: dbt_runner has a privilege on a schema it must not touch: %', bad;
  END IF;
  SELECT string_agg(n.nspname || '.' || c.relname, ', ') INTO bad
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname IN ('validation', 'proprietary', 'raw_data', 'lab_data') AND c.relkind IN ('r', 'p', 'v', 'm', 'f', 'S')
     AND (has_table_privilege('dbt_runner', c.oid, 'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER'));
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_030: dbt_runner has a privilege on relations in a no-access schema: %', bad;
  END IF;

  -- SELECT on exactly the declared tables of the schemas it may use: no more (not a FORBIDDEN table, not a table
  -- that arrived with a default privilege or a grant to PUBLIC), and not one fewer
  SELECT string_agg(n.nspname || '.' || c.relname, ', ') INTO bad
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname IN ('canonical', 'public_data') AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
     AND has_table_privilege('dbt_runner', c.oid, 'SELECT')
     AND (n.nspname, c.relname) NOT IN (VALUES
    ('canonical', 'mesh_substation_allocation'),
    ('canonical', 'substation_pv'),
    ('public_data', 'pv_mesh_1km'),
    ('public_data', 'pv_com_mesh_1km'));
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_030: dbt_runner can read tables that grants.yml does not declare: %', bad;
  END IF;
  SELECT count(*) INTO n FROM (VALUES
    ('canonical', 'mesh_substation_allocation'),
    ('canonical', 'substation_pv'),
    ('public_data', 'pv_mesh_1km'),
    ('public_data', 'pv_com_mesh_1km')) d(s, t)
   WHERE has_table_privilege('dbt_runner', to_regclass(d.s || '.' || d.t), 'SELECT');
  IF n <> declared THEN
    RAISE EXCEPTION 'migrate_030: dbt_runner can read % of the % declared tables', n, declared;
  END IF;

  -- no write and no CREATE anywhere it does not own
  SELECT string_agg(n.nspname || '.' || c.relname, ', ') INTO bad
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname NOT IN ('dbt_dev', 'pg_catalog', 'information_schema', 'pg_toast') AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
     AND has_table_privilege('dbt_runner', c.oid, 'INSERT,UPDATE,DELETE,TRUNCATE');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_030: dbt_runner can write outside dbt_dev: %', bad;
  END IF;
  SELECT string_agg(nspname, ', ') INTO bad FROM pg_namespace
   WHERE nspname NOT IN ('dbt_dev', 'pg_toast') AND nspname !~ '^pg_temp' AND has_schema_privilege('dbt_runner', oid, 'CREATE');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_030: dbt_runner can create objects in schemas it does not own: %', bad;
  END IF;

  -- dbt_dev: owned by the role, and PUBLIC has nothing on it
  IF NOT EXISTS (SELECT 1 FROM pg_namespace n JOIN pg_roles r ON r.oid = n.nspowner
                  WHERE n.nspname = 'dbt_dev' AND r.rolname = 'dbt_runner') THEN
    RAISE EXCEPTION 'migrate_030: dbt_dev is not owned by dbt_runner';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_namespace n, aclexplode(n.nspacl) a WHERE n.nspname = 'dbt_dev' AND a.grantee = 0) THEN
    RAISE EXCEPTION 'migrate_030: PUBLIC has a privilege on dbt_dev';
  END IF;

  -- the guard's own question must be answerable by this role (any role may read it on PostgreSQL 16)
  IF NOT has_function_privilege('dbt_runner', 'pg_control_system()', 'EXECUTE') THEN
    RAISE EXCEPTION 'migrate_030: dbt_runner cannot read pg_control_system(), so dbt''s guard would fail closed';
  END IF;
END $$;
