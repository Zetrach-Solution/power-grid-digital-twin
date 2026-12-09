-- Reversal of migrate_069: grid.crosswalk_utility_area and grid.pv_cell_weight stored again as the tables migrate_027 and migrate_033 created (their
-- columns and types, their NOT NULL and CHECK constraints, their keys, their references to grid.cell_500m, and the utility areas' index, in those files'
-- own words), filled from the dbt models in dbt_prod, with the readers' grants by role; a canonical.correction_log line per relation, the catalogue rows
-- where they exist, and the ledger row.
--
-- The rows are the models', which migrate_069 found equal to the stored tables' before the swap (the cell weights' two floating-point values to a relative
-- 1e-12, every other column exactly). The table comments are the migrations' own, with a sentence saying where the rows came from.
--
-- Order. Run this BEFORE the code of migrate_069's pull request is reverted. The reverted code builds the two models as tables, and dbt replaces a
-- materialized view by a table with DROP ... CASCADE, which would drop the views this file removes; once this file has run nothing outside dbt_prod depends on
-- the two models any more. After it, revert the pull request, so the two strangler proofs come back.
--
-- A database write: the Lead runs it under its own GO, on pgdt-db only, as a superuser, in one transaction:
--   (on ESI, as pgdt-svc, with that account's DOCKER_HOST) docker exec -i pgdt-db psql -X -U postgres -d lab_database -1 -v ON_ERROR_STOP=1 < db/rollback/069_grid_crosswalk_weight_from_dbt_prod_before.sql
-- Each table is created and filled from its materialized view (one read of it). No dbt run meanwhile.

DO $$
DECLARE
  got text;
BEGIN
  SELECT system_identifier::text INTO got FROM pg_control_system();
  -- The migration ran on the Windows warehouse; its result reached the record with the dump of T0 (2026-12-04T01:24:11Z).
  IF got IS DISTINCT FROM '7715257019992313899' THEN
    RAISE EXCEPTION 'the rollback of migrate_069 refuses to run: this server''s system_identifier is % and the warehouse of record''s is 7715257019992313899.', got;
  END IF;
END $$;

SET LOCAL lock_timeout = '10s';

DO $$
DECLARE
  stored constant text[] := ARRAY['grid.crosswalk_utility_area', 'grid.pv_cell_weight'];
  model constant text[] := ARRAY['dbt_prod.crosswalk_utility_area', 'dbt_prod.pv_cell_weight'];
  origin constant text[] := ARRAY['migrate_027', 'migrate_033'];
  i int;
  kind "char";
  owners text[] := ARRAY[]::text[];
  reads oid[];
  readers jsonb := '{}'::jsonb;
  r text;
  n bigint;
  n_model bigint;
BEGIN
  FOR i IN 1 .. 2 LOOP
    SELECT c.relkind INTO kind FROM pg_class c WHERE c.oid = to_regclass(stored[i]);
    IF kind IS DISTINCT FROM 'v' THEN
      RAISE EXCEPTION '% is not a view (relkind %): nothing of migrate_069 to roll back', stored[i], kind;
    END IF;
    SELECT array_agg(DISTINCT d.refobjid) INTO reads
      FROM pg_rewrite w JOIN pg_depend d ON d.objid = w.oid AND d.classid = 'pg_rewrite'::regclass AND d.refclassid = 'pg_class'::regclass
     WHERE w.ev_class = to_regclass(stored[i]) AND d.refobjid <> w.ev_class;
    IF to_regclass(model[i]) IS NULL OR reads IS DISTINCT FROM ARRAY[to_regclass(model[i])::oid] THEN
      RAISE EXCEPTION '% does not read % alone (expected migrate_069''s view): nothing to roll back', stored[i], model[i];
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

  -- in the reverse of the swap's order, the cell weights first; each table is the migration's own definition, filled with the model's rows
  DROP VIEW grid.pv_cell_weight;
  CREATE TABLE grid.pv_cell_weight (
    utility_area       text             NOT NULL,
    mesh_code          text             NOT NULL REFERENCES grid.cell_500m (mesh_code),
    cap_kw             double precision NOT NULL CHECK (cap_kw >= 0),
    w_cell             double precision CHECK (w_cell IS NULL OR (w_cell >= 0 AND w_cell <= 1)),
    native_resolution  text             NOT NULL CHECK (native_resolution IN ('100m', '250m', '500m', '1km')),
    derivation         text             NOT NULL CHECK (derivation IN ('nested_sum', 'nested_mean', 'equal_split', 'replicated', 'undefined_zero_weight')),
    basis_source       text             NOT NULL,
    PRIMARY KEY (utility_area, mesh_code),
    CONSTRAINT pv_cell_weight_labels CHECK (
      (derivation IN ('nested_sum', 'nested_mean') AND native_resolution IN ('100m', '250m', '500m'))
      OR (derivation IN ('equal_split', 'replicated') AND native_resolution = '1km')
      OR derivation = 'undefined_zero_weight')
  );
  INSERT INTO grid.pv_cell_weight (utility_area, mesh_code, cap_kw, w_cell, native_resolution, derivation, basis_source)
  SELECT utility_area, mesh_code, cap_kw, w_cell, native_resolution, derivation, basis_source
    FROM dbt_prod.pv_cell_weight;
  COMMENT ON TABLE grid.pv_cell_weight IS
    'A 500 m cell''s share of the certified PV capacity of a utility area: the cell''s certified capacity (grid.pv_capacity_cell, residential + commercial, itself an equal split of the public FIT 1 km table: native_resolution 1km, derivation equal_split) times the area''s share of the cell (overlap / covered area), over the area total. Public data only; usage reference (migrate_033). STORED: restored by the rollback of migrate_069 from dbt_prod.pv_cell_weight.';

  DROP VIEW grid.crosswalk_utility_area;
  CREATE TABLE grid.crosswalk_utility_area (
    mesh_code     text NOT NULL REFERENCES grid.cell_500m (mesh_code),
    utility_area  text NOT NULL,
    PRIMARY KEY (mesh_code)
  );
  INSERT INTO grid.crosswalk_utility_area (mesh_code, utility_area)
  SELECT mesh_code, utility_area
    FROM dbt_prod.crosswalk_utility_area;
  CREATE INDEX crosswalk_utility_area_mesh_idx ON grid.crosswalk_utility_area (mesh_code);
  COMMENT ON TABLE grid.crosswalk_utility_area IS
    'Grid cell to utility area (migrate_027): the utility whose stations'' service-area polygons cover the largest share of the cell (ties to the lower name). One row per cell. Derived from grid.crosswalk_substation, which is valid because the Voronoi polygons do not overlap. STORED: restored by the rollback of migrate_069 from dbt_prod.crosswalk_utility_area.';

  FOR i IN 1 .. 2 LOOP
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
      ('rollback of migrate_069', stored[i], format('stored again as %s''s table, filled from %s', origin[i], model[i]),
       'the reversal of migrate_069; the rows are the model''s, which equalled the stored table''s before the swap');
  END LOOP;

  UPDATE metadata.table_catalog
     SET description = 'Each 500 m cell''s utility area, STORED: restored from the dbt model by the rollback of migrate_069',
         source = 'rollback of migrate_069'
   WHERE schema_name = 'grid' AND table_name = 'crosswalk_utility_area';
  UPDATE metadata.table_catalog
     SET description = 'A 500 m cell''s share of its utility area''s certified PV capacity, STORED: restored from the dbt model by the rollback of migrate_069',
         source = 'rollback of migrate_069'
   WHERE schema_name = 'grid' AND table_name = 'pv_cell_weight';
END $$;

DELETE FROM metadata.schema_migrations WHERE version = '069';
