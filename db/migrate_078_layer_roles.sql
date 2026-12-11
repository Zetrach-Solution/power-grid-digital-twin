-- migrate_078: the layer roles pgdt_ingest and pgdt_read hold the privileges of pgdt_platform and pgdt_ci_ro, which join them (issue #556, V9 slice 3)
--
-- Why. Decision 0065 puts one NOLOGIN group role per layer, which today's login roles join. Until now each login role held its own grants. This file
-- moves them: after it, each login role can do exactly what it could do before, and the layer role is where the privileges are written. It is a
-- move, not a change of access, and the closing block proves it.
--
--   layer role    member          (PostgreSQL 16's per-grant INHERIT option: pgdt_ci_ro is NOINHERIT, migrate_072, and still uses pgdt_read's
--   pgdt_ingest   pgdt_platform    privileges without SET ROLE)
--   pgdt_read     pgdt_ci_ro
--
-- The serve layer's role is pgdt_service_ro (migrate_016), with no member: untouched. The transform layer (pgdt_transform, dbt_runner) is slice 4;
-- pgdt_engine (slice 2), pgdt_estimation, student_ro, researcher_rw and pi_admin are not touched.
--
-- What moves, as the migrations wrote it (git grep -n 'TO pgdt_platform\|TO pgdt_ci_ro' db/):
--   pgdt_platform -> pgdt_ingest
--     018 s.2  USAGE on exp_estimation
--     018 s.4  USAGE on canonical, lab_data, public_data, metadata, raw_data, validation, staging, release; SELECT on every table and sequence in them
--     018 s.5  USAGE on every sequence in canonical, lab_data, public_data, metadata, raw_data, validation; CREATE on public_data, raw_data, staging;
--              the table-by-table writes (public_data's sixteen ingested sources: INSERT, UPDATE, DELETE, TRUNCATE; public_data.flow_measured and
--              public_data.haihen_capacity: INSERT, UPDATE, DELETE; lab_data.substation_master: INSERT, UPDATE; lab_data.estimation_run: UPDATE of
--              t2_capture_pct; canonical.correction_log: INSERT; canonical.demand: INSERT, UPDATE, DELETE; canonical.node: INSERT, UPDATE;
--              validation.station_key_map: INSERT; metadata's column_catalog, raw_ingestion, source_catalog, table_catalog: INSERT, UPDATE, DELETE);
--              INSERT, UPDATE, DELETE, TRUNCATE on every table in raw_data and staging
--     019      SELECT on lab_data.run_registration, lab_data.run_input, lab_data.champion
--     023      SELECT on lab_data.latest_ingestion
--     026      USAGE on grid; SELECT on grid.cell_500m
--     027, 031, 032, 033  SELECT on the grid crosswalks, the PV capacity tables, the feature tables and the PV weights
--     077      SELECT on the view metadata.schema_migrations
--   pgdt_ci_ro -> pgdt_read
--     072      USAGE on canonical, grid, lab_data, metadata, public_data, validation; SELECT on every relation in them; SELECT on four columns of
--              metadata.raw_ingestion (target_schema, target_table, status, loaded_at)
--     077      SELECT on the view metadata.schema_migrations
--   The list is what the files say; the move itself reads the catalogue (aclexplode over schemas, relations and columns), so a grant made by hand or
--   by a later migration moves too, and nothing is moved that is not there.
--
-- What does not move:
--   * an owner's rights, which are not grants: the tables pgdt_platform created and owns in public_data, raw_data and staging stay its own. The
--     closing message lists them.
--   * a grant whose grantor is a role the running role cannot act for: only the grantor (after S2's handover, the owner pgdt_migrator) can revoke
--     a privilege. Such a grant is neither granted nor revoked, and the closing message reports it. The SELECT that pgdt_ci_ro holds on a table
--     pgdt_platform created (granted by pgdt_platform's default privileges, migrate_072) is one.
--   * default privileges of another role: ALTER DEFAULT PRIVILEGES FOR ROLE pgdt_platform (072: SELECT to pgdt_ci_ro in public_data), FOR ROLE
--     pgdt_estimation (018: SELECT to pgdt_platform in exp_estimation) and FOR ROLE postgres (018: SELECT and the writes to pgdt_platform; 072:
--     SELECT to pgdt_ci_ro) need that role's membership or a superuser. The closing message lists each entry with the two statements the operator
--     runs for it. The running role's own default privileges that name a login role move here.
--   * EXECUTE on public_data.refresh_input_coverage() (migrate_054, 055): a function, held by pgdt_platform alone; CONNECT on the database.
--   * default_transaction_read_only, CONNECTION LIMIT and NOINHERIT stay on the login roles; the layer roles are NOLOGIN.
--
-- Row-level security. A policy names a role; a policy TO a layer role applies to its members. The seven policies that name a login role today
-- (migrate_021: p_run_pgdt_platform_read, p_run_pgdt_platform_update, p_sub_pgdt_platform_read, p_sub_pgdt_platform_insert,
-- p_sub_pgdt_platform_update; migrate_072: p_run_pgdt_ci_ro_read, p_sub_pgdt_ci_ro_read) are each replaced by the same policy for the layer role.
--
-- The proof. At the start the file takes, for each login role, has_schema_privilege over every schema, has_table_privilege over every relation,
-- has_sequence_privilege over every sequence and has_column_privilege over every column with a column grant, the policies that apply to it and its
-- own attributes, into temporary tables. At the end it takes them again: any difference stops the migration, and nothing is applied.
--
-- It runs on the warehouse of record and nowhere else, as pgdt_migrator (decision 0064; it holds CREATEROLE and so the ADMIN option on the roles it
-- creates), takes no lock longer than 10 s (GRANT, REVOKE and CREATE POLICY lock their table; apply it when no load or estimate is running), and
-- has no transaction control: Flyway runs it in one transaction.
--
-- Reversal (as pgdt_migrator, in one transaction): grant each privilege pgdt_ingest and pgdt_read hold back to pgdt_platform and pgdt_ci_ro, the
-- seven policies back to their earlier names and roles (migrate_021, migrate_072), then
--   REVOKE pgdt_ingest FROM pgdt_platform;  REVOKE pgdt_read FROM pgdt_ci_ro;  DROP OWNED BY pgdt_ingest, pgdt_read;  DROP ROLE pgdt_ingest, pgdt_read;
-- and Flyway's history row for 078.

-- 0. the refusal: only the warehouse of record
DO $$
DECLARE
  got text;
BEGIN
  SELECT system_identifier::text INTO got FROM pg_control_system();
  IF got IS DISTINCT FROM '7715257019992313899' THEN
    RAISE EXCEPTION 'migrate_078 refuses to run: this server''s system_identifier is % and the warehouse of record''s is 7715257019992313899.', got;
  END IF;
END $$;

SET LOCAL lock_timeout = '10s';

-- 1. the preconditions: PostgreSQL 16 (the per-grant INHERIT option), the two login roles, and the two row-secured tables, owned by a role the
--    running role acts for (only an owner creates or drops a policy)
DO $$
DECLARE
  missing text;
BEGIN
  IF current_setting('server_version_num')::int < 160000 THEN
    RAISE EXCEPTION 'migrate_078: PostgreSQL 16 or later is needed for GRANT ... WITH INHERIT TRUE; this server is %', current_setting('server_version');
  END IF;
  SELECT string_agg(r, ', ') INTO missing
    FROM unnest(ARRAY['pgdt_platform', 'pgdt_ci_ro']) r WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r);
  IF missing IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_078: these login roles do not exist: % (migrate_018, migrate_072)', missing;
  END IF;
  SELECT string_agg(t, ', ') INTO missing
    FROM unnest(ARRAY['lab_data.estimation_run', 'lab_data.substation_master']) t
   WHERE to_regclass(t) IS NULL
      OR NOT pg_has_role(current_user, (SELECT c.relowner FROM pg_class c WHERE c.oid = to_regclass(t)), 'USAGE');
  IF missing IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_078: these tables do not exist or are not owned by a role % acts for, so their policies cannot be replaced: %', current_user, missing;
  END IF;
END $$;

-- 2. what each login role can do now, kept for the comparison at the end
CREATE TEMP VIEW m078_logins (login, layer) AS VALUES ('pgdt_platform'::name, 'pgdt_ingest'::name), ('pgdt_ci_ro'::name, 'pgdt_read'::name);

CREATE TEMP VIEW m078_effective AS
WITH schemas AS (
  SELECT n.oid, n.nspname FROM pg_namespace n WHERE n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'
), rels AS (
  SELECT c.oid, c.relkind, format('%I.%I', s.nspname, c.relname) AS name
    FROM pg_class c JOIN schemas s ON s.oid = c.relnamespace WHERE c.relkind IN ('r', 'p', 'v', 'm', 'f', 'S')
)
SELECT l.login, 'schema' AS kind, quote_ident(s.nspname) AS object, p.priv, has_schema_privilege(l.login, s.oid, p.priv) AS held
  FROM m078_logins l, schemas s, unnest(ARRAY['USAGE', 'CREATE']) p(priv)
UNION ALL
SELECT l.login, 'table', r.name, p.priv, has_table_privilege(l.login, r.oid, p.priv)
  FROM m078_logins l, rels r, unnest(ARRAY['SELECT', 'INSERT', 'UPDATE', 'DELETE', 'TRUNCATE', 'REFERENCES', 'TRIGGER']) p(priv)
 WHERE r.relkind <> 'S'
UNION ALL
SELECT l.login, 'sequence', r.name, p.priv, has_sequence_privilege(l.login, r.oid, p.priv)
  FROM m078_logins l, rels r, unnest(ARRAY['USAGE', 'SELECT', 'UPDATE']) p(priv)
 WHERE r.relkind = 'S'
UNION ALL
SELECT l.login, 'column', r.name || '.' || quote_ident(a.attname), p.priv, has_column_privilege(l.login, r.oid, a.attnum, p.priv)
  FROM m078_logins l, rels r
  JOIN pg_attribute a ON a.attrelid = r.oid AND a.attnum > 0 AND NOT a.attisdropped AND a.attacl IS NOT NULL,
       unnest(ARRAY['SELECT', 'INSERT', 'UPDATE', 'REFERENCES']) p(priv)
 WHERE r.relkind <> 'S';

CREATE TEMP VIEW m078_policies AS
SELECT l.login, p.polrelid::regclass::text AS rel, p.polcmd, p.polpermissive,
       pg_get_expr(p.polqual, p.polrelid) AS using_expr, pg_get_expr(p.polwithcheck, p.polrelid) AS check_expr
  FROM m078_logins l, pg_policy p
 WHERE EXISTS (SELECT 1 FROM unnest(p.polroles) r WHERE CASE WHEN r = 0 THEN true ELSE pg_has_role(l.login, r, 'USAGE') END);

CREATE TEMP VIEW m078_attributes AS
SELECT r.rolname, r.rolcanlogin, r.rolinherit, r.rolconnlimit, r.rolconfig
  FROM pg_roles r JOIN m078_logins l ON l.login = r.rolname;

CREATE TEMP TABLE m078_before_effective AS SELECT * FROM m078_effective;
CREATE TEMP TABLE m078_before_policies AS SELECT * FROM m078_policies;
CREATE TEMP TABLE m078_before_attributes AS SELECT * FROM m078_attributes;

-- 3. the layer roles and their members
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'pgdt_ingest') THEN
    CREATE ROLE pgdt_ingest NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'pgdt_read') THEN
    CREATE ROLE pgdt_read NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
  END IF;
END $$;
COMMENT ON ROLE pgdt_ingest IS
  'The ingest layer''s group role (decision 0065). Holds what pgdt_platform held: reads every schema but proprietary, writes the tables dt.ingest and pipelines.sync_canonical load. Member: pgdt_platform. NOLOGIN. migrate_078.';
COMMENT ON ROLE pgdt_read IS
  'The read-only layer''s group role (decision 0065). Holds what pgdt_ci_ro held: SELECT on canonical, grid, lab_data, metadata (four columns of raw_ingestion), public_data and validation; no write. Member: pgdt_ci_ro. NOLOGIN. migrate_078.';

GRANT pgdt_ingest TO pgdt_platform WITH INHERIT TRUE;
GRANT pgdt_read TO pgdt_ci_ro WITH INHERIT TRUE;

-- 4. the grants each login role holds directly, from the catalogue. An owner's own entries are its rights, not grants, and are not listed.
--    movable: the grant was made by the object's owner, and the running role acts for that owner, so it can grant the same and revoke this one.
CREATE TEMP VIEW m078_direct AS
SELECT l.login, l.layer, 'SCHEMA' AS kind, quote_ident(n.nspname) AS object, NULL::text AS columns, x.privilege_type AS privilege,
       x.is_grantable AS grantable, x.grantor::regrole::text AS grantor,
       x.grantor = n.nspowner AND pg_has_role(current_user, n.nspowner, 'USAGE') AS movable
  FROM pg_namespace n CROSS JOIN LATERAL aclexplode(n.nspacl) x JOIN m078_logins l ON x.grantee = to_regrole(l.login)
 WHERE x.grantee <> n.nspowner AND n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'
UNION ALL
SELECT l.login, l.layer, CASE WHEN c.relkind = 'S' THEN 'SEQUENCE' ELSE 'TABLE' END, format('%I.%I', n.nspname, c.relname), NULL,
       x.privilege_type, x.is_grantable, x.grantor::regrole::text,
       x.grantor = c.relowner AND pg_has_role(current_user, c.relowner, 'USAGE')
  FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace CROSS JOIN LATERAL aclexplode(c.relacl) x
  JOIN m078_logins l ON x.grantee = to_regrole(l.login)
 WHERE x.grantee <> c.relowner AND c.relkind IN ('r', 'p', 'v', 'm', 'f', 'S') AND n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'
UNION ALL
SELECT l.login, l.layer, 'TABLE', format('%I.%I', n.nspname, c.relname), quote_ident(a.attname),
       x.privilege_type, x.is_grantable, x.grantor::regrole::text,
       x.grantor = c.relowner AND pg_has_role(current_user, c.relowner, 'USAGE')
  FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid JOIN pg_namespace n ON n.oid = c.relnamespace
  CROSS JOIN LATERAL aclexplode(a.attacl) x JOIN m078_logins l ON x.grantee = to_regrole(l.login)
 WHERE x.grantee <> c.relowner AND a.attnum > 0 AND NOT a.attisdropped AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
   AND n.nspname !~ '^pg_' AND n.nspname <> 'information_schema';

-- default privileges that name a login role. movable: the running role's own (ALTER DEFAULT PRIVILEGES with no FOR ROLE), and it is not a superuser
-- (a superuser's are FOR ROLE postgres, which this file does not change)
CREATE TEMP VIEW m078_default_entries AS
SELECT l.login, l.layer, d.defaclrole::regrole::text AS creator, n.nspname::text AS schema,
       CASE d.defaclobjtype WHEN 'r' THEN 'TABLES' WHEN 'S' THEN 'SEQUENCES' WHEN 'f' THEN 'FUNCTIONS' WHEN 'T' THEN 'TYPES' WHEN 'n' THEN 'SCHEMAS' END AS objects,
       x.privilege_type AS privilege, x.is_grantable AS grantable,
       d.defaclrole = to_regrole(current_user) AND NOT (SELECT r.rolsuper FROM pg_roles r WHERE r.rolname = current_user) AS movable
  FROM pg_default_acl d LEFT JOIN pg_namespace n ON n.oid = d.defaclnamespace CROSS JOIN LATERAL aclexplode(d.defaclacl) x
  JOIN m078_logins l ON x.grantee = to_regrole(l.login);

CREATE TEMP TABLE m078_grants AS SELECT * FROM m078_direct;
CREATE TEMP TABLE m078_defaults AS SELECT * FROM m078_default_entries;

-- 5. the move: every movable grant to the layer role first, then away from the login role (no CASCADE: a grant the login role passed on stops the file)
DO $$
DECLARE
  g record;
BEGIN
  FOR g IN SELECT * FROM m078_grants WHERE movable ORDER BY login, kind, object, columns, privilege LOOP
    EXECUTE format('GRANT %s%s ON %s %s TO %I%s', g.privilege, coalesce(' (' || g.columns || ')', ''), g.kind, g.object, g.layer,
                   CASE WHEN g.grantable THEN ' WITH GRANT OPTION' ELSE '' END);
  END LOOP;
  FOR g IN SELECT * FROM m078_defaults WHERE movable ORDER BY login, schema, objects, privilege LOOP
    EXECUTE format('ALTER DEFAULT PRIVILEGES%s GRANT %s ON %s TO %I%s', coalesce(' IN SCHEMA ' || quote_ident(g.schema), ''), g.privilege, g.objects,
                   g.layer, CASE WHEN g.grantable THEN ' WITH GRANT OPTION' ELSE '' END);
  END LOOP;
  FOR g IN SELECT * FROM m078_grants WHERE movable ORDER BY login, kind, object, columns, privilege LOOP
    EXECUTE format('REVOKE %s%s ON %s %s FROM %I', g.privilege, coalesce(' (' || g.columns || ')', ''), g.kind, g.object, g.login);
  END LOOP;
  FOR g IN SELECT * FROM m078_defaults WHERE movable ORDER BY login, schema, objects, privilege LOOP
    EXECUTE format('ALTER DEFAULT PRIVILEGES%s REVOKE %s ON %s FROM %I', coalesce(' IN SCHEMA ' || quote_ident(g.schema), ''), g.privilege, g.objects,
                   g.login);
  END LOOP;
END $$;

-- 6. the policies: each one that names a login role, replaced by the same policy for its layer role
DROP POLICY IF EXISTS p_run_pgdt_platform_read ON lab_data.estimation_run;
DROP POLICY IF EXISTS p_run_pgdt_platform_update ON lab_data.estimation_run;
DROP POLICY IF EXISTS p_run_pgdt_ci_ro_read ON lab_data.estimation_run;
DROP POLICY IF EXISTS p_sub_pgdt_platform_read ON lab_data.substation_master;
DROP POLICY IF EXISTS p_sub_pgdt_platform_insert ON lab_data.substation_master;
DROP POLICY IF EXISTS p_sub_pgdt_platform_update ON lab_data.substation_master;
DROP POLICY IF EXISTS p_sub_pgdt_ci_ro_read ON lab_data.substation_master;
CREATE POLICY p_run_pgdt_ingest_read ON lab_data.estimation_run FOR SELECT TO pgdt_ingest USING (true);
CREATE POLICY p_run_pgdt_ingest_update ON lab_data.estimation_run FOR UPDATE TO pgdt_ingest USING (true) WITH CHECK (true);
CREATE POLICY p_run_pgdt_read_read ON lab_data.estimation_run FOR SELECT TO pgdt_read USING (true);
CREATE POLICY p_sub_pgdt_ingest_read ON lab_data.substation_master FOR SELECT TO pgdt_ingest USING (true);
CREATE POLICY p_sub_pgdt_ingest_insert ON lab_data.substation_master FOR INSERT TO pgdt_ingest WITH CHECK (true);
CREATE POLICY p_sub_pgdt_ingest_update ON lab_data.substation_master FOR UPDATE TO pgdt_ingest USING (true) WITH CHECK (true);
CREATE POLICY p_sub_pgdt_read_read ON lab_data.substation_master FOR SELECT TO pgdt_read USING (true);

-- 7. the assertions
DO $$
DECLARE
  bad text;
BEGIN
  -- the layer roles: NOLOGIN, no superuser, no bypass of row-level security, members of nothing; each has its login role as an inheriting member,
  -- and no member but that one and the role that created it
  SELECT string_agg(r, ', ') INTO bad FROM unnest(ARRAY['pgdt_ingest', 'pgdt_read']) r
   WHERE NOT EXISTS (SELECT 1 FROM pg_roles x WHERE x.rolname = r AND NOT x.rolcanlogin AND NOT x.rolsuper AND NOT x.rolbypassrls
                       AND NOT x.rolcreatedb AND NOT x.rolcreaterole AND NOT x.rolreplication)
      OR EXISTS (SELECT 1 FROM pg_auth_members m WHERE m.member = to_regrole(r));
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_078: these layer roles have the wrong attributes or are members of a role: %', bad;
  END IF;
  SELECT string_agg(l.login || ' in ' || l.layer, ', ') INTO bad FROM m078_logins l
   WHERE NOT EXISTS (SELECT 1 FROM pg_auth_members m WHERE m.roleid = to_regrole(l.layer) AND m.member = to_regrole(l.login) AND m.inherit_option);
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_078: no inheriting membership: %', bad;
  END IF;
  SELECT string_agg(m.member::regrole::text || ' in ' || l.layer, ', ') INTO bad
    FROM m078_logins l JOIN pg_auth_members m ON m.roleid = to_regrole(l.layer)
   WHERE m.member NOT IN (to_regrole(l.login), to_regrole(current_user));
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_078: a layer role has a member other than its login role: %', bad;
  END IF;

  -- the move changed no access: every privilege of each login role, every policy that applies to it, and its own attributes are as they were
  SELECT string_agg(format('%s %s %s on %s %s', d.side, d.login, d.priv, d.kind, d.object), '; ') INTO bad
    FROM (SELECT 'before, not after:' AS side, * FROM (SELECT * FROM m078_before_effective EXCEPT SELECT * FROM m078_effective) b
          UNION ALL
          SELECT 'after, not before:', * FROM (SELECT * FROM m078_effective EXCEPT SELECT * FROM m078_before_effective) a
          LIMIT 20) d;
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_078: a login role''s effective privileges changed: %', bad;
  END IF;
  IF EXISTS (SELECT * FROM m078_before_policies EXCEPT SELECT * FROM m078_policies)
     OR EXISTS (SELECT * FROM m078_policies EXCEPT SELECT * FROM m078_before_policies) THEN
    RAISE EXCEPTION 'migrate_078: the row-level policies that apply to a login role changed';
  END IF;
  SELECT string_agg(format('%s on %s', p.polname, p.polrelid::regclass), ', ') INTO bad
    FROM pg_policy p, m078_logins l WHERE to_regrole(l.login) = ANY (p.polroles);
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_078: these policies still name a login role: %', bad;
  END IF;
  IF EXISTS (SELECT * FROM m078_before_attributes EXCEPT SELECT * FROM m078_attributes)
     OR EXISTS (SELECT * FROM m078_attributes EXCEPT SELECT * FROM m078_before_attributes) THEN
    RAISE EXCEPTION 'migrate_078: a login role''s attributes changed (LOGIN, INHERIT, CONNECTION LIMIT or its settings)';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'pgdt_ci_ro' AND 'default_transaction_read_only=on' = ANY (rolconfig)) THEN
    RAISE EXCEPTION 'migrate_078: pgdt_ci_ro is no longer read-only by default';
  END IF;

  -- nothing movable is left on a login role: the catalogue read again holds no grant or default privilege this role could have moved
  SELECT string_agg(format('%s %s on %s %s%s', g.login, g.privilege, g.kind, g.object, coalesce(' (' || g.columns || ')', '')), '; ') INTO bad
    FROM m078_direct g WHERE g.movable;
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_078: a login role still holds directly: %', bad;
  END IF;
  SELECT string_agg(format('%s %s on %s in %s', g.login, g.privilege, g.objects, coalesce(g.schema, 'every schema')), '; ') INTO bad
    FROM m078_default_entries g WHERE g.movable;
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_078: the running role''s default privileges still name a login role: %', bad;
  END IF;
END $$;

-- 8. the closing message, for the operator: what stays on a login role and why, and the default privileges only their owner or a superuser can move
DO $$
DECLARE
  msg text;
BEGIN
  SELECT string_agg(format('%s owns %s.%s', c.relowner::regrole, n.nspname, c.relname), '; ' ORDER BY n.nspname, c.relname) INTO msg
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE c.relowner IN (SELECT to_regrole(login) FROM m078_logins) AND c.relkind IN ('r', 'p', 'v', 'm', 'f', 'S');
  RAISE NOTICE 'migrate_078: owned, not granted, so they stay with the login role: %', coalesce(msg, 'none');
  SELECT string_agg(format('%s %s on %s %s%s (granted by %s)', login, privilege, kind, object, coalesce(' (' || columns || ')', ''), grantor), '; '
                    ORDER BY login, kind, object, columns, privilege) INTO msg
    FROM m078_grants WHERE NOT movable;
  RAISE NOTICE 'migrate_078: granted by a role % does not act for, so reported and not moved: %', current_user, coalesce(msg, 'none');
  SELECT string_agg(format('ALTER DEFAULT PRIVILEGES FOR ROLE %I%s GRANT %s ON %s TO %I%s; ALTER DEFAULT PRIVILEGES FOR ROLE %I%s REVOKE %s ON %s FROM %I;',
                           creator, coalesce(' IN SCHEMA ' || quote_ident(schema), ''), privilege, objects, layer,
                           CASE WHEN grantable THEN ' WITH GRANT OPTION' ELSE '' END,
                           creator, coalesce(' IN SCHEMA ' || quote_ident(schema), ''), privilege, objects, login), ' '
                    ORDER BY creator, schema, objects, login, privilege) INTO msg
    FROM m078_defaults WHERE NOT movable;
  RAISE NOTICE 'migrate_078: for the operator, as each creator or a superuser (default privileges this role cannot change): %', coalesce(msg, 'none');
END $$;

-- 9. the temporary objects, gone with the file
DROP TABLE m078_before_effective, m078_before_policies, m078_before_attributes, m078_grants, m078_defaults;
DROP VIEW m078_default_entries, m078_direct, m078_attributes, m078_policies, m078_effective, m078_logins;
