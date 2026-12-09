-- Reversal of migrate_061: the schema dbt_prod goes, with what the prod target built in it, and the ledger row.
--
-- Order. Roll back migrate_062 first (db/rollback/062_input_coverage_from_dbt_prod_before.sql): while public_data.input_coverage reads dbt_prod this file
-- stops, since nothing outside dbt_prod may depend on it. Then revert the code of migrate_061's pull request, so the DAG pgdt_dbt builds dbt_dev again and no
-- prod run follows; then run this file.
--
-- It deletes data: every relation in dbt_prod (DROP SCHEMA ... CASCADE). They are dbt's builds, made again by the DAG's next prod run, and nothing outside the
-- schema reads them once migrate_062 is rolled back; the precondition below proves the second. A database write: the Lead runs it under its own GO, on
-- pgdt-db only, as a superuser, in one transaction:
--   (on ESI, as pgdt-svc, with that account's DOCKER_HOST) docker exec -i pgdt-db psql -X -U postgres -d lab_database -1 -v ON_ERROR_STOP=1 < db/rollback/061_dbt_prod_schema_before.sql

DO $$
DECLARE
  got text;
BEGIN
  SELECT system_identifier::text INTO got FROM pg_control_system();
  -- The migration ran on the Windows warehouse; its result reached the record with the dump of T0 (2026-12-04T01:24:11Z).
  IF got IS DISTINCT FROM '7715257019992313899' THEN
    RAISE EXCEPTION 'the rollback of migrate_061 refuses to run: this server''s system_identifier is % and the warehouse of record''s is 7715257019992313899.', got;
  END IF;
END $$;

SET LOCAL lock_timeout = '10s';

DO $$
DECLARE
  bad text;
BEGIN
  IF to_regnamespace('dbt_prod') IS NULL THEN
    RAISE NOTICE 'dbt_prod does not exist: nothing to drop';
    RETURN;
  END IF;
  -- nothing outside dbt_prod depends on a relation in it (public_data.input_coverage after migrate_062 would). The dependent is resolved to its relation (a
  -- view's rule, a column default, a constraint, a trigger); a dependent that cannot be resolved is reported, not let through.
  SELECT string_agg(DISTINCT coalesce(dep_c.oid::regclass::text, d.classid::regclass::text || ' ' || d.objid), ', ') INTO bad
    FROM pg_depend d
    JOIN pg_class ref_c ON d.refclassid = 'pg_class'::regclass AND ref_c.oid = d.refobjid
    LEFT JOIN pg_rewrite w ON d.classid = 'pg_rewrite'::regclass AND w.oid = d.objid
    LEFT JOIN pg_attrdef ad ON d.classid = 'pg_attrdef'::regclass AND ad.oid = d.objid
    LEFT JOIN pg_constraint co ON d.classid = 'pg_constraint'::regclass AND co.oid = d.objid
    LEFT JOIN pg_trigger tg ON d.classid = 'pg_trigger'::regclass AND tg.oid = d.objid
    LEFT JOIN pg_class dep_c ON dep_c.oid = coalesce(w.ev_class, ad.adrelid, nullif(co.conrelid, 0), tg.tgrelid,
                                                     CASE WHEN d.classid = 'pg_class'::regclass THEN d.objid END)
   WHERE ref_c.relnamespace = 'dbt_prod'::regnamespace
     AND (dep_c.oid IS NULL OR dep_c.relnamespace <> 'dbt_prod'::regnamespace)
     AND d.deptype = 'n';
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'the rollback of migrate_061 stops: objects outside dbt_prod depend on it (%); roll back migrate_062 first', bad;
  END IF;
  DROP SCHEMA dbt_prod CASCADE;
END $$;

DELETE FROM metadata.schema_migrations WHERE version = '061';
