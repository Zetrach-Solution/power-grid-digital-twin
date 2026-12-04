-- migrate_055: public_data.refresh_input_coverage() gets the PostgreSQL-documented safe search_path (2026-11-23)
--
-- migrate_054 created the function SECURITY DEFINER with `SET search_path = pg_catalog, public_data`. pg_temp is then searched FIRST for relations (it is implicit
-- and, unless listed, ahead of the rest), and pgdt_platform may create objects in public_data and temporary tables: a definer function must not leave that
-- door open. The form PostgreSQL's documentation gives for a SECURITY DEFINER function is `SET search_path = pg_catalog, pg_temp`, pg_temp listed LAST; the body
-- qualifies its one relation (public_data.input_coverage), so it needs nothing else on the path.
--
-- CREATE OR REPLACE keeps the owner and the privileges. The closing block asserts, on the live function: SECURITY DEFINER, the owner is the owner of
-- public_data.input_coverage and a superuser, search_path is exactly pg_catalog then pg_temp, and EXECUTE is held by no one but the owner and pgdt_platform
-- (the ACL is read, not only the absence of PUBLIC). Idempotent. Applied to pgdt-db only (system_identifier pin, as migrate_052 to 054).
--
-- Reversal: CREATE OR REPLACE FUNCTION public_data.refresh_input_coverage() ... SET search_path = pg_catalog, public_data (migrate_054's text);
--           DELETE FROM metadata.schema_migrations WHERE version = '055'.

DO $$
DECLARE
  got text;
BEGIN
  SELECT system_identifier::text INTO got FROM pg_control_system();
  IF got IS DISTINCT FROM '7652183840304943142' THEN
    RAISE EXCEPTION 'migrate_055 refuses to run: this server''s system_identifier is % and pgdt-db''s is 7652183840304943142.', got;
  END IF;
  IF to_regprocedure('public_data.refresh_input_coverage()') IS NULL THEN
    RAISE EXCEPTION 'migrate_055: public_data.refresh_input_coverage() does not exist; migrate_054 first';
  END IF;
END $$;

CREATE OR REPLACE FUNCTION public_data.refresh_input_coverage() RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp
AS $body$ BEGIN REFRESH MATERIALIZED VIEW public_data.input_coverage; END $body$;

DO $$
DECLARE
  f record;
  bad text;
BEGIN
  SELECT p.prosecdef, p.proconfig, p.proowner, p.proacl, c.relowner AS view_owner, r.rolsuper AS owner_super, p.proowner::regrole::text AS owner_name INTO f
    FROM pg_proc p JOIN pg_class c ON c.oid = 'public_data.input_coverage'::regclass JOIN pg_roles r ON r.oid = p.proowner
   WHERE p.oid = 'public_data.refresh_input_coverage()'::regprocedure;
  IF NOT f.prosecdef THEN
    RAISE EXCEPTION 'migrate_055: public_data.refresh_input_coverage() is not SECURITY DEFINER';
  END IF;
  IF f.proowner <> f.view_owner OR NOT f.owner_super THEN
    RAISE EXCEPTION 'migrate_055: public_data.refresh_input_coverage() must be owned by the superuser that owns public_data.input_coverage (owner %)', f.owner_name;
  END IF;
  IF f.proconfig IS NULL OR f.proconfig <> ARRAY['search_path=pg_catalog, pg_temp'] THEN
    RAISE EXCEPTION 'migrate_055: search_path must be exactly "pg_catalog, pg_temp" (pg_temp last); it is %', f.proconfig;
  END IF;
  -- who may execute: the ACL, grantee by grantee. NULL proacl would mean the default (PUBLIC executes): refused too.
  IF f.proacl IS NULL THEN
    RAISE EXCEPTION 'migrate_055: public_data.refresh_input_coverage() has the default ACL (PUBLIC may execute)';
  END IF;
  SELECT string_agg(CASE WHEN a.grantee = 0 THEN 'PUBLIC' ELSE a.grantee::regrole::text END || ':' || a.privilege_type, ' ') INTO bad
    FROM aclexplode(f.proacl) a
   WHERE a.grantee <> f.proowner AND (a.grantee = 0 OR a.grantee::regrole::text <> 'pgdt_platform' OR a.privilege_type <> 'EXECUTE');
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_055: EXECUTE on public_data.refresh_input_coverage() is held by someone other than its owner and pgdt_platform: %', bad;
  END IF;
END $$;
