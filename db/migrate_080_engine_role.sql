-- migrate_080: the login role pgdt_engine, which the published estimate runs as (issue #807, V9 slice 2; decision 0065 point 1 as 0075 amends it)
--
-- Why. pgdt_pipeline's estimate task ran pipelines/persist_stage2_fy2024.py as dt/db's default docker exec user, pgdt_platform, a member of
-- pgdt_ingest (migrate_078): the estimate held every loader's writes, and a loader held the right to replace the published estimate. After this
-- file the estimate has a login of its own, which reads what the estimate reads and writes four relations, and creates nothing.
--
-- The role. LOGIN NOINHERIT, no superuser, no CREATEDB, CREATEROLE, REPLICATION or BYPASSRLS, CONNECTION LIMIT 2, no password (the Lead sets
-- one from the secret: ALTER ROLE pgdt_engine PASSWORD ...), and a member of no role: its rights are a writer's of four relations, unlike any
-- layer's (decision 0065 point 4). dt/db connects it only over the DSN in the file PGDT_ENGINE_DSN_FILE names (dt/db/client.py, DSN_FILE_ROLES).
--
-- What it reads: every schema-qualified relation in the SQL of pipelines/persist_stage2_fy2024.py and of every module of this repository it
-- imports, transitively, with the engine the registry loads (conf/model/engines/national_estimate.yaml: dt/engine/estimate/national_estimate.py
-- and dt/engine/estimate/v6_5). The closure has no relation name built at run time: dt/registry/runs.py's collect_inputs names its tables from
-- the constant dt/registry/fingerprint.py ENGINE_TABLES. Each relation in step 4 names the module that reads it. Not read, though a module of the
-- closure names it in a docstring: metadata.raw_ingestion (runs.py reads it through the view lab_data.latest_ingestion, migrate_023) and
-- validation.station_key_map (dt/core/naming.py). So no validation relation is granted: the closure reads none (decision 0069 would allow it).
--
-- What it writes, exactly what the estimate does:
--   lab_data.estimated_demand   DELETE, INSERT (persist's DELETE_SQL and the \copy load, one transaction per area; the partitions are reached
--                               through the parent), SELECT (the row-count check)
--   lab_data.estimation_run     SELECT, INSERT, UPDATE (persist's SLOT_SQL: INSERT ... ON CONFLICT (run_id) DO UPDATE)
--   lab_data.run_registration   SELECT, INSERT, and USAGE on its id sequence (dt/registry/runs.py register)
--   lab_data.run_input          SELECT, INSERT (the same statement; the table has no sequence)
-- lab_data.champion is read, not written: only dt/registry/runs.py promote writes it, and the estimate never calls it.
--
-- Row-level security. lab_data.estimation_run and lab_data.substation_master have it (db/init/09_rls_policies.sql; migrations 021, 048, 072,
-- 078), and a role no policy names sees no row and inserts none. Four all-rows policies, nothing narrower: p_run_pgdt_engine_read,
-- p_run_pgdt_engine_insert and p_run_pgdt_engine_update on estimation_run, p_sub_pgdt_engine_read on substation_master. A row-scoped
-- (TEPCO-only) policy was the firewall form of #555, which decision 0069 retired. The three other relations it writes must not have row
-- security: the preconditions stop the file if one does.
--
-- The run-time DDL goes in the same change: persist ran the whole of db/migrate_008_year_agnostic_demand.sql on every published run, which a
-- role that creates nothing cannot do. The schema is Flyway's (decision 0064); the partitions it made exist, and a later year is pg_partman's or
-- a migration's (decision 0061).
--
-- The proof, at the end: the role's attributes and no membership; CREATE on no schema; INSERT, UPDATE, DELETE, TRUNCATE, TRIGGER or REFERENCES on
-- nothing but the declared writes; SELECT on exactly the declared relations and USAGE on exactly the declared schemas (a relation or schema PUBLIC
-- holds the privilege on is every role's, and left out of "more", as in migrate_079); USAGE on the one declared sequence and UPDATE on none;
-- nothing on proprietary, if it exists; and, as pgdt_engine, the counts of lab_data.substation_master and lab_data.estimation_run equal the
-- running role's. For that count the running role is given SET on pgdt_engine (a CREATEROLE creator holds ADMIN on the role it makes, but not
-- SET, in PostgreSQL 16) and the grant is revoked at once.
--
-- It runs on the warehouse of record and nowhere else, as pgdt_migrator (decision 0064; it holds CREATEROLE and so the ADMIN option on the role it
-- creates), takes no lock longer than 10 s (GRANT and CREATE POLICY lock their table; apply it when no estimate or load is running), and has no
-- transaction control: Flyway runs it in one transaction.
--
-- Reversal (as pgdt_migrator, in one transaction):
--   DROP POLICY p_run_pgdt_engine_read ON lab_data.estimation_run;  DROP POLICY p_run_pgdt_engine_insert ON lab_data.estimation_run;
--   DROP POLICY p_run_pgdt_engine_update ON lab_data.estimation_run;  DROP POLICY p_sub_pgdt_engine_read ON lab_data.substation_master;
--   DROP OWNED BY pgdt_engine;  DROP ROLE pgdt_engine;
-- and Flyway's history row for 080. pgdt_pipeline's estimate task then fails until it runs as pgdt_platform again (the change of #807, reverted).

-- 0. the refusal: only the warehouse of record
DO $$
DECLARE
  got text;
BEGIN
  SELECT system_identifier::text INTO got FROM pg_control_system();
  IF got IS DISTINCT FROM '7715257019992313899' THEN
    RAISE EXCEPTION 'migrate_080 refuses to run: this server''s system_identifier is % and the warehouse of record''s is 7715257019992313899.', got;
  END IF;
END $$;

SET LOCAL lock_timeout = '10s';

-- 1. the preconditions: PostgreSQL 16 (GRANT ... WITH SET), the four relations it writes, the two row-secured tables owned by a role the running
--    role acts for (only an owner creates a policy), and no row security on the three written relations that get no policy
DO $$
DECLARE
  missing text;
BEGIN
  IF current_setting('server_version_num')::int < 160000 THEN
    RAISE EXCEPTION 'migrate_080: PostgreSQL 16 or later is needed for GRANT ... WITH SET; this server is %', current_setting('server_version');
  END IF;
  SELECT string_agg(t, ', ') INTO missing
    FROM unnest(ARRAY['lab_data.estimated_demand', 'lab_data.estimation_run', 'lab_data.run_registration', 'lab_data.run_input',
                      'lab_data.run_registration_reg_id_seq']) t
   WHERE to_regclass(t) IS NULL;
  IF missing IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_080: these relations do not exist: % (migrate_008, migrate_019)', missing;
  END IF;
  SELECT string_agg(t, ', ') INTO missing
    FROM unnest(ARRAY['lab_data.estimation_run', 'lab_data.substation_master']) t
   WHERE to_regclass(t) IS NULL
      OR NOT pg_has_role(current_user, (SELECT c.relowner FROM pg_class c WHERE c.oid = to_regclass(t)), 'USAGE');
  IF missing IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_080: these tables do not exist or are not owned by a role % acts for, so their policies cannot be made: %', current_user, missing;
  END IF;
  SELECT string_agg(t, ', ') INTO missing
    FROM unnest(ARRAY['lab_data.estimated_demand', 'lab_data.run_registration', 'lab_data.run_input']) t
   WHERE (SELECT c.relrowsecurity FROM pg_class c WHERE c.oid = to_regclass(t));
  IF missing IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_080: row security is on for %, which pgdt_engine writes and this file gives no policy', missing;
  END IF;
END $$;

-- 2. the role: a login of its own, a member of no role, no password
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'pgdt_engine') THEN
    CREATE ROLE pgdt_engine LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS CONNECTION LIMIT 2;
  END IF;
END $$;
COMMENT ON ROLE pgdt_engine IS
  'The published estimate''s login (decision 0065 point 1, as 0075 amends it): pipelines/persist_stage2_fy2024.py as pgdt_pipeline''s estimate task runs it. Reads what the estimate reads; writes lab_data.estimated_demand, lab_data.estimation_run, lab_data.run_registration and lab_data.run_input; creates nothing; a member of no role. Connects over the DSN in PGDT_ENGINE_DSN_FILE; the password is the Lead''s. migrate_080.';

-- 3. the schemas it reads
GRANT USAGE ON SCHEMA canonical, lab_data, public_data TO pgdt_engine;

-- 4. what it reads, each relation with the module that reads it
GRANT SELECT ON lab_data.estimated_demand TO pgdt_engine;              -- pipelines/persist_stage2_fy2024.py (the row-count check after the load)
GRANT SELECT ON lab_data.estimation_run TO pgdt_engine;                -- pipelines/persist_stage2_fy2024.py (SLOT_SQL's ON CONFLICT DO UPDATE)
GRANT SELECT ON lab_data.run_registration TO pgdt_engine;              -- dt/registry/runs.py (latest, register)
GRANT SELECT ON lab_data.run_input TO pgdt_engine;                     -- dt/registry/runs.py (latest)
GRANT SELECT ON lab_data.champion TO pgdt_engine;                      -- pipelines/persist_stage2_fy2024.py (champion, a trial's parent); read only
GRANT SELECT ON lab_data.latest_ingestion TO pgdt_engine;              -- dt/registry/runs.py (_latest_load)
GRANT SELECT ON lab_data.pv_regional_gen TO pgdt_engine;               -- dt/engine/estimate/v6_5/engine.py; dt/registry/fingerprint.py ENGINE_TABLES
GRANT SELECT ON lab_data.substation_master TO pgdt_engine;             -- dt/engine/estimate/v6_5/engine.py; dt/registry/fingerprint.py ENGINE_TABLES
GRANT SELECT ON public_data.pv_curtailment_fy2024 TO pgdt_engine;      -- dt/engine/estimate/v6_5/engine.py
GRANT SELECT ON public_data.flow_estimation_input TO pgdt_engine;      -- dt/engine/estimate/v6_5/engine.py (the TEPCO calibration); fingerprint.py
GRANT SELECT ON public_data.econ_census_mesh_1km TO pgdt_engine;       -- dt/engine/estimate/v6_5/engine.py; dt/registry/fingerprint.py ENGINE_TABLES
GRANT SELECT ON public_data.census_mesh_1km TO pgdt_engine;            -- dt/engine/estimate/v6_5/engine.py; dt/registry/fingerprint.py ENGINE_TABLES
GRANT SELECT ON canonical.substation_pv TO pgdt_engine;                -- dt/engine/estimate/v6_5/engine.py; dt/registry/fingerprint.py ENGINE_TABLES
GRANT SELECT ON canonical.mesh_substation_allocation TO pgdt_engine;   -- dt/engine/estimate/v6_5/engine.py; dt/registry/fingerprint.py ENGINE_TABLES
GRANT SELECT ON canonical.haihen_roster TO pgdt_engine;                -- dt/engine/estimate/v6_5/engine.py; dt/registry/fingerprint.py ENGINE_TABLES

-- 5. what it writes, and nothing else
GRANT DELETE, INSERT ON lab_data.estimated_demand TO pgdt_engine;     -- persist: DELETE_SQL, then the load
GRANT INSERT, UPDATE ON lab_data.estimation_run TO pgdt_engine;       -- persist: SLOT_SQL
GRANT INSERT ON lab_data.run_registration TO pgdt_engine;             -- dt/registry/runs.py register (append-only by trigger, migrate_019)
GRANT INSERT ON lab_data.run_input TO pgdt_engine;                    -- dt/registry/runs.py register (append-only by trigger, migrate_019)
GRANT USAGE ON SEQUENCE lab_data.run_registration_reg_id_seq TO pgdt_engine;

-- 6. the row-level policies: all rows, where row security needs one, and nothing narrower
DROP POLICY IF EXISTS p_run_pgdt_engine_read ON lab_data.estimation_run;
DROP POLICY IF EXISTS p_run_pgdt_engine_insert ON lab_data.estimation_run;
DROP POLICY IF EXISTS p_run_pgdt_engine_update ON lab_data.estimation_run;
DROP POLICY IF EXISTS p_sub_pgdt_engine_read ON lab_data.substation_master;
CREATE POLICY p_run_pgdt_engine_read ON lab_data.estimation_run FOR SELECT TO pgdt_engine USING (true);
CREATE POLICY p_run_pgdt_engine_insert ON lab_data.estimation_run FOR INSERT TO pgdt_engine WITH CHECK (true);
CREATE POLICY p_run_pgdt_engine_update ON lab_data.estimation_run FOR UPDATE TO pgdt_engine USING (true) WITH CHECK (true);
CREATE POLICY p_sub_pgdt_engine_read ON lab_data.substation_master FOR SELECT TO pgdt_engine USING (true);

-- 7. what the file declares, for the proof
CREATE TEMP VIEW m080_declared_usage (nsp) AS VALUES
  ('canonical'),
  ('lab_data'),
  ('public_data');

CREATE TEMP VIEW m080_declared_select (rel) AS VALUES
  ('lab_data.estimated_demand'),
  ('lab_data.estimation_run'),
  ('lab_data.run_registration'),
  ('lab_data.run_input'),
  ('lab_data.champion'),
  ('lab_data.latest_ingestion'),
  ('lab_data.pv_regional_gen'),
  ('lab_data.substation_master'),
  ('public_data.pv_curtailment_fy2024'),
  ('public_data.flow_estimation_input'),
  ('public_data.econ_census_mesh_1km'),
  ('public_data.census_mesh_1km'),
  ('canonical.substation_pv'),
  ('canonical.mesh_substation_allocation'),
  ('canonical.haihen_roster');

CREATE TEMP VIEW m080_declared_write (rel, priv) AS VALUES
  ('lab_data.estimated_demand', 'DELETE'),
  ('lab_data.estimated_demand', 'INSERT'),
  ('lab_data.estimation_run', 'INSERT'),
  ('lab_data.estimation_run', 'UPDATE'),
  ('lab_data.run_registration', 'INSERT'),
  ('lab_data.run_input', 'INSERT');

-- what pgdt_engine can do on every relation outside the system schemas: a relation PUBLIC reads is every role's and left out of "more" unless declared
CREATE TEMP VIEW m080_readable (rel) AS
SELECT format('%s.%s', n.nspname, c.relname)
  FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
 WHERE c.relkind IN ('r', 'p', 'v', 'm', 'f') AND n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'
   AND has_table_privilege('pgdt_engine', c.oid, 'SELECT')
   AND (format('%s.%s', n.nspname, c.relname) IN (SELECT rel FROM m080_declared_select)
        OR NOT EXISTS (SELECT 1 FROM aclexplode(c.relacl) x WHERE x.grantee = 0 AND x.privilege_type = 'SELECT'));

CREATE TEMP VIEW m080_usable (nsp) AS
SELECT n.nspname::text
  FROM pg_namespace n
 WHERE n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'
   AND has_schema_privilege('pgdt_engine', n.oid, 'USAGE')
   AND (n.nspname IN (SELECT nsp FROM m080_declared_usage)
        OR NOT EXISTS (SELECT 1 FROM aclexplode(n.nspacl) x WHERE x.grantee = 0 AND x.privilege_type = 'USAGE'));

CREATE TEMP VIEW m080_writable (rel, priv) AS
SELECT format('%s.%s', n.nspname, c.relname), p.priv
  FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace,
       unnest(ARRAY['INSERT', 'UPDATE', 'DELETE', 'TRUNCATE', 'TRIGGER', 'REFERENCES']) p(priv)
 WHERE c.relkind IN ('r', 'p', 'v', 'm', 'f') AND n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'
   AND (CASE WHEN p.priv IN ('INSERT', 'UPDATE', 'REFERENCES') THEN has_any_column_privilege('pgdt_engine', c.oid, p.priv)
             ELSE has_table_privilege('pgdt_engine', c.oid, p.priv) END);

-- 8. the assertions
DO $$
DECLARE
  bad text;
BEGIN
  -- the role: its attributes, and a member of no role
  IF NOT EXISTS (SELECT 1 FROM pg_roles x WHERE x.rolname = 'pgdt_engine' AND x.rolcanlogin AND NOT x.rolinherit AND NOT x.rolsuper
                   AND NOT x.rolcreatedb AND NOT x.rolcreaterole AND NOT x.rolreplication AND NOT x.rolbypassrls AND x.rolconnlimit = 2) THEN
    RAISE EXCEPTION 'migrate_080: pgdt_engine has the wrong attributes (LOGIN NOINHERIT, no superuser, CREATEDB, CREATEROLE, REPLICATION or BYPASSRLS, CONNECTION LIMIT 2)';
  END IF;
  SELECT string_agg(m.roleid::regrole::text, ', ') INTO bad FROM pg_auth_members m WHERE m.member = to_regrole('pgdt_engine');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_080: pgdt_engine is a member of a role: %', bad;
  END IF;

  -- it creates nothing
  SELECT string_agg(nspname, ', ') INTO bad FROM pg_namespace
   WHERE nspname !~ '^pg_' AND nspname <> 'information_schema' AND has_schema_privilege('pgdt_engine', oid, 'CREATE');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_080: pgdt_engine can create objects in: %', bad;
  END IF;

  -- it writes the declared relations, and nothing else
  SELECT string_agg(d.rel || ':' || d.priv, ', ') INTO bad
    FROM (SELECT * FROM m080_declared_write EXCEPT SELECT * FROM m080_writable) d;
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_080: pgdt_engine cannot write what the estimate writes: %', bad;
  END IF;
  SELECT string_agg(w.rel || ':' || w.priv, ', ') INTO bad
    FROM (SELECT * FROM m080_writable EXCEPT SELECT * FROM m080_declared_write) w;
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_080: pgdt_engine can write more than the estimate writes: %', bad;
  END IF;
  IF NOT has_sequence_privilege('pgdt_engine', 'lab_data.run_registration_reg_id_seq', 'USAGE') THEN
    RAISE EXCEPTION 'migrate_080: pgdt_engine cannot use lab_data.run_registration_reg_id_seq';
  END IF;
  SELECT string_agg(n.nspname || '.' || c.relname, ', ') INTO bad
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE c.relkind = 'S' AND n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'
     AND (has_sequence_privilege('pgdt_engine', c.oid, 'UPDATE')
          OR (has_sequence_privilege('pgdt_engine', c.oid, 'USAGE') AND c.oid <> 'lab_data.run_registration_reg_id_seq'::regclass
              AND NOT EXISTS (SELECT 1 FROM aclexplode(c.relacl) x WHERE x.grantee = 0 AND x.privilege_type = 'USAGE')));
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_080: pgdt_engine can use or set sequences beyond lab_data.run_registration_reg_id_seq: %', bad;
  END IF;

  -- it reads exactly the declared relations and uses exactly the declared schemas, no more and not one fewer
  SELECT string_agg(d.rel, ', ') INTO bad FROM m080_declared_select d
   WHERE to_regclass(d.rel) IS NULL OR NOT has_table_privilege('pgdt_engine', to_regclass(d.rel), 'SELECT');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_080: pgdt_engine cannot read relations the estimate reads: %', bad;
  END IF;
  SELECT string_agg(r.rel, ', ') INTO bad FROM m080_readable r WHERE r.rel NOT IN (SELECT rel FROM m080_declared_select);
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_080: pgdt_engine can read relations the estimate does not read: %', bad;
  END IF;
  SELECT string_agg(d.nsp, ', ') INTO bad FROM m080_declared_usage d WHERE NOT has_schema_privilege('pgdt_engine', d.nsp, 'USAGE');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_080: pgdt_engine cannot use schemas the estimate reads: %', bad;
  END IF;
  SELECT string_agg(u.nsp, ', ') INTO bad FROM m080_usable u WHERE u.nsp NOT IN (SELECT nsp FROM m080_declared_usage);
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_080: pgdt_engine can use schemas the estimate does not read: %', bad;
  END IF;

  -- nothing on proprietary, if it still exists
  IF to_regnamespace('proprietary') IS NOT NULL THEN
    IF has_schema_privilege('pgdt_engine', 'proprietary', 'USAGE') OR has_schema_privilege('pgdt_engine', 'proprietary', 'CREATE') THEN
      RAISE EXCEPTION 'migrate_080: pgdt_engine holds a privilege on the schema proprietary';
    END IF;
    SELECT string_agg(c.relname, ', ') INTO bad FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
     WHERE n.nspname = 'proprietary' AND c.relkind IN ('r', 'p', 'v', 'm', 'f', 'S')
       AND has_table_privilege('pgdt_engine', c.oid, 'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER');
    IF bad IS NOT NULL THEN
      RAISE EXCEPTION 'migrate_080: pgdt_engine holds a privilege on relations in proprietary: %', bad;
    END IF;
  END IF;

  -- the four policies, all rows
  SELECT string_agg(e.polname, ', ') INTO bad
    FROM (VALUES ('lab_data.estimation_run', 'p_run_pgdt_engine_read', 'r'), ('lab_data.estimation_run', 'p_run_pgdt_engine_insert', 'a'),
                 ('lab_data.estimation_run', 'p_run_pgdt_engine_update', 'w'), ('lab_data.substation_master', 'p_sub_pgdt_engine_read', 'r')) e(rel, polname, cmd)
   WHERE NOT EXISTS (SELECT 1 FROM pg_policy p
                      WHERE p.polrelid = to_regclass(e.rel) AND p.polname = e.polname AND p.polcmd::text = e.cmd AND p.polpermissive
                        AND p.polroles = ARRAY[to_regrole('pgdt_engine')]::oid[]
                        AND coalesce(pg_get_expr(p.polqual, p.polrelid), 'true') = 'true'
                        AND coalesce(pg_get_expr(p.polwithcheck, p.polrelid), 'true') = 'true');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_080: these policies are missing or not all-rows: %', bad;
  END IF;
END $$;

-- 9. readable, not only granted: as pgdt_engine the two row-secured tables count what the running role counts. The running role takes SET on
--    pgdt_engine for the count alone, and gives it back.
DO $$
DECLARE
  owner_sub bigint;
  owner_run bigint;
  role_sub bigint;
  role_run bigint;
BEGIN
  EXECUTE format('GRANT pgdt_engine TO %I WITH INHERIT FALSE, SET TRUE', current_user);
  SELECT count(*) INTO owner_sub FROM lab_data.substation_master;
  SELECT count(*) INTO owner_run FROM lab_data.estimation_run;
  SET LOCAL ROLE pgdt_engine;
  SELECT count(*) INTO role_sub FROM lab_data.substation_master;
  SELECT count(*) INTO role_run FROM lab_data.estimation_run;
  RESET ROLE;
  EXECUTE format('REVOKE pgdt_engine FROM %I', current_user);
  IF role_sub IS DISTINCT FROM owner_sub OR owner_sub = 0 THEN
    RAISE EXCEPTION 'migrate_080: as pgdt_engine lab_data.substation_master has % rows; the running role sees %', role_sub, owner_sub;
  END IF;
  IF role_run IS DISTINCT FROM owner_run OR owner_run = 0 THEN
    RAISE EXCEPTION 'migrate_080: as pgdt_engine lab_data.estimation_run has % rows; the running role sees %', role_run, owner_run;
  END IF;
END $$;

-- 10. the temporary objects, gone with the file
DROP VIEW m080_writable, m080_usable, m080_readable, m080_declared_write, m080_declared_select, m080_declared_usage;
