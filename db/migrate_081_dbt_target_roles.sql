-- migrate_081: dbt's dev target logs in as dbt_dev_runner, which builds in dbt_dev; dbt_runner stays the prod target's login (issue #808, #493 slice 4)
--
-- Written from dbt/grants.yml (the keys dev_role, dev_schema_by_migration and policies_by_migration "081"); tests/unit/test_migrate_081.py fails if the
-- two disagree.
--
-- Why. Both targets of dbt/profiles.yml logged in as dbt_runner, which owns dbt_dev (030) and dbt_prod (061): only dbt/macros/guards.sql kept a dev run
-- off dbt_prod, which production objects read (canonical.station_features, canonical.substation_pv, public_data.input_coverage and others, 062 to
-- 071). After this file the dev target has a login of its own that holds nothing on dbt_prod, so the database itself refuses a dev session's write
-- there. Both logins read the same sources through the layer role pgdt_transform (decision 0065, migrate_079), with no grant copied.
--
--   layer role       members (PostgreSQL 16's per-grant INHERIT option: both logins are NOINHERIT)
--   pgdt_transform   dbt_runner (the prod target's login, owns dbt_prod), dbt_dev_runner (the dev target's login, owns what is built in dbt_dev)
--
-- What it does:
--   * the role dbt_dev_runner: LOGIN NOINHERIT, no superuser, CREATEDB, CREATEROLE, REPLICATION or BYPASSRLS, CONNECTION LIMIT 2, statement_timeout
--     15min (as dbt_runner, 030), no password (the Lead sets one: ALTER ROLE dbt_dev_runner PASSWORD ...), and an inheriting member of pgdt_transform;
--   * dbt_dev: USAGE and CREATE on the schema for dbt_dev_runner, and every relation, sequence, routine and type in it that dbt_runner owns passes to
--     dbt_dev_runner, one ALTER ... OWNER each from the catalogue, never REASSIGN OWNED (it would move dbt_prod's too). Nothing is dropped: the dev rows
--     stay. A privilege dbt_runner is left holding on an object in dbt_dev is revoked. A sequence of a serial or identity column, an index and a
--     relation's row type follow their relation;
--   * the row policy of the register: p_sub_pgdt_transform_read, FOR SELECT TO pgdt_transform USING (true), as migrate_078 did for pgdt_ingest and
--     pgdt_read, replaces migrate_048's p_sub_dbt_runner_read, so both logins read every register row through their layer role.
--
-- What does not move: the schema dbt_dev itself stays dbt_runner's. PostgreSQL changes a schema's owner only for a role that holds CREATE on the
-- database, and neither the running role nor dbt_runner holds it (061 asserts dbt_runner does not); a superuser can finish it later with
-- ALTER SCHEMA dbt_dev OWNER TO dbt_dev_runner. An owner's rights over the namespace let dbt_runner drop an object in dbt_dev or change the schema's
-- grants, never read or write a relation in it: the closing block holds that. The direction that matters, a dev session writing dbt_prod, is closed.
--
-- The stop rule: an object outside dbt_dev that depends on a relation in dbt_dev (a view reading it) stops the file before anything changes, and
-- nothing is dropped; dbt/README.md says dbt_dev has no dependent in production since migrate_062.
--
-- How the owners change. ALTER ... OWNER needs a role that owns the object (dbt_runner: the running role holds SET on it, handover_warehouse.sql, and
-- no INHERIT) and that may become the new owner. So the running role, which created dbt_dev_runner and holds ADMIN on it, gives dbt_runner SET on
-- dbt_dev_runner and itself SET on it (for the revocations and the count as dbt_dev_runner), and revokes both before the assertions.
--
-- The proof, at the end (any difference stops the migration, and nothing is applied):
--   (a) dbt_runner's effective SELECT and USAGE outside dbt_dev are what they were at the start;
--   (b) dbt_dev_runner's effective SELECT and USAGE outside dbt_dev and dbt_prod equal dbt_runner's;
--   (c) dbt_dev_runner has CREATE on dbt_dev and on no other schema, writes no relation outside dbt_dev, and holds no privilege on dbt_prod or on any
--       object in it;
--   (d) dbt_runner owns nothing in dbt_dev and holds no privilege on any relation, sequence or routine in it (the schema is still its own, above);
--   (e) as dbt_runner and as dbt_dev_runner, lab_data.substation_master counts the rows dbt_runner counted before the policy swap;
-- and the attributes of dbt_dev_runner, the two memberships, CONNECT on the database, and the policy swap itself.
--
-- It runs on the warehouse of record and nowhere else, as pgdt_migrator (decision 0064), takes no lock longer than 10 s (ALTER ... OWNER takes each
-- relation of dbt_dev, CREATE and DROP POLICY the register: apply it when no dbt run, load or estimate is in progress), and has no transaction
-- control: Flyway runs it in one transaction.
--
-- Reversal (as a superuser, in one transaction: pgdt_migrator cannot act for dbt_runner as an owner):
--   REASSIGN OWNED BY dbt_dev_runner TO dbt_runner;
--   CREATE POLICY p_sub_dbt_runner_read ON lab_data.substation_master FOR SELECT TO dbt_runner USING (true);
--   DROP POLICY p_sub_pgdt_transform_read ON lab_data.substation_master;
--   DROP OWNED BY dbt_dev_runner;  DROP ROLE dbt_dev_runner;
-- and Flyway's history row for 081, with dbt/profiles.yml's dev target back on dbt_runner.

-- 0. the refusal: only the warehouse of record
DO $$
DECLARE
  got text;
BEGIN
  SELECT system_identifier::text INTO got FROM pg_control_system();
  IF got IS DISTINCT FROM '7715257019992313899' THEN
    RAISE EXCEPTION 'migrate_081 refuses to run: this server''s system_identifier is % and the warehouse of record''s is 7715257019992313899.', got;
  END IF;
END $$;

SET LOCAL lock_timeout = '10s';

-- 1. the preconditions: PostgreSQL 16, the two roles of 030 and 079, the two schemas dbt_runner owns, the running role's SET on dbt_runner, the
--    register owned by a role the running role acts for (only an owner makes a policy), 048's policy, and nothing outside dbt_dev that reads it
DO $$
DECLARE
  bad text;
BEGIN
  IF current_setting('server_version_num')::int < 160000 THEN
    RAISE EXCEPTION 'migrate_081: PostgreSQL 16 or later is needed for GRANT ... WITH INHERIT TRUE; this server is %', current_setting('server_version');
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dbt_runner') THEN
    RAISE EXCEPTION 'migrate_081: the role dbt_runner does not exist (migrate_030)';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'pgdt_transform') THEN
    RAISE EXCEPTION 'migrate_081: the role pgdt_transform does not exist (migrate_079)';
  END IF;
  IF (SELECT count(*) FROM pg_namespace n JOIN pg_roles r ON r.oid = n.nspowner
       WHERE n.nspname IN ('dbt_dev', 'dbt_prod') AND r.rolname = 'dbt_runner') <> 2 THEN
    RAISE EXCEPTION 'migrate_081: dbt_dev and dbt_prod are not both owned by dbt_runner (migrate_030, migrate_061)';
  END IF;
  IF NOT pg_has_role(current_user, 'dbt_runner', 'SET') THEN
    RAISE EXCEPTION 'migrate_081: % cannot SET ROLE dbt_runner, which owns what moves (db/flyway/handover_warehouse.sql)', current_user;
  END IF;
  IF to_regclass('lab_data.substation_master') IS NULL
     OR NOT pg_has_role(current_user, (SELECT c.relowner FROM pg_class c WHERE c.oid = to_regclass('lab_data.substation_master')), 'USAGE') THEN
    RAISE EXCEPTION 'migrate_081: lab_data.substation_master does not exist or is not owned by a role % acts for, so its policies cannot be changed', current_user;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_policy p WHERE p.polrelid = to_regclass('lab_data.substation_master') AND p.polname = 'p_sub_dbt_runner_read') THEN
    RAISE EXCEPTION 'migrate_081: the policy p_sub_dbt_runner_read on lab_data.substation_master does not exist (migrate_048)';
  END IF;
  -- the stop rule: a view or materialized view outside dbt_dev that reads a relation in it
  SELECT string_agg(DISTINCT format('%I.%I reads %I.%I', vn.nspname, vc.relname, rn.nspname, rc.relname), '; ') INTO bad
    FROM pg_depend d
    JOIN pg_class rc ON d.refclassid = 'pg_class'::regclass AND rc.oid = d.refobjid
    JOIN pg_namespace rn ON rn.oid = rc.relnamespace
    JOIN pg_rewrite rw ON d.classid = 'pg_rewrite'::regclass AND rw.oid = d.objid
    JOIN pg_class vc ON vc.oid = rw.ev_class
    JOIN pg_namespace vn ON vn.oid = vc.relnamespace
   WHERE rn.nspname = 'dbt_dev' AND vn.nspname <> 'dbt_dev';
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_081: objects outside dbt_dev depend on it, so its owners are not changed and nothing is dropped: %', bad;
  END IF;
END $$;

-- 2. what each login can SELECT and USE outside dbt_dev, and the register's rows as dbt_runner sees them, kept for the comparison at the end
CREATE TEMP VIEW m081_outside AS
SELECT r.rolname::text AS role, 'schema' AS kind, n.nspname::text AS nsp, quote_ident(n.nspname) AS object, 'USAGE' AS priv
  FROM pg_roles r, pg_namespace n
 WHERE r.rolname IN ('dbt_runner', 'dbt_dev_runner') AND n.nspname !~ '^pg_' AND n.nspname NOT IN ('information_schema', 'dbt_dev')
   AND has_schema_privilege(r.oid, n.oid, 'USAGE')
UNION ALL
SELECT r.rolname::text, 'table', n.nspname::text, format('%I.%I', n.nspname, c.relname), 'SELECT'
  FROM pg_roles r, pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
 WHERE r.rolname IN ('dbt_runner', 'dbt_dev_runner') AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
   AND n.nspname !~ '^pg_' AND n.nspname NOT IN ('information_schema', 'dbt_dev')
   AND has_table_privilege(r.oid, c.oid, 'SELECT')
UNION ALL
SELECT r.rolname::text, 'sequence', n.nspname::text, format('%I.%I', n.nspname, c.relname), p.priv
  FROM pg_roles r, pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace, unnest(ARRAY['USAGE', 'SELECT']) p(priv)
 WHERE r.rolname IN ('dbt_runner', 'dbt_dev_runner') AND c.relkind = 'S'
   AND n.nspname !~ '^pg_' AND n.nspname NOT IN ('information_schema', 'dbt_dev')
   AND has_sequence_privilege(r.oid, c.oid, p.priv);

CREATE TEMP TABLE m081_before_outside AS SELECT * FROM m081_outside WHERE role = 'dbt_runner';
CREATE TEMP TABLE m081_counts (role text, n bigint);

DO $$
DECLARE
  n bigint;
BEGIN
  SET LOCAL ROLE dbt_runner;
  SELECT count(*) INTO n FROM lab_data.substation_master;
  RESET ROLE;
  INSERT INTO m081_counts VALUES ('before', n);
END $$;

-- 3. the dev target's login, a member of the transform layer
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dbt_dev_runner') THEN
    CREATE ROLE dbt_dev_runner LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS CONNECTION LIMIT 2;
  END IF;
END $$;
ALTER ROLE dbt_dev_runner SET statement_timeout = '15min';
COMMENT ON ROLE dbt_dev_runner IS
  'The dbt dev target''s login (dbt/profiles.yml, target dev). Reads through pgdt_transform, which it joins WITH INHERIT TRUE; creates in dbt_dev and owns what is built there; holds nothing on dbt_prod, which dbt_runner, the prod target''s login, owns. The password is the Lead''s. migrate_081.';

GRANT pgdt_transform TO dbt_dev_runner WITH INHERIT TRUE;
COMMENT ON ROLE pgdt_transform IS
  'The transform layer''s group role (decision 0065). Holds what dbt/grants.yml declares for dbt: USAGE and SELECT on the declared sources, nothing on validation or proprietary, no write. Members: dbt_runner (the prod target''s login, owns dbt_prod) and dbt_dev_runner (the dev target''s login, owns what is built in dbt_dev). NOLOGIN. migrate_079, migrate_081.';

-- 4. the move of dbt_dev's objects: as dbt_runner, their owner, which may become dbt_dev_runner for this file alone
DO $$
BEGIN
  EXECUTE format('GRANT dbt_dev_runner TO %I WITH INHERIT FALSE, SET TRUE', current_user);
END $$;
GRANT dbt_dev_runner TO dbt_runner WITH INHERIT FALSE, SET TRUE;

DO $$
DECLARE
  objs text[];
  o text;
BEGIN
  SET LOCAL ROLE dbt_runner;
  GRANT USAGE, CREATE ON SCHEMA dbt_dev TO dbt_dev_runner;
  -- the list is read whole before the first change: an owner changed in the loop does not change what the loop visits
  SELECT coalesce(array_agg(x.stmt ORDER BY x.stmt), ARRAY[]::text[]) INTO objs FROM (
    SELECT format('ALTER %s %I.%I OWNER TO dbt_dev_runner',
                  CASE c.relkind WHEN 'v' THEN 'VIEW' WHEN 'm' THEN 'MATERIALIZED VIEW' WHEN 'f' THEN 'FOREIGN TABLE' WHEN 'S' THEN 'SEQUENCE'
                                 WHEN 'c' THEN 'TYPE' ELSE 'TABLE' END,
                  n.nspname, c.relname) AS stmt
      FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
     WHERE n.nspname = 'dbt_dev' AND c.relowner = to_regrole('dbt_runner') AND c.relkind IN ('r', 'p', 'v', 'm', 'f', 'S', 'c')
       AND NOT (c.relkind = 'S' AND EXISTS (SELECT 1 FROM pg_depend d WHERE d.classid = 'pg_class'::regclass AND d.objid = c.oid
                                                                      AND d.refclassid = 'pg_class'::regclass AND d.deptype IN ('a', 'i')))
    UNION ALL
    SELECT format('ALTER ROUTINE %s OWNER TO dbt_dev_runner', p.oid::regprocedure)
      FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
     WHERE n.nspname = 'dbt_dev' AND p.proowner = to_regrole('dbt_runner')
    UNION ALL
    SELECT format('ALTER TYPE %I.%I OWNER TO dbt_dev_runner', n.nspname, t.typname)
      FROM pg_type t JOIN pg_namespace n ON n.oid = t.typnamespace
     WHERE n.nspname = 'dbt_dev' AND t.typowner = to_regrole('dbt_runner') AND t.typrelid = 0 AND t.typtype IN ('d', 'e', 'r')
  ) x;
  FOREACH o IN ARRAY objs LOOP
    EXECUTE o;
  END LOOP;
  RESET ROLE;
  RAISE NOTICE 'migrate_081: % objects of dbt_dev passed from dbt_runner to dbt_dev_runner', cardinality(objs);
END $$;

-- what dbt_runner is left holding on an object in dbt_dev, revoked by the new owner
DO $$
DECLARE
  objs text[];
  o text;
BEGIN
  SET LOCAL ROLE dbt_dev_runner;
  SELECT coalesce(array_agg(DISTINCT x.stmt), ARRAY[]::text[]) INTO objs FROM (
    SELECT format('REVOKE ALL ON %s %I.%I FROM dbt_runner', CASE WHEN c.relkind = 'S' THEN 'SEQUENCE' ELSE 'TABLE' END, n.nspname, c.relname) AS stmt
      FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace CROSS JOIN LATERAL aclexplode(c.relacl) a
     WHERE n.nspname = 'dbt_dev' AND c.relkind IN ('r', 'p', 'v', 'm', 'f', 'S') AND a.grantee = to_regrole('dbt_runner')
    UNION ALL
    SELECT format('REVOKE ALL ON TABLE %I.%I FROM dbt_runner', n.nspname, c.relname)
      FROM pg_attribute att JOIN pg_class c ON c.oid = att.attrelid JOIN pg_namespace n ON n.oid = c.relnamespace
     CROSS JOIN LATERAL aclexplode(att.attacl) a
     WHERE n.nspname = 'dbt_dev' AND att.attnum > 0 AND NOT att.attisdropped AND a.grantee = to_regrole('dbt_runner')
    UNION ALL
    SELECT format('REVOKE ALL ON ROUTINE %s FROM dbt_runner', p.oid::regprocedure)
      FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace CROSS JOIN LATERAL aclexplode(p.proacl) a
     WHERE n.nspname = 'dbt_dev' AND a.grantee = to_regrole('dbt_runner')
  ) x;
  FOREACH o IN ARRAY objs LOOP
    EXECUTE o;
  END LOOP;
  RESET ROLE;
END $$;

-- 5. the register's rows: through the layer role, for both logins, in place of 048's policy for dbt_runner alone
CREATE POLICY p_sub_pgdt_transform_read ON lab_data.substation_master FOR SELECT TO pgdt_transform USING (true);
DROP POLICY p_sub_dbt_runner_read ON lab_data.substation_master;

-- 6. readable, not only granted: the register counted as each login, then the two memberships of this file alone revoked
DO $$
DECLARE
  n bigint;
BEGIN
  SET LOCAL ROLE dbt_runner;
  SELECT count(*) INTO n FROM lab_data.substation_master;
  RESET ROLE;
  INSERT INTO m081_counts VALUES ('dbt_runner', n);
  SET LOCAL ROLE dbt_dev_runner;
  SELECT count(*) INTO n FROM lab_data.substation_master;
  RESET ROLE;
  INSERT INTO m081_counts VALUES ('dbt_dev_runner', n);
END $$;

REVOKE dbt_dev_runner FROM dbt_runner;
DO $$
BEGIN
  EXECUTE format('REVOKE dbt_dev_runner FROM %I', current_user);
END $$;

-- 7. the assertions
DO $$
DECLARE
  bad text;
  before_n bigint;
BEGIN
  -- the role: its attributes and its statement timeout, an inheriting member of pgdt_transform and of nothing else, and no member of its own but one:
  -- PostgreSQL 16 makes a non-superuser that runs CREATE ROLE a member of the new role WITH ADMIN OPTION, INHERIT FALSE and SET FALSE, granted by the
  -- bootstrap superuser (oid 10). That implicit membership of the running role, which created dbt_dev_runner in step 3, is the one allowed; any other
  -- membership in dbt_dev_runner, a SET or INHERIT on that one, or another grantor stops the file
  IF NOT EXISTS (SELECT 1 FROM pg_roles x WHERE x.rolname = 'dbt_dev_runner' AND x.rolcanlogin AND NOT x.rolinherit AND NOT x.rolsuper
                   AND NOT x.rolcreatedb AND NOT x.rolcreaterole AND NOT x.rolreplication AND NOT x.rolbypassrls AND x.rolconnlimit = 2
                   AND 'statement_timeout=15min' = ANY (x.rolconfig)) THEN
    RAISE EXCEPTION 'migrate_081: dbt_dev_runner has the wrong attributes (LOGIN NOINHERIT, no superuser, CREATEDB, CREATEROLE, REPLICATION or BYPASSRLS, CONNECTION LIMIT 2, statement_timeout 15min)';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_auth_members m WHERE m.roleid = to_regrole('pgdt_transform') AND m.member = to_regrole('dbt_dev_runner') AND m.inherit_option) THEN
    RAISE EXCEPTION 'migrate_081: no inheriting membership: dbt_dev_runner in pgdt_transform';
  END IF;
  SELECT string_agg(m.member::regrole::text || ' in ' || m.roleid::regrole::text, ', ') INTO bad FROM pg_auth_members m
   WHERE ((m.member IN (to_regrole('dbt_runner'), to_regrole('dbt_dev_runner')) AND m.roleid <> to_regrole('pgdt_transform'))
          OR m.roleid = to_regrole('dbt_dev_runner'))
     AND NOT (m.roleid = to_regrole('dbt_dev_runner') AND m.member = to_regrole(current_user) AND m.grantor = 10
              AND m.admin_option AND NOT m.inherit_option AND NOT m.set_option);
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_081: a membership other than the two logins in pgdt_transform and the creating role''s implicit ADMIN on dbt_dev_runner: %', bad;
  END IF;
  IF NOT has_database_privilege('dbt_dev_runner', current_database(), 'CONNECT') THEN
    RAISE EXCEPTION 'migrate_081: dbt_dev_runner cannot connect to the database';
  END IF;

  -- (a) dbt_runner's SELECT and USAGE outside dbt_dev are as they were
  SELECT string_agg(format('%s %s %s on %s', d.side, d.priv, d.kind, d.object), '; ') INTO bad
    FROM (SELECT 'before, not after:' AS side, * FROM (SELECT * FROM m081_before_outside EXCEPT SELECT * FROM m081_outside WHERE role = 'dbt_runner') b
          UNION ALL
          SELECT 'after, not before:', * FROM (SELECT * FROM m081_outside WHERE role = 'dbt_runner' EXCEPT SELECT * FROM m081_before_outside) a
          LIMIT 20) d;
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_081: dbt_runner''s effective privileges outside dbt_dev changed: %', bad;
  END IF;

  -- (b) dbt_dev_runner's SELECT and USAGE outside dbt_dev and dbt_prod are dbt_runner's
  SELECT string_agg(format('%s %s %s on %s', d.side, d.priv, d.kind, d.object), '; ') INTO bad
    FROM (SELECT 'dbt_runner alone:' AS side, kind, object, priv FROM (
            SELECT kind, object, priv FROM m081_outside WHERE role = 'dbt_runner' AND nsp <> 'dbt_prod'
            EXCEPT SELECT kind, object, priv FROM m081_outside WHERE role = 'dbt_dev_runner' AND nsp <> 'dbt_prod') r
          UNION ALL
          SELECT 'dbt_dev_runner alone:', kind, object, priv FROM (
            SELECT kind, object, priv FROM m081_outside WHERE role = 'dbt_dev_runner' AND nsp <> 'dbt_prod'
            EXCEPT SELECT kind, object, priv FROM m081_outside WHERE role = 'dbt_runner' AND nsp <> 'dbt_prod') v
          LIMIT 20) d;
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_081: dbt_dev_runner does not read what dbt_runner reads: %', bad;
  END IF;

  -- (c) dbt_dev_runner creates in dbt_dev alone, writes nothing outside it, and holds nothing on dbt_prod
  IF NOT has_schema_privilege('dbt_dev_runner', 'dbt_dev', 'USAGE') OR NOT has_schema_privilege('dbt_dev_runner', 'dbt_dev', 'CREATE') THEN
    RAISE EXCEPTION 'migrate_081: dbt_dev_runner cannot use or create in dbt_dev';
  END IF;
  SELECT string_agg(nspname, ', ') INTO bad FROM pg_namespace
   WHERE nspname !~ '^pg_' AND nspname NOT IN ('information_schema', 'dbt_dev') AND has_schema_privilege('dbt_dev_runner', oid, 'CREATE');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_081: dbt_dev_runner can create objects in: %', bad;
  END IF;
  SELECT string_agg(n.nspname || '.' || c.relname, ', ') INTO bad
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname !~ '^pg_' AND n.nspname NOT IN ('information_schema', 'dbt_dev') AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
     AND has_table_privilege('dbt_dev_runner', c.oid, 'INSERT,UPDATE,DELETE,TRUNCATE');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_081: dbt_dev_runner can write outside dbt_dev: %', bad;
  END IF;
  IF has_schema_privilege('dbt_dev_runner', 'dbt_prod', 'USAGE') OR has_schema_privilege('dbt_dev_runner', 'dbt_prod', 'CREATE') THEN
    RAISE EXCEPTION 'migrate_081: dbt_dev_runner holds a privilege on the schema dbt_prod';
  END IF;
  SELECT string_agg(c.relname, ', ') INTO bad FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname = 'dbt_prod' AND (CASE WHEN c.relkind = 'S' THEN has_sequence_privilege('dbt_dev_runner', c.oid, 'USAGE,SELECT,UPDATE')
                                          WHEN c.relkind IN ('r', 'p', 'v', 'm', 'f')
                                          THEN has_table_privilege('dbt_dev_runner', c.oid, 'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER')
                                          ELSE false END
                                     OR pg_has_role('dbt_dev_runner', c.relowner, 'USAGE'));
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_081: dbt_dev_runner holds a privilege on relations in dbt_prod: %', bad;
  END IF;

  -- (d) dbt_runner owns nothing in dbt_dev and holds no privilege on an object in it; the schema stays its own (the header says why)
  SELECT string_agg(x.name, ', ') INTO bad FROM (
    SELECT c.relname::text AS name FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
     WHERE n.nspname = 'dbt_dev' AND c.relowner = to_regrole('dbt_runner')
    UNION ALL
    SELECT p.oid::regprocedure::text FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
     WHERE n.nspname = 'dbt_dev' AND p.proowner = to_regrole('dbt_runner')
    UNION ALL
    SELECT t.typname::text FROM pg_type t JOIN pg_namespace n ON n.oid = t.typnamespace
     WHERE n.nspname = 'dbt_dev' AND t.typowner = to_regrole('dbt_runner')
  ) x;
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_081: dbt_runner still owns in dbt_dev: %', bad;
  END IF;
  SELECT string_agg(x.name, ', ') INTO bad FROM (
    SELECT c.relname::text AS name FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
     WHERE n.nspname = 'dbt_dev'
       AND CASE WHEN c.relkind = 'S' THEN has_sequence_privilege('dbt_runner', c.oid, 'USAGE,SELECT,UPDATE')
                WHEN c.relkind IN ('r', 'p', 'v', 'm', 'f') THEN has_table_privilege('dbt_runner', c.oid, 'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER')
                     OR has_any_column_privilege('dbt_runner', c.oid, 'SELECT,INSERT,UPDATE,REFERENCES')
                ELSE false END
    UNION ALL
    SELECT p.oid::regprocedure::text FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
     WHERE n.nspname = 'dbt_dev' AND EXISTS (SELECT 1 FROM aclexplode(p.proacl) a WHERE a.grantee = to_regrole('dbt_runner'))
  ) x;
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_081: dbt_runner holds a privilege on objects in dbt_dev: %', bad;
  END IF;

  -- the policy swap: the layer role's all-rows policy is there, 048's is gone, and no policy on the register names either login
  IF NOT EXISTS (SELECT 1 FROM pg_policy p
                  WHERE p.polrelid = to_regclass('lab_data.substation_master') AND p.polname = 'p_sub_pgdt_transform_read' AND p.polcmd = 'r'
                    AND p.polpermissive AND p.polroles = ARRAY[to_regrole('pgdt_transform')]::oid[]
                    AND pg_get_expr(p.polqual, p.polrelid) = 'true' AND p.polwithcheck IS NULL) THEN
    RAISE EXCEPTION 'migrate_081: the policy p_sub_pgdt_transform_read is missing or not FOR SELECT TO pgdt_transform USING (true)';
  END IF;
  SELECT string_agg(p.polname, ', ') INTO bad FROM pg_policy p
   WHERE p.polrelid = to_regclass('lab_data.substation_master')
     AND (p.polname = 'p_sub_dbt_runner_read' OR p.polroles && ARRAY[to_regrole('dbt_runner'), to_regrole('dbt_dev_runner')]::oid[]);
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_081: policies on lab_data.substation_master still name a login role: %', bad;
  END IF;

  -- (e) both logins count the register's rows that dbt_runner counted before the swap
  SELECT n INTO before_n FROM m081_counts WHERE role = 'before';
  SELECT string_agg(format('%s counts %s', role, n), ', ') INTO bad FROM m081_counts
   WHERE role IN ('dbt_runner', 'dbt_dev_runner') AND n IS DISTINCT FROM before_n;
  IF bad IS NOT NULL OR before_n IS NULL OR before_n = 0 OR (SELECT count(*) FROM m081_counts) <> 3 THEN
    RAISE EXCEPTION 'migrate_081: lab_data.substation_master: dbt_runner counted % rows before the swap; after it %', before_n, coalesce(bad, 'a count is missing');
  END IF;
END $$;

-- 8. the temporary objects, gone with the file
DROP TABLE m081_before_outside, m081_counts;
DROP VIEW m081_outside;
