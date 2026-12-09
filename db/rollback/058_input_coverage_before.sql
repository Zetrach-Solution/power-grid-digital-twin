-- Reversal of migrate_058: public_data.input_coverage stored again as migrate_054's materialized view, with its rows, its refresh function as migrate_055 left it
-- (SECURITY DEFINER, search_path pg_catalog then pg_temp, EXECUTE for pgdt_platform alone), the readers' grants by role, the catalogue row and the ledger row.
--
-- Order. Run this BEFORE the code of migrate_058's pull request is reverted. The reverted code builds dbt_dev.input_coverage as a table, and dbt replaces a
-- materialized view by a table with DROP ... CASCADE, which would drop the view this file removes; once this file has run nothing depends on dbt_dev any more.
-- After it, revert the pull request, so the flow loaders call public_data.refresh_input_coverage() again (dt/ingest/coverage_refresh.py).
--
-- A database write: the Lead runs it under its own GO, on pgdt-db only, as a superuser, in one transaction:
--   (on ESI, as pgdt-svc, with that account's DOCKER_HOST) docker exec -i pgdt-db psql -X -U postgres -d lab_database -1 -v ON_ERROR_STOP=1 < db/rollback/058_input_coverage_before.sql
-- The materialized view is created WITH DATA: one scan of the input, about 110 s, under ACCESS EXCLUSIVE on the new relation. No flow load and no dbt run meanwhile.

DO $$
DECLARE
  got text;
BEGIN
  SELECT system_identifier::text INTO got FROM pg_control_system();
  -- The migration ran on the Windows warehouse; its result reached the record with the dump of T0 (2026-12-04T01:24:11Z).
  IF got IS DISTINCT FROM '7715257019992313899' THEN
    RAISE EXCEPTION 'the rollback of migrate_058 refuses to run: this server''s system_identifier is % and the warehouse of record''s is 7715257019992313899.', got;
  END IF;
END $$;

SET LOCAL lock_timeout = '10s';

DO $$
DECLARE
  kind "char";
  owner_ name;
  readers text[];
  r text;
BEGIN
  SELECT c.relkind, c.relowner::regrole::name INTO kind, owner_ FROM pg_class c WHERE c.oid = 'public_data.input_coverage'::regclass;
  IF kind <> 'v' THEN
    RAISE EXCEPTION 'public_data.input_coverage is not the view of migrate_058 (relkind %): nothing to roll back', kind;
  END IF;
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
  EXECUTE format('ALTER MATERIALIZED VIEW public_data.input_coverage OWNER TO %I', owner_);
  COMMENT ON MATERIALIZED VIEW public_data.input_coverage IS
    'Per utility and fiscal year, what public_data.flow_estimation_input holds: rows, devices, first and last hour, newest load time (loaded_at), and when this was last computed (refreshed_at). STORED: refreshed by dt/ingest/coverage_refresh.py after each successful flow load; C15 fails when refreshed_at is older than the newest successful public_data.flow_measured batch in metadata.raw_ingestion. Reads that view only (no answer key, no held device).';
  REVOKE ALL ON public_data.input_coverage FROM PUBLIC;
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

  EXECUTE $f$
    CREATE FUNCTION public_data.refresh_input_coverage() RETURNS void
    LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp
    AS $body$ BEGIN REFRESH MATERIALIZED VIEW public_data.input_coverage; END $body$ $f$;
  EXECUTE format('ALTER FUNCTION public_data.refresh_input_coverage() OWNER TO %I', owner_);
  REVOKE ALL ON FUNCTION public_data.refresh_input_coverage() FROM PUBLIC;
  GRANT EXECUTE ON FUNCTION public_data.refresh_input_coverage() TO pgdt_platform;

  UPDATE metadata.table_catalog
     SET description = 'What the estimation input holds per utility and fiscal year (rows, devices, first and last hour, newest load time), STORED and refreshed after each flow load, with its own refreshed_at. Freshness page and C15. No answer key',
         source = 'migrate_054'
   WHERE schema_name = 'public_data' AND table_name = 'input_coverage';
  DELETE FROM metadata.schema_migrations WHERE version = '058';
END $$;
