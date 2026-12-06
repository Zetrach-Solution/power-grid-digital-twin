-- Reversal of migrate_067: grid.pv_capacity_cell, grid.substation_pv_area_weighted, grid.pv_rollup_report and grid.pv_rollup_movement stored again as the
-- tables migrate_031 created (their columns and types, their keys, and the cells' reference to grid.cell_500m), filled from the dbt models in dbt_prod, with
-- the readers' grants by role; a canonical.correction_log line per relation, the catalogue rows where they exist, and the ledger row.
--
-- The rows are the models', which migrate_067 found equal to the stored tables' before the swap (the sums to a relative 1e-12, every other column exactly).
-- The keys and the cells' reference to the grid registry are recreated; migrate_031's NOT NULL and CHECK constraints are not (the models' dbt tests hold
-- not_null on every column but station_key). The table comments are short English ones.
--
-- Order. Run this BEFORE the code of migrate_067's pull request is reverted. The reverted code builds the four models as tables, and dbt replaces a
-- materialized view by a table with DROP ... CASCADE, which would drop the views this file removes; once this file has run nothing outside dbt_prod depends on
-- the four models any more. After it, revert the pull request, so the strangler proofs come back.
--
-- A database write: the Lead runs it under its own GO, on pgdt-db only, as a superuser, in one transaction:
--   (on ESI, as pgdt-svc, with that account's DOCKER_HOST) docker exec -i pgdt-db psql -X -U postgres -d lab_database -1 -v ON_ERROR_STOP=1 < db/rollback/067_pv_grid_from_dbt_prod_before.sql
-- Each table is created and filled from its materialized view (one read of it). No dbt run meanwhile.

DO $$
DECLARE
  got text;
BEGIN
  SELECT system_identifier::text INTO got FROM pg_control_system();
  -- The migration ran on the Windows warehouse; its result reached the record with the dump of T0 (2026-12-04T01:24:11Z).
  IF got IS DISTINCT FROM '7715257019992313899' THEN
    RAISE EXCEPTION 'the rollback of migrate_067 refuses to run: this server''s system_identifier is % and the warehouse of record''s is 7715257019992313899.', got;
  END IF;
END $$;

SET LOCAL lock_timeout = '10s';

DO $$
DECLARE
  stored constant text[] := ARRAY['grid.pv_capacity_cell', 'grid.substation_pv_area_weighted', 'grid.pv_rollup_report', 'grid.pv_rollup_movement'];
  model constant text[] := ARRAY['dbt_prod.pv_capacity_cell', 'dbt_prod.substation_pv_area_weighted', 'dbt_prod.pv_rollup_report', 'dbt_prod.pv_rollup_movement'];
  i int;
  kind "char";
  owners text[] := ARRAY[]::text[];
  reads oid[];
  readers jsonb := '{}'::jsonb;
  r text;
  n bigint;
  n_model bigint;
BEGIN
  FOR i IN 1 .. 4 LOOP
    SELECT c.relkind INTO kind FROM pg_class c WHERE c.oid = to_regclass(stored[i]);
    IF kind IS DISTINCT FROM 'v' THEN
      RAISE EXCEPTION '% is not a view (relkind %): nothing of migrate_067 to roll back', stored[i], kind;
    END IF;
    SELECT array_agg(DISTINCT d.refobjid) INTO reads
      FROM pg_rewrite w JOIN pg_depend d ON d.objid = w.oid AND d.classid = 'pg_rewrite'::regclass AND d.refclassid = 'pg_class'::regclass
     WHERE w.ev_class = to_regclass(stored[i]) AND d.refobjid <> w.ev_class;
    IF to_regclass(model[i]) IS NULL OR reads IS DISTINCT FROM ARRAY[to_regclass(model[i])::oid] THEN
      RAISE EXCEPTION '% does not read % alone (expected migrate_067''s view): nothing to roll back', stored[i], model[i];
    END IF;
    IF NOT (SELECT relispopulated FROM pg_class WHERE oid = to_regclass(model[i])) THEN
      RAISE EXCEPTION '% is not populated: trigger the DAG pgdt_dbt by hand, then roll back', model[i];
    END IF;
    EXECUTE format('SELECT 1 FROM %s LIMIT 1', model[i]);        -- holds ACCESS SHARE to the end: no dbt refresh can start before the copy is done
    owners := owners || (SELECT relowner::regrole::text FROM pg_class WHERE oid = to_regclass(stored[i]));
    readers := readers || jsonb_build_object(stored[i], (
      SELECT coalesce(jsonb_agg(DISTINCT a.grantee::regrole::text), '[]'::jsonb)
        FROM pg_class c, aclexplode(c.relacl) a
       WHERE c.oid = to_regclass(stored[i]) AND a.grantee <> c.relowner AND a.privilege_type = 'SELECT' AND a.grantee <> 0));
  END LOOP;

  -- in reverse dependency order, the movement first; each table is the model's rows, columns and types, as migrate_067 found them equal
  DROP VIEW grid.pv_rollup_movement;
  CREATE TABLE grid.pv_rollup_movement AS
  SELECT class, meshes, pv_res_kw, pv_res_moved, pv_com_kw, pv_com_moved
    FROM dbt_prod.pv_rollup_movement;
  ALTER TABLE grid.pv_rollup_movement ADD PRIMARY KEY (class);
  COMMENT ON TABLE grid.pv_rollup_movement IS
    'How much certified PV capacity the area-weighted roll-up put on a different substation than canonical.mesh_substation_allocation did, by class of 1 km mesh. STORED: restored by the rollback of migrate_067 from dbt_prod.pv_rollup_movement.';

  DROP VIEW grid.pv_rollup_report;
  CREATE TABLE grid.pv_rollup_report AS
  SELECT item, pv_res_kw, pv_com_kw, note
    FROM dbt_prod.pv_rollup_report;
  ALTER TABLE grid.pv_rollup_report ADD PRIMARY KEY (item);
  COMMENT ON TABLE grid.pv_rollup_report IS
    'The totals behind grid.substation_pv_area_weighted, one row per named total. STORED: restored by the rollback of migrate_067 from dbt_prod.pv_rollup_report.';

  DROP VIEW grid.substation_pv_area_weighted;
  CREATE TABLE grid.substation_pv_area_weighted AS
  SELECT utility, station_id, station_key, pv_res_kw, pv_com_kw, pv_total_kw
    FROM dbt_prod.substation_pv_area_weighted;
  ALTER TABLE grid.substation_pv_area_weighted ADD PRIMARY KEY (utility, station_id);
  COMMENT ON TABLE grid.substation_pv_area_weighted IS
    'Certified PV capacity (kW) rolled up from grid.pv_capacity_cell to each substation''s service area by overlap area. STORED: restored by the rollback of migrate_067 from dbt_prod.substation_pv_area_weighted.';

  DROP VIEW grid.pv_capacity_cell;
  CREATE TABLE grid.pv_capacity_cell AS
  SELECT mesh_code, pv_res_kw, pv_com_kw
    FROM dbt_prod.pv_capacity_cell;
  ALTER TABLE grid.pv_capacity_cell ADD PRIMARY KEY (mesh_code);
  ALTER TABLE grid.pv_capacity_cell ADD FOREIGN KEY (mesh_code) REFERENCES grid.cell_500m (mesh_code);
  COMMENT ON TABLE grid.pv_capacity_cell IS
    'Certified PV capacity (kW) on the 500 m grid: each 1 km mesh''s capacity divided equally among its 500 m children in grid.cell_500m. STORED: restored by the rollback of migrate_067 from dbt_prod.pv_capacity_cell.';

  FOR i IN 1 .. 4 LOOP
    EXECUTE format('SELECT count(*) FROM %s', stored[i]) INTO n;
    EXECUTE format('SELECT count(*) FROM %s', model[i]) INTO n_model;
    IF n <> n_model THEN
      RAISE EXCEPTION '% holds % rows (expected every row of %, %)', stored[i], n, model[i], n_model;
    END IF;
    EXECUTE format('ALTER TABLE %s OWNER TO %I', stored[i], owners[i]);
    EXECUTE format('REVOKE ALL ON %s FROM PUBLIC', stored[i]);
    FOR r IN SELECT jsonb_array_elements_text(readers -> stored[i]) LOOP
      IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
        EXECUTE format('GRANT SELECT ON %s TO %I', stored[i], r);
      END IF;
    END LOOP;
    INSERT INTO canonical.correction_log (actor, target, action, reason) VALUES
      ('rollback of migrate_067', stored[i], format('stored again as migrate_031''s table, filled from %s', model[i]),
       'the reversal of migrate_067; the rows are the model''s, which equalled the stored table''s before the swap');
  END LOOP;

  UPDATE metadata.table_catalog
     SET description = 'Certified PV capacity on the 500 m grid, STORED: restored from the dbt model by the rollback of migrate_067',
         source = 'rollback of migrate_067'
   WHERE schema_name = 'grid' AND table_name = 'pv_capacity_cell';
  UPDATE metadata.table_catalog
     SET description = 'Certified PV capacity per substation, rolled up from the 500 m cells by overlap area, STORED: restored from the dbt model by the rollback of migrate_067',
         source = 'rollback of migrate_067'
   WHERE schema_name = 'grid' AND table_name = 'substation_pv_area_weighted';
  UPDATE metadata.table_catalog
     SET description = 'The totals behind the area-weighted PV roll-up, STORED: restored from the dbt model by the rollback of migrate_067',
         source = 'rollback of migrate_067'
   WHERE schema_name = 'grid' AND table_name = 'pv_rollup_report';
  UPDATE metadata.table_catalog
     SET description = 'How the area-weighted PV roll-up moves against the register allocation, STORED: restored from the dbt model by the rollback of migrate_067',
         source = 'rollback of migrate_067'
   WHERE schema_name = 'grid' AND table_name = 'pv_rollup_movement';
END $$;

DELETE FROM metadata.schema_migrations WHERE version = '067';
