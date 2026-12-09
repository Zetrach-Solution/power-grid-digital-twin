-- Reversal of migrate_062: public_data.input_coverage reads dbt_dev.input_coverage again, as migrate_058 left it: the same view replaced in place (its owner, its
-- readers' grants and its revoked writes are kept), migrate_058's comment and catalogue row, and the ledger row.
--
-- Order. Run this BEFORE the code of migrate_062's pull request is reverted: the reverted DAG builds dbt_dev again, and from then on nothing builds dbt_prod.
-- dbt_dev's rows are as fresh as the last dev build: when a flow load is newer, C15 is red until the reverted DAG's next run (trigger it by hand). Roll back
-- migrate_061 after this file, if at all.
--
-- A database write: the Lead runs it under its own GO, on pgdt-db only, as a superuser, in one transaction:
--   (on ESI, as pgdt-svc, with that account's DOCKER_HOST) docker exec -i pgdt-db psql -X -U postgres -d lab_database -1 -v ON_ERROR_STOP=1 < db/rollback/062_input_coverage_from_dbt_prod_before.sql

DO $$
DECLARE
  got text;
BEGIN
  SELECT system_identifier::text INTO got FROM pg_control_system();
  -- The migration ran on the Windows warehouse; its result reached the record with the dump of T0 (2026-12-04T01:24:11Z).
  IF got IS DISTINCT FROM '7715257019992313899' THEN
    RAISE EXCEPTION 'the rollback of migrate_062 refuses to run: this server''s system_identifier is % and the warehouse of record''s is 7715257019992313899.', got;
  END IF;
END $$;

SET LOCAL lock_timeout = '10s';

DO $$
DECLARE
  reads text;
  view_cols text;
  dev_cols text;
BEGIN
  IF (SELECT relkind FROM pg_class WHERE oid = 'public_data.input_coverage'::regclass) IS DISTINCT FROM 'v' THEN
    RAISE EXCEPTION 'public_data.input_coverage is not a view: nothing of migrate_062 to roll back';
  END IF;
  SELECT string_agg(DISTINCT d.refobjid::regclass::text, ', ') INTO reads
    FROM pg_rewrite w JOIN pg_depend d ON d.objid = w.oid AND d.classid = 'pg_rewrite'::regclass AND d.refclassid = 'pg_class'::regclass
   WHERE w.ev_class = 'public_data.input_coverage'::regclass AND d.refobjid <> w.ev_class;
  IF reads IS DISTINCT FROM 'dbt_prod.input_coverage' THEN
    RAISE EXCEPTION 'public_data.input_coverage reads % (expected migrate_062''s view over dbt_prod.input_coverage): nothing to roll back', coalesce(reads, 'nothing');
  END IF;
  IF to_regclass('dbt_dev.input_coverage') IS NULL OR (SELECT relkind FROM pg_class WHERE oid = 'dbt_dev.input_coverage'::regclass) <> 'm' THEN
    RAISE EXCEPTION 'dbt_dev.input_coverage is not the materialized view dbt builds: run a dev build of the model first (dbt build --select input_coverage)';
  END IF;
  SELECT string_agg(a.attname || ' ' || format_type(a.atttypid, a.atttypmod), ', ' ORDER BY a.attnum) INTO view_cols
    FROM pg_attribute a WHERE a.attrelid = 'public_data.input_coverage'::regclass AND a.attnum > 0 AND NOT a.attisdropped;
  SELECT string_agg(a.attname || ' ' || format_type(a.atttypid, a.atttypmod), ', ' ORDER BY a.attnum) INTO dev_cols
    FROM pg_attribute a WHERE a.attrelid = 'dbt_dev.input_coverage'::regclass AND a.attnum > 0 AND NOT a.attisdropped;
  IF view_cols IS DISTINCT FROM dev_cols THEN
    RAISE EXCEPTION 'the columns differ: public_data.input_coverage has (%), dbt_dev.input_coverage has (%)', view_cols, dev_cols;
  END IF;
  PERFORM 1 FROM dbt_dev.input_coverage LIMIT 1;

  CREATE OR REPLACE VIEW public_data.input_coverage AS
   SELECT utility, fiscal_year, n_rows, n_devices, min_ts, max_ts, loaded_at, refreshed_at
     FROM dbt_dev.input_coverage;

  COMMENT ON VIEW public_data.input_coverage IS
    'Per utility and fiscal year, what public_data.flow_estimation_input holds: rows, devices, first and last hour, newest load time (loaded_at), and when dbt last built these rows (refreshed_at). A view over dbt_dev.input_coverage, the dbt model input_coverage (dbt/models/input_coverage.sql), rebuilt by the Airflow DAG pgdt_dbt after a flow load; C15 fails when refreshed_at is older than the newest successful flow_measured batch in metadata.raw_ingestion. Reads that view only (no answer key, no held device). migrate_058.';

  UPDATE metadata.table_catalog
     SET description = 'What the estimation input holds per utility and fiscal year (rows, devices, first and last hour, newest load time, and when dbt built the rows): a view over the dbt model input_coverage, rebuilt by Airflow after each flow load. Freshness page and C15. No answer key',
         source = 'migrate_058'
   WHERE schema_name = 'public_data' AND table_name = 'input_coverage';
END $$;

DELETE FROM metadata.schema_migrations WHERE version = '062';
