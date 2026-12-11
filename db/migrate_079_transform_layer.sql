-- migrate_079: the layer role pgdt_transform holds the privileges of dbt_runner, which joins it (issue #557, V9 slice 4)
--
-- Written from dbt/grants.yml (the keys layer_role, usage, usage_by_migration, select and select_by_migration); tests/unit/test_migrate_079.py fails if
-- the two disagree.
--
-- Why. Decision 0065 puts one NOLOGIN group role per layer, which today's login roles join; migrate_078 did it for the ingest and read-only layers. This
-- file does it for the transform layer: after it, dbt_runner can read exactly what it could read before, and pgdt_transform is where the privileges are
-- written. It is a move, not a change of access, and the closing block proves it.
--
--   layer role       member       (PostgreSQL 16's per-grant INHERIT option: dbt_runner is NOINHERIT, migrate_030, and still uses pgdt_transform's
--   pgdt_transform   dbt_runner    privileges without SET ROLE)
--
-- What moves, as the migrations wrote it (git grep -n 'TO dbt_runner' db/), every line of it declared in dbt/grants.yml:
--     030  USAGE on canonical, public_data; SELECT on the four relations of `select`
--     034  USAGE on grid; SELECT on the nine grid relations of select_by_migration "034"
--     040  SELECT on public_data.flow_estimation_input
--     047  USAGE on lab_data; SELECT on five relations, among them the view canonical.v_station_key_master
--     049, 050, 051, 052, 057, 065, 073  SELECT on the relations of select_by_migration under the same number
--   The list is what the files say; the move itself reads the catalogue (aclexplode over schemas, relations and columns), so a grant made by hand or
--   by a later migration moves too, and nothing is moved that is not there. The closing assertion then holds what dbt_runner can read to grants.yml.
--
-- What does not move:
--   * an owner's rights, which are not grants: dbt_runner owns dbt_dev and dbt_prod (030, 061) and every relation dbt builds in them. They stay its own.
--   * the login, CONNECTION LIMIT 2, NOINHERIT and statement_timeout 15min (030): the layer role is NOLOGIN, and they stay on dbt_runner.
--   * the row policy p_sub_dbt_runner_read on lab_data.substation_master (048): a policy, not a grant. It names dbt_runner and applies to its sessions
--     as before; pgdt_transform has no member that could use it otherwise.
--   * a grant whose grantor is a role the running role cannot act for: only the grantor can revoke a privilege. Such a grant is neither granted nor
--     revoked, and the closing message reports it, as in migrate_078.
--   * default privileges of another role that name dbt_runner: the closing message lists each entry with the two statements the operator runs for it.
--     The running role's own default privileges that name dbt_runner move here.
--   * CONNECT and TEMPORARY on the database and EXECUTE on functions: neither a relation nor a schema.
--
-- The proof. At the start the file takes, for dbt_runner, has_schema_privilege over every schema, has_table_privilege over every relation,
-- has_sequence_privilege over every sequence and has_column_privilege over every column with a column grant, the policies that apply to it and its
-- own attributes, into temporary tables. At the end it takes them again: any difference stops the migration, and nothing is applied. Then it asserts the
-- form of migrate_073 against dbt/grants.yml: dbt_runner can SELECT exactly the declared relations and use exactly the declared schemas, no more, and
-- holds nothing on validation or proprietary; pgdt_transform holds no more than that, writes nothing and creates nothing.
--
-- It runs on the warehouse of record and nowhere else, as pgdt_migrator (decision 0064; it holds CREATEROLE and so the ADMIN option on the role it
-- creates), takes no lock longer than 10 s (GRANT and REVOKE lock their table; apply it when no dbt run is in progress), and has no transaction
-- control: Flyway runs it in one transaction.
--
-- Reversal (as pgdt_migrator, in one transaction): grant each privilege pgdt_transform holds back to dbt_runner, then
--   REVOKE pgdt_transform FROM dbt_runner;  DROP OWNED BY pgdt_transform;  DROP ROLE pgdt_transform;
-- and Flyway's history row for 079.

-- 0. the refusal: only the warehouse of record
DO $$
DECLARE
  got text;
BEGIN
  SELECT system_identifier::text INTO got FROM pg_control_system();
  IF got IS DISTINCT FROM '7715257019992313899' THEN
    RAISE EXCEPTION 'migrate_079 refuses to run: this server''s system_identifier is % and the warehouse of record''s is 7715257019992313899.', got;
  END IF;
END $$;

SET LOCAL lock_timeout = '10s';

-- 1. the preconditions: PostgreSQL 16 (the per-grant INHERIT option), the login role, and the two schemas it owns
DO $$
BEGIN
  IF current_setting('server_version_num')::int < 160000 THEN
    RAISE EXCEPTION 'migrate_079: PostgreSQL 16 or later is needed for GRANT ... WITH INHERIT TRUE; this server is %', current_setting('server_version');
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dbt_runner') THEN
    RAISE EXCEPTION 'migrate_079: the role dbt_runner does not exist (migrate_030)';
  END IF;
  IF (SELECT count(*) FROM pg_namespace n JOIN pg_roles r ON r.oid = n.nspowner
       WHERE n.nspname IN ('dbt_dev', 'dbt_prod') AND r.rolname = 'dbt_runner') <> 2 THEN
    RAISE EXCEPTION 'migrate_079: dbt_dev and dbt_prod are not both owned by dbt_runner (migrate_030, migrate_061)';
  END IF;
END $$;

-- 2. what dbt_runner can do now, kept for the comparison at the end
CREATE TEMP VIEW m079_effective AS
WITH schemas AS (
  SELECT n.oid, n.nspname FROM pg_namespace n WHERE n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'
), rels AS (
  SELECT c.oid, c.relkind, format('%I.%I', s.nspname, c.relname) AS name
    FROM pg_class c JOIN schemas s ON s.oid = c.relnamespace WHERE c.relkind IN ('r', 'p', 'v', 'm', 'f', 'S')
)
SELECT 'schema' AS kind, quote_ident(s.nspname) AS object, p.priv, has_schema_privilege('dbt_runner', s.oid, p.priv) AS held
  FROM schemas s, unnest(ARRAY['USAGE', 'CREATE']) p(priv)
UNION ALL
SELECT 'table', r.name, p.priv, has_table_privilege('dbt_runner', r.oid, p.priv)
  FROM rels r, unnest(ARRAY['SELECT', 'INSERT', 'UPDATE', 'DELETE', 'TRUNCATE', 'REFERENCES', 'TRIGGER']) p(priv)
 WHERE r.relkind <> 'S'
UNION ALL
SELECT 'sequence', r.name, p.priv, has_sequence_privilege('dbt_runner', r.oid, p.priv)
  FROM rels r, unnest(ARRAY['USAGE', 'SELECT', 'UPDATE']) p(priv)
 WHERE r.relkind = 'S'
UNION ALL
SELECT 'column', r.name || '.' || quote_ident(a.attname), p.priv, has_column_privilege('dbt_runner', r.oid, a.attnum, p.priv)
  FROM rels r
  JOIN pg_attribute a ON a.attrelid = r.oid AND a.attnum > 0 AND NOT a.attisdropped AND a.attacl IS NOT NULL,
       unnest(ARRAY['SELECT', 'INSERT', 'UPDATE', 'REFERENCES']) p(priv)
 WHERE r.relkind <> 'S';

CREATE TEMP VIEW m079_policies AS
SELECT p.polrelid::regclass::text AS rel, p.polname, p.polcmd, p.polpermissive,
       pg_get_expr(p.polqual, p.polrelid) AS using_expr, pg_get_expr(p.polwithcheck, p.polrelid) AS check_expr
  FROM pg_policy p
 WHERE EXISTS (SELECT 1 FROM unnest(p.polroles) r WHERE CASE WHEN r = 0 THEN true ELSE pg_has_role('dbt_runner', r, 'USAGE') END);

CREATE TEMP VIEW m079_attributes AS
SELECT r.rolname, r.rolcanlogin, r.rolinherit, r.rolconnlimit, r.rolconfig, r.rolsuper, r.rolcreatedb, r.rolcreaterole, r.rolreplication, r.rolbypassrls
  FROM pg_roles r WHERE r.rolname = 'dbt_runner';

CREATE TEMP TABLE m079_before_effective AS SELECT * FROM m079_effective;
CREATE TEMP TABLE m079_before_policies AS SELECT * FROM m079_policies;
CREATE TEMP TABLE m079_before_attributes AS SELECT * FROM m079_attributes;

-- 3. the layer role and its member
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'pgdt_transform') THEN
    CREATE ROLE pgdt_transform NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
  END IF;
END $$;
COMMENT ON ROLE pgdt_transform IS
  'The transform layer''s group role (decision 0065). Holds what dbt/grants.yml declares for dbt: USAGE and SELECT on the declared sources, nothing on validation or proprietary, no write. Member: dbt_runner, which keeps the login and owns dbt_dev and dbt_prod. NOLOGIN. migrate_079.';

GRANT pgdt_transform TO dbt_runner WITH INHERIT TRUE;

-- 4. the grants dbt_runner holds directly, from the catalogue. An owner's own entries are its rights, not grants, and are not listed.
--    movable: the grant was made by the object's owner, and the running role acts for that owner, so it can grant the same and revoke this one.
CREATE TEMP VIEW m079_direct AS
SELECT 'SCHEMA' AS kind, quote_ident(n.nspname) AS object, NULL::text AS columns, x.privilege_type AS privilege,
       x.is_grantable AS grantable, x.grantor::regrole::text AS grantor,
       x.grantor = n.nspowner AND pg_has_role(current_user, n.nspowner, 'USAGE') AS movable
  FROM pg_namespace n CROSS JOIN LATERAL aclexplode(n.nspacl) x
 WHERE x.grantee = to_regrole('dbt_runner') AND x.grantee <> n.nspowner AND n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'
UNION ALL
SELECT CASE WHEN c.relkind = 'S' THEN 'SEQUENCE' ELSE 'TABLE' END, format('%I.%I', n.nspname, c.relname), NULL,
       x.privilege_type, x.is_grantable, x.grantor::regrole::text,
       x.grantor = c.relowner AND pg_has_role(current_user, c.relowner, 'USAGE')
  FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace CROSS JOIN LATERAL aclexplode(c.relacl) x
 WHERE x.grantee = to_regrole('dbt_runner') AND x.grantee <> c.relowner AND c.relkind IN ('r', 'p', 'v', 'm', 'f', 'S')
   AND n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'
UNION ALL
SELECT 'TABLE', format('%I.%I', n.nspname, c.relname), quote_ident(a.attname),
       x.privilege_type, x.is_grantable, x.grantor::regrole::text,
       x.grantor = c.relowner AND pg_has_role(current_user, c.relowner, 'USAGE')
  FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid JOIN pg_namespace n ON n.oid = c.relnamespace
  CROSS JOIN LATERAL aclexplode(a.attacl) x
 WHERE x.grantee = to_regrole('dbt_runner') AND x.grantee <> c.relowner AND a.attnum > 0 AND NOT a.attisdropped
   AND c.relkind IN ('r', 'p', 'v', 'm', 'f') AND n.nspname !~ '^pg_' AND n.nspname <> 'information_schema';

-- default privileges that name dbt_runner. movable: the running role's own (ALTER DEFAULT PRIVILEGES with no FOR ROLE), and it is not a superuser
CREATE TEMP VIEW m079_default_entries AS
SELECT d.defaclrole::regrole::text AS creator, n.nspname::text AS schema,
       CASE d.defaclobjtype WHEN 'r' THEN 'TABLES' WHEN 'S' THEN 'SEQUENCES' WHEN 'f' THEN 'FUNCTIONS' WHEN 'T' THEN 'TYPES' WHEN 'n' THEN 'SCHEMAS' END AS objects,
       x.privilege_type AS privilege, x.is_grantable AS grantable,
       d.defaclrole = to_regrole(current_user) AND NOT (SELECT r.rolsuper FROM pg_roles r WHERE r.rolname = current_user) AS movable
  FROM pg_default_acl d LEFT JOIN pg_namespace n ON n.oid = d.defaclnamespace CROSS JOIN LATERAL aclexplode(d.defaclacl) x
 WHERE x.grantee = to_regrole('dbt_runner') AND d.defaclrole <> x.grantee;

CREATE TEMP TABLE m079_grants AS SELECT * FROM m079_direct;
CREATE TEMP TABLE m079_defaults AS SELECT * FROM m079_default_entries;

-- 5. the move: every movable grant to the layer role first, then away from dbt_runner (no CASCADE: a grant dbt_runner passed on stops the file)
DO $$
DECLARE
  g record;
BEGIN
  FOR g IN SELECT * FROM m079_grants WHERE movable ORDER BY kind, object, columns, privilege LOOP
    EXECUTE format('GRANT %s%s ON %s %s TO pgdt_transform%s', g.privilege, coalesce(' (' || g.columns || ')', ''), g.kind, g.object,
                   CASE WHEN g.grantable THEN ' WITH GRANT OPTION' ELSE '' END);
  END LOOP;
  FOR g IN SELECT * FROM m079_defaults WHERE movable ORDER BY schema, objects, privilege LOOP
    EXECUTE format('ALTER DEFAULT PRIVILEGES%s GRANT %s ON %s TO pgdt_transform%s', coalesce(' IN SCHEMA ' || quote_ident(g.schema), ''), g.privilege,
                   g.objects, CASE WHEN g.grantable THEN ' WITH GRANT OPTION' ELSE '' END);
  END LOOP;
  FOR g IN SELECT * FROM m079_grants WHERE movable ORDER BY kind, object, columns, privilege LOOP
    EXECUTE format('REVOKE %s%s ON %s %s FROM dbt_runner', g.privilege, coalesce(' (' || g.columns || ')', ''), g.kind, g.object);
  END LOOP;
  FOR g IN SELECT * FROM m079_defaults WHERE movable ORDER BY schema, objects, privilege LOOP
    EXECUTE format('ALTER DEFAULT PRIVILEGES%s REVOKE %s ON %s FROM dbt_runner', coalesce(' IN SCHEMA ' || quote_ident(g.schema), ''), g.privilege,
                   g.objects);
  END LOOP;
END $$;

-- 6. what dbt/grants.yml declares: the schemas of usage and usage_by_migration, the relations of select and select_by_migration
CREATE TEMP VIEW m079_declared_usage (nsp) AS VALUES
  ('canonical'),
  ('public_data'),
  ('grid'),
  ('lab_data');

CREATE TEMP VIEW m079_declared_select (rel) AS VALUES
  ('canonical.mesh_substation_allocation'),
  ('canonical.substation_pv'),
  ('public_data.pv_mesh_1km'),
  ('public_data.pv_com_mesh_1km'),
  ('grid.cell_500m'),
  ('grid.crosswalk_substation'),
  ('grid.crosswalk_municipality'),
  ('grid.crosswalk_utility_area'),
  ('grid.pv_capacity_cell'),
  ('grid.substation_pv_area_weighted'),
  ('grid.pv_rollup_report'),
  ('grid.pv_rollup_movement'),
  ('grid.pv_cell_weight'),
  ('public_data.flow_estimation_input'),
  ('lab_data.estimated_demand_fy2024'),
  ('lab_data.estimated_demand_fy2024_v5r'),
  ('lab_data.substation_master'),
  ('canonical.station_features'),
  ('canonical.v_station_key_master'),
  ('canonical.substation_mesh'),
  ('public_data.admin_boundaries'),
  ('canonical.japan_land'),
  ('canonical.mesh_grid'),
  ('canonical.mesh_city_map'),
  ('public_data.fit_b_city'),
  ('public_data.census_mesh_1km'),
  ('public_data.census_dwelling_mesh_1km'),
  ('canonical.v_fit_city_xwalk'),
  ('public_data.input_coverage'),
  ('canonical.hosting_capacity'),
  ('canonical.v_demand_values'),
  ('canonical.v_estimation_run_published'),
  ('grid.feature_dwelling_500m'),
  ('grid.feature_landuse_500m'),
  ('grid.feature_census_500m'),
  ('grid.feature_climate_500m'),
  ('grid.feature_report'),
  ('public_data.climate_mesh_1km');

-- what a role can SELECT and USE outside what dbt_runner owns and the system schemas. A relation or schema PUBLIC holds the privilege on (the PostGIS
-- tables of public, the schema public) is every role's, not this one's, and is left out of "more" (a declared one that PUBLIC reads still counts).
CREATE TEMP VIEW m079_readable (role, rel) AS
SELECT r.role, format('%s.%s', n.nspname, c.relname)
  FROM (VALUES ('dbt_runner'), ('pgdt_transform')) r(role), pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
 WHERE c.relkind IN ('r', 'p', 'v', 'm', 'f') AND n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'
   AND c.relowner <> to_regrole('dbt_runner') AND n.nspname NOT IN ('dbt_dev', 'dbt_prod')
   AND has_table_privilege(r.role, c.oid, 'SELECT')
   AND (format('%s.%s', n.nspname, c.relname) IN (SELECT rel FROM m079_declared_select)
        OR NOT EXISTS (SELECT 1 FROM aclexplode(c.relacl) x WHERE x.grantee = 0 AND x.privilege_type = 'SELECT'));

CREATE TEMP VIEW m079_usable (role, nsp) AS
SELECT r.role, n.nspname::text
  FROM (VALUES ('dbt_runner'), ('pgdt_transform')) r(role), pg_namespace n
 WHERE n.nspname !~ '^pg_' AND n.nspname <> 'information_schema' AND n.nspowner <> to_regrole('dbt_runner')
   AND has_schema_privilege(r.role, n.oid, 'USAGE')
   AND (n.nspname IN (SELECT nsp FROM m079_declared_usage)
        OR NOT EXISTS (SELECT 1 FROM aclexplode(n.nspacl) x WHERE x.grantee = 0 AND x.privilege_type = 'USAGE'));

-- 7. the assertions
DO $$
DECLARE
  bad text;
BEGIN
  -- the layer role: NOLOGIN, no superuser, no bypass of row-level security, member of nothing; dbt_runner is an inheriting member and the only one but
  -- the role that created it; dbt_runner is a member of nothing else
  IF NOT EXISTS (SELECT 1 FROM pg_roles x WHERE x.rolname = 'pgdt_transform' AND NOT x.rolcanlogin AND NOT x.rolsuper AND NOT x.rolbypassrls
                   AND NOT x.rolcreatedb AND NOT x.rolcreaterole AND NOT x.rolreplication)
     OR EXISTS (SELECT 1 FROM pg_auth_members m WHERE m.member = to_regrole('pgdt_transform')) THEN
    RAISE EXCEPTION 'migrate_079: pgdt_transform has the wrong attributes or is a member of a role';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_auth_members m WHERE m.roleid = to_regrole('pgdt_transform') AND m.member = to_regrole('dbt_runner') AND m.inherit_option) THEN
    RAISE EXCEPTION 'migrate_079: no inheriting membership: dbt_runner in pgdt_transform';
  END IF;
  SELECT string_agg(m.member::regrole::text, ', ') INTO bad FROM pg_auth_members m
   WHERE m.roleid = to_regrole('pgdt_transform') AND m.member NOT IN (to_regrole('dbt_runner'), to_regrole(current_user));
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_079: pgdt_transform has a member other than dbt_runner: %', bad;
  END IF;
  SELECT string_agg(m.roleid::regrole::text, ', ') INTO bad FROM pg_auth_members m
   WHERE m.member = to_regrole('dbt_runner') AND m.roleid <> to_regrole('pgdt_transform');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_079: dbt_runner is a member of a role other than pgdt_transform: %', bad;
  END IF;

  -- the move changed no access: every privilege of dbt_runner, every policy that applies to it, and its own attributes are as they were
  SELECT string_agg(format('%s %s on %s %s', d.side, d.priv, d.kind, d.object), '; ') INTO bad
    FROM (SELECT 'before, not after:' AS side, * FROM (SELECT * FROM m079_before_effective EXCEPT SELECT * FROM m079_effective) b
          UNION ALL
          SELECT 'after, not before:', * FROM (SELECT * FROM m079_effective EXCEPT SELECT * FROM m079_before_effective) a
          LIMIT 20) d;
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_079: dbt_runner''s effective privileges changed: %', bad;
  END IF;
  IF EXISTS (SELECT * FROM m079_before_policies EXCEPT SELECT * FROM m079_policies)
     OR EXISTS (SELECT * FROM m079_policies EXCEPT SELECT * FROM m079_before_policies) THEN
    RAISE EXCEPTION 'migrate_079: the row-level policies that apply to dbt_runner changed';
  END IF;
  IF EXISTS (SELECT * FROM m079_before_attributes EXCEPT SELECT * FROM m079_attributes)
     OR EXISTS (SELECT * FROM m079_attributes EXCEPT SELECT * FROM m079_before_attributes) THEN
    RAISE EXCEPTION 'migrate_079: dbt_runner''s attributes changed (LOGIN, INHERIT, CONNECTION LIMIT or its settings)';
  END IF;

  -- nothing movable is left on dbt_runner: the catalogue read again holds no grant or default privilege this role could have moved
  SELECT string_agg(format('%s on %s %s%s', g.privilege, g.kind, g.object, coalesce(' (' || g.columns || ')', '')), '; ') INTO bad
    FROM m079_direct g WHERE g.movable;
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_079: dbt_runner still holds directly: %', bad;
  END IF;
  SELECT string_agg(format('%s on %s in %s', g.privilege, g.objects, coalesce(g.schema, 'every schema')), '; ') INTO bad
    FROM m079_default_entries g WHERE g.movable;
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_079: the running role''s default privileges still name dbt_runner: %', bad;
  END IF;

  -- grants.yml, in migrate_073's form: dbt_runner can SELECT exactly the declared relations and use exactly the declared schemas, no more and not one
  -- fewer; pgdt_transform no more than that
  SELECT string_agg(d.rel, ', ') INTO bad FROM m079_declared_select d
   WHERE to_regclass(d.rel) IS NULL OR NOT has_table_privilege('dbt_runner', to_regclass(d.rel), 'SELECT');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_079: dbt_runner cannot read relations grants.yml declares: %', bad;
  END IF;
  SELECT string_agg(r.role || ':' || r.rel, ', ') INTO bad FROM m079_readable r WHERE r.rel NOT IN (SELECT rel FROM m079_declared_select);
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_079: can read relations that grants.yml does not declare: %', bad;
  END IF;
  SELECT string_agg(d.nsp, ', ') INTO bad FROM m079_declared_usage d WHERE NOT has_schema_privilege('dbt_runner', d.nsp, 'USAGE');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_079: dbt_runner cannot use schemas grants.yml declares: %', bad;
  END IF;
  SELECT string_agg(u.role || ':' || u.nsp, ', ') INTO bad FROM m079_usable u WHERE u.nsp NOT IN (SELECT nsp FROM m079_declared_usage);
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_079: can use schemas that grants.yml does not declare: %', bad;
  END IF;

  -- nothing on validation or proprietary, for either role: no USAGE or CREATE on the schema, no privilege on a relation in it. A schema that does not
  -- exist (proprietary, since #728) grants nothing; the CASE asks has_schema_privilege, which raises on a missing name, only of one that exists, as the
  -- planner may evaluate the operands of an AND in any order (#552)
  SELECT string_agg(r.role || ':' || s.nsp, ', ') INTO bad
    FROM (VALUES ('dbt_runner'), ('pgdt_transform')) r(role), (VALUES ('validation'), ('proprietary')) s(nsp)
   WHERE CASE WHEN to_regnamespace(s.nsp) IS NULL THEN false
              ELSE has_schema_privilege(r.role, s.nsp, 'USAGE') OR has_schema_privilege(r.role, s.nsp, 'CREATE') END;
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_079: a privilege on a schema it must not touch: %', bad;
  END IF;
  SELECT string_agg(r.role || ':' || n.nspname || '.' || c.relname, ', ') INTO bad
    FROM (VALUES ('dbt_runner'), ('pgdt_transform')) r(role), pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname IN ('validation', 'proprietary') AND c.relkind IN ('r', 'p', 'v', 'm', 'f', 'S')
     AND has_table_privilege(r.role, c.oid, 'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_079: a privilege on relations in validation or proprietary: %', bad;
  END IF;

  -- the layer role writes nothing and creates nothing: what dbt writes it writes in its own schemas, as their owner
  SELECT string_agg(n.nspname || '.' || c.relname, ', ') INTO bad
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname !~ '^pg_' AND n.nspname <> 'information_schema' AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
     AND has_table_privilege('pgdt_transform', c.oid, 'INSERT,UPDATE,DELETE,TRUNCATE');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_079: pgdt_transform can write: %', bad;
  END IF;
  SELECT string_agg(nspname, ', ') INTO bad FROM pg_namespace
   WHERE nspname !~ '^pg_' AND nspname <> 'information_schema' AND has_schema_privilege('pgdt_transform', oid, 'CREATE');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_079: pgdt_transform can create objects in: %', bad;
  END IF;
END $$;

-- 8. the closing message, for the operator: what stays on dbt_runner and why, and the default privileges only their owner or a superuser can move
DO $$
DECLARE
  msg text;
BEGIN
  SELECT string_agg(format('%s %s on %s %s%s (granted by %s)', 'dbt_runner', privilege, kind, object, coalesce(' (' || columns || ')', ''), grantor), '; '
                    ORDER BY kind, object, columns, privilege) INTO msg
    FROM m079_grants WHERE NOT movable;
  RAISE NOTICE 'migrate_079: granted by a role % does not act for, so reported and not moved: %', current_user, coalesce(msg, 'none');
  SELECT string_agg(format('ALTER DEFAULT PRIVILEGES FOR ROLE %I%s GRANT %s ON %s TO pgdt_transform%s; ALTER DEFAULT PRIVILEGES FOR ROLE %I%s REVOKE %s ON %s FROM dbt_runner;',
                           creator, coalesce(' IN SCHEMA ' || quote_ident(schema), ''), privilege, objects,
                           CASE WHEN grantable THEN ' WITH GRANT OPTION' ELSE '' END,
                           creator, coalesce(' IN SCHEMA ' || quote_ident(schema), ''), privilege, objects), ' '
                    ORDER BY creator, schema, objects, privilege) INTO msg
    FROM m079_defaults WHERE NOT movable;
  RAISE NOTICE 'migrate_079: for the operator, as each creator or a superuser (default privileges this role cannot change): %', coalesce(msg, 'none');
END $$;

-- 9. the temporary objects, gone with the file
DROP TABLE m079_before_effective, m079_before_policies, m079_before_attributes, m079_grants, m079_defaults;
DROP VIEW m079_usable, m079_readable, m079_declared_select, m079_declared_usage, m079_default_entries, m079_direct, m079_attributes, m079_policies,
  m079_effective;
