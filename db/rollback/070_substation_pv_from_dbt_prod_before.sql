-- Reversal of migrate_070: canonical.substation_pv stored again as the table dt/foundation/build_substation_pv.py created (CREATE TABLE AS of its six
-- columns, then its primary key on utility and station_id, as the builder wrote it), filled from dbt_prod.substation_pv, with the readers' grants by role,
-- a canonical.correction_log line, the catalogue row and the ledger row.
--
-- The rows are the model's, which migrate_070 found equal to the hand-built table's, row for row and as text, before the swap. The table comment is
-- written in English here; the builder's own comment comes back when it rebuilds the table.
--
-- Order. Run this BEFORE the code of migrate_070's pull request is reverted. The reverted code builds dbt_prod.substation_pv as a table, and dbt replaces a
-- materialized view by a table with DROP ... CASCADE, which would drop the view this file removes; once this file has run nothing depends on
-- dbt_prod.substation_pv any more. After it, revert the pull request, so the hand-run builder, the strangler proof and the DAG's proof task come back.
--
-- A database write to an input the engine reads: the Lead runs it under its own GO, on pgdt-db only, as a superuser, in one transaction, when no
-- estimate and no dbt run is in progress:
--   (on ESI, as pgdt-svc, with that account's DOCKER_HOST) docker exec -i pgdt-db psql -X -U postgres -d lab_database -1 -v ON_ERROR_STOP=1 < db/rollback/070_substation_pv_from_dbt_prod_before.sql
-- The table is created and filled from the materialized view (one read of it).

DO $$
DECLARE
  got text;
BEGIN
  SELECT system_identifier::text INTO got FROM pg_control_system();
  -- The migration ran on the Windows warehouse; its result reached the record with the dump of T0 (2026-12-04T01:24:11Z).
  IF got IS DISTINCT FROM '7715257019992313899' THEN
    RAISE EXCEPTION 'the rollback of migrate_070 refuses to run: this server''s system_identifier is % and the warehouse of record''s is 7715257019992313899.', got;
  END IF;
END $$;

SET LOCAL lock_timeout = '10s';

DO $$
DECLARE
  kind "char";
  owner_ name;
  reads text;
  readers text[];
  r text;
  n bigint;
BEGIN
  SELECT c.relkind, c.relowner::regrole::name INTO kind, owner_ FROM pg_class c WHERE c.oid = 'canonical.substation_pv'::regclass;
  IF kind IS DISTINCT FROM 'v' THEN
    RAISE EXCEPTION 'canonical.substation_pv is not a view (relkind %): nothing of migrate_070 to roll back', kind;
  END IF;
  SELECT string_agg(DISTINCT d.refobjid::regclass::text, ', ') INTO reads
    FROM pg_rewrite w JOIN pg_depend d ON d.objid = w.oid AND d.classid = 'pg_rewrite'::regclass AND d.refclassid = 'pg_class'::regclass
   WHERE w.ev_class = 'canonical.substation_pv'::regclass AND d.refobjid <> w.ev_class;
  IF reads IS DISTINCT FROM 'dbt_prod.substation_pv' THEN
    RAISE EXCEPTION 'canonical.substation_pv reads % (expected migrate_070''s view over dbt_prod.substation_pv): nothing to roll back', coalesce(reads, 'nothing');
  END IF;
  IF NOT (SELECT relispopulated FROM pg_class WHERE oid = 'dbt_prod.substation_pv'::regclass) THEN
    RAISE EXCEPTION 'dbt_prod.substation_pv is not populated: trigger the DAG pgdt_dbt by hand, then roll back';
  END IF;
  PERFORM 1 FROM dbt_prod.substation_pv LIMIT 1;                -- holds ACCESS SHARE to the end: no dbt refresh can start before the copy is done

  SELECT coalesce(array_agg(DISTINCT a.grantee::regrole::text), ARRAY[]::text[]) INTO readers
    FROM pg_class c, aclexplode(c.relacl) a
   WHERE c.oid = 'canonical.substation_pv'::regclass AND a.grantee <> c.relowner AND a.privilege_type = 'SELECT' AND a.grantee <> 0;

  DROP VIEW canonical.substation_pv;
  CREATE TABLE canonical.substation_pv AS
  SELECT utility, station_id, pv_res_kw, pv_com_kw, pv_total_kw, n_com_mesh
    FROM dbt_prod.substation_pv;
  GET DIAGNOSTICS n = ROW_COUNT;
  IF n <> (SELECT count(*) FROM dbt_prod.substation_pv) THEN
    RAISE EXCEPTION 'copied % rows (expected every row of dbt_prod.substation_pv)', n;
  END IF;
  ALTER TABLE canonical.substation_pv ADD PRIMARY KEY (utility, station_id);
  EXECUTE format('ALTER TABLE canonical.substation_pv OWNER TO %I', owner_);
  COMMENT ON TABLE canonical.substation_pv IS
    'Certified PV capacity (kW) behind each distribution substation: the 1 km mesh PV (residential dasymetric and commercial geocoded) rolled up through the register allocation; the engine''s PV input. STORED: restored by the rollback of migrate_070 from dbt_prod.substation_pv, and rebuilt by dt/foundation/build_substation_pv.py once the pull request of migrate_070 is reverted.';
  REVOKE ALL ON canonical.substation_pv FROM PUBLIC;
  FOREACH r IN ARRAY readers LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
      EXECUTE format('GRANT SELECT ON canonical.substation_pv TO %I', r);
    END IF;
  END LOOP;

  INSERT INTO canonical.correction_log (actor, target, action, reason) VALUES
    ('rollback of migrate_070', 'canonical.substation_pv', 'stored again as the builder''s table, filled from dbt_prod.substation_pv',
     'the reversal of migrate_070; the rows are the model''s, which equalled the hand-built table''s before the swap');

  UPDATE metadata.table_catalog
     SET description = 'Certified PV capacity behind each distribution substation, in kW, the engine''s PV input, STORED: restored from the dbt model by the rollback of migrate_070. Public data only',
         source = 'rollback of migrate_070'
   WHERE schema_name = 'canonical' AND table_name = 'substation_pv';
END $$;

DELETE FROM metadata.schema_migrations WHERE version = '070';
