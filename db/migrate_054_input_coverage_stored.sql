-- migrate_054: public_data.input_coverage is stored, not recomputed on every read (2026-11-23)
--
-- migrate_035 made input_coverage a view: one GROUP BY over every loaded input row (public_data.flow_estimation_input), run again on every read. Contract C15
-- (gen_key_numbers.py --check) reads it for the freshness figures, and that one read took about 110 s of a 170-220 s check on every pull request's contracts job.
-- The answer changes only when flow data is loaded, so it is stored: the same name, the same seven columns in the same order, and one more, refreshed_at, the
-- time of the refresh (now() inside the defining query, so it is stored with the rows). Nothing is renamed or removed for a reader: freshness_rows.py names its
-- seven columns, demo2_check.py reads four.
--
--   refresh:  SELECT public_data.refresh_input_coverage()                 (python dt/ingest/coverage_refresh.py; the flow loaders call it once their load succeeded)
--             On PostgreSQL 16 REFRESH MATERIALIZED VIEW needs the owner, and the loaders run as pgdt_platform, not as the owner: the function is SECURITY DEFINER,
--             owned by the view's owner, with its search_path pinned, does the REFRESH and nothing else; EXECUTE is revoked from PUBLIC and granted to pgdt_platform only.
--   freshness: refreshed_at must be at or after the newest successful public_data.flow_measured batch in metadata.raw_ingestion; C15 checks that, read-only, and
--             fails red naming the refresh command when it is stale. The check never refreshes.
--
-- The firewall is unchanged: the definition reads public_data.flow_estimation_input and nothing else (no answer key, no held device); counts and times only.
-- Idempotent (a second run finds a materialized view and stops). One transaction, like every migration: a failure leaves the view as it was.
--
-- Reversal: DROP FUNCTION public_data.refresh_input_coverage(); DROP MATERIALIZED VIEW public_data.input_coverage; then CREATE VIEW public_data.input_coverage from migrate_035 and re-grant SELECT to the roles
--           listed in its ACL; UPDATE metadata.table_catalog SET source = 'migrate_035' WHERE schema_name='public_data' AND table_name='input_coverage';
--           DELETE FROM metadata.schema_migrations WHERE version = '054'.

-- 0. This file runs on pgdt-db and nowhere else: the frozen baseline (Paper A's) must not be writable by it, as migrate_052 and migrate_053.
DO $$
DECLARE
  got text;
BEGIN
  SELECT system_identifier::text INTO got FROM pg_control_system();
  IF got IS DISTINCT FROM '7652183840304943142' THEN
    RAISE EXCEPTION 'migrate_054 refuses to run: this server''s system_identifier is % and pgdt-db''s is 7652183840304943142.', got;
  END IF;
END $$;

-- LOCK: the swap and the first aggregate are one transaction, so the name is locked ACCESS EXCLUSIVE for about 110 s: apply it when no contracts job is running and
-- no flow load is in progress.

DO $$
DECLARE
  kind "char";
  readers text[];
  r text;
BEGIN
  SELECT c.relkind INTO kind FROM pg_class c WHERE c.oid = 'public_data.input_coverage'::regclass;
  IF kind = 'm' THEN
    RAISE NOTICE 'migrate_054: public_data.input_coverage is already a materialized view';
    RETURN;
  END IF;
  IF kind <> 'v' THEN
    RAISE EXCEPTION 'migrate_054: public_data.input_coverage is neither the view of migrate_035 nor the materialized view (relkind %)', kind;
  END IF;

  -- who may read it today: kept as it is, by role, after the swap
  SELECT coalesce(array_agg(DISTINCT a.grantee::regrole::text), ARRAY[]::text[]) INTO readers
    FROM pg_class c, aclexplode(c.relacl) a
   WHERE c.oid = 'public_data.input_coverage'::regclass AND a.grantee <> c.relowner AND a.privilege_type = 'SELECT' AND a.grantee <> 0;

  DROP VIEW public_data.input_coverage;
  CREATE MATERIALIZED VIEW public_data.input_coverage AS
   SELECT utility,
          fiscal_year,
          count(*)                       AS n_rows,
          count(DISTINCT equipment_id)   AS n_devices,
          min(ts)                        AS min_ts,
          max(ts)                        AS max_ts,
          max(ingested_at)               AS loaded_at,
          now()                          AS refreshed_at
     FROM public_data.flow_estimation_input
    GROUP BY utility, fiscal_year
     WITH DATA;

  COMMENT ON MATERIALIZED VIEW public_data.input_coverage IS
    'Per utility and fiscal year, what public_data.flow_estimation_input holds: rows, devices, first and last hour, newest load time (loaded_at), and when this was last computed (refreshed_at). STORED: refreshed by dt/ingest/coverage_refresh.py after each successful flow load; C15 fails when refreshed_at is older than the newest successful public_data.flow_measured batch in metadata.raw_ingestion. Reads that view only (no answer key, no held device).';
  REVOKE ALL ON public_data.input_coverage FROM PUBLIC;

  -- as migrate_035: public_data's default privileges give researcher_rw and pi_admin writes on every new relation; take them back
  FOREACH r IN ARRAY ARRAY['researcher_rw', 'pi_admin'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
      EXECUTE format('REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON public_data.input_coverage FROM %I', r);
    END IF;
  END LOOP;
  FOREACH r IN ARRAY readers LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
      EXECUTE format('GRANT SELECT ON public_data.input_coverage TO %I', r);
    END IF;
  END LOOP;

  UPDATE metadata.table_catalog
     SET description = 'What the estimation input holds per utility and fiscal year (rows, devices, first and last hour, newest load time), STORED and refreshed after each flow load, with its own refreshed_at. Freshness page and C15. No answer key',
         source = 'migrate_054'
   WHERE schema_name = 'public_data' AND table_name = 'input_coverage';
END $$;

-- the one thing a loader may do to the stored view: refresh it. Always (re)created, so a database that already has the materialized view gets it too.
DO $$
DECLARE owner_ name;
BEGIN
  SELECT c.relowner::regrole::name INTO owner_ FROM pg_class c WHERE c.oid = 'public_data.input_coverage'::regclass;
  EXECUTE $f$
    CREATE OR REPLACE FUNCTION public_data.refresh_input_coverage() RETURNS void
    LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public_data
    AS $body$ BEGIN REFRESH MATERIALIZED VIEW public_data.input_coverage; END $body$ $f$;
  EXECUTE format('ALTER FUNCTION public_data.refresh_input_coverage() OWNER TO %I', owner_);
  REVOKE ALL ON FUNCTION public_data.refresh_input_coverage() FROM PUBLIC;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'pgdt_platform') THEN
    GRANT EXECUTE ON FUNCTION public_data.refresh_input_coverage() TO pgdt_platform;
  END IF;
END $$;

DO $$
DECLARE writers text; cols text; f record;
BEGIN
  SELECT string_agg(DISTINCT a.grantee::regrole::text || ':' || a.privilege_type, ' ') INTO writers
    FROM pg_class c, aclexplode(c.relacl) a
   WHERE c.oid = 'public_data.input_coverage'::regclass AND a.grantee <> c.relowner
     AND a.privilege_type IN ('INSERT', 'UPDATE', 'DELETE', 'TRUNCATE');
  IF writers IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_054: public_data.input_coverage grants a write to someone other than its owner: %', writers;
  END IF;
  SELECT string_agg(a.attname, ',' ORDER BY a.attnum) INTO cols
    FROM pg_attribute a WHERE a.attrelid = 'public_data.input_coverage'::regclass AND a.attnum > 0 AND NOT a.attisdropped;
  IF cols <> 'utility,fiscal_year,n_rows,n_devices,min_ts,max_ts,loaded_at,refreshed_at' THEN
    RAISE EXCEPTION 'migrate_054: public_data.input_coverage has the columns % (expected utility,fiscal_year,n_rows,n_devices,min_ts,max_ts,loaded_at,refreshed_at)', cols;
  END IF;
  -- the refresh function: exists, SECURITY DEFINER, owned by the view's owner, search_path pinned, and executable by no one but its owner and pgdt_platform
  SELECT p.prosecdef, p.proconfig, p.proowner = c.relowner AS same_owner, p.proacl INTO f
    FROM pg_proc p, pg_class c WHERE p.oid = 'public_data.refresh_input_coverage()'::regprocedure AND c.oid = 'public_data.input_coverage'::regclass;
  IF NOT FOUND OR NOT f.prosecdef THEN
    RAISE EXCEPTION 'migrate_054: public_data.refresh_input_coverage() is missing or is not SECURITY DEFINER';
  END IF;
  IF NOT f.same_owner THEN
    RAISE EXCEPTION 'migrate_054: public_data.refresh_input_coverage() is not owned by the owner of public_data.input_coverage';
  END IF;
  IF f.proconfig IS NULL OR NOT EXISTS (SELECT 1 FROM unnest(f.proconfig) x WHERE x LIKE 'search_path=%') THEN
    RAISE EXCEPTION 'migrate_054: public_data.refresh_input_coverage() has no pinned search_path';
  END IF;
  IF EXISTS (SELECT 1 FROM aclexplode(f.proacl) a WHERE a.grantee = 0) THEN
    RAISE EXCEPTION 'migrate_054: public_data.refresh_input_coverage() is executable by PUBLIC';
  END IF;
END $$;
