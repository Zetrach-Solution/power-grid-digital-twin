-- migrate_059: canonical.substation_mesh gains the 25 TEPCO register stations it lacks, copied from the dbt model substation_mesh (2026-11-27)
--
-- Why. Backlog row 46. The Airflow DAG pgdt_dbt's first run (2026-11-27) found strangler_substation_mesh_identical red: dbt_dev.substation_mesh holds 6,194 rows
-- and canonical.substation_mesh 6,169. The 25 extra rows are TEPCO stations of the register (lab_data.substation_master, node_type 'haihen', with coordinates)
-- that the stored table does not hold at all (TEPCO 1,437 against 1,412); no row is only in the stored table and no stored code differs. The stored table was
-- built on 2026-07-09 by dt/foundation/build_mesh_foundation.py and is stale against the register; the model, the dataset's definition (dbt/models/substation_mesh.sql,
-- decision 0049), is right. The same 25 were listed read only on 2026-11-19 (the Estimation scientist's note on the staleness of this table) and are pinned below.
--
-- Not the builder. build_mesh_foundation.py's apply drops and recreates the table: that would drop the SELECT migrate_049 granted to dbt_runner (the strangler
-- proof could no longer read it) and stop on any relation that depends on the table. This file adds the missing rows in place, so the table, its key, its comment
-- and its grants stay as they are.
--
-- What it does, in one transaction:
--   * preconditions: dbt_dev.substation_mesh exists as dbt builds it (a table with the four columns utility, station_id, mesh_1km, mesh_500m, one row per key);
--     its keys are exactly the register's distribution substations with coordinates, both ways (a dbt build older than the register stops the file); and the
--     difference from the stored table is exactly the diagnosed one: no key only in the stored table, no key whose codes differ, and the keys only in the model are
--     the 25 TEPCO stations pinned below, no more and no fewer. A failed precondition stops the file and changes nothing.
--   * the write: INSERT of those 25 rows from dbt_dev.substation_mesh, and one line in canonical.correction_log, the project's record of rebuilds.
--
-- Readers. Nothing that feeds the engine or a published figure reads canonical.substation_mesh: its only readers are the strangler proof and the catalogue's
-- description text (dt/publish/db_inventory.py). docs/key_numbers.json, golden and the map do not change.
--
-- The firewall is unchanged: it reads lab_data.substation_master (the register's coordinates), dbt_dev.substation_mesh and the stored table, nothing from validation
-- or proprietary.
--
-- Lock. The stored table is locked in SHARE ROW EXCLUSIVE mode before it is compared (no other writer, readers unaffected), and the first read of the dbt table
-- holds ACCESS SHARE to the end, so a dbt build cannot replace it in between; lock_timeout makes the file fail, not queue, if either is busy. Apply it when no dbt
-- run is in progress.
--
-- Needs 049 (dbt_runner reads the table; the closing assertions read it as that role) and a dbt build of the model (the DAG pgdt_dbt). Refuses to run on any
-- server but pgdt-db (the same pin as 049 to 058). Idempotent: a second run finds no difference, skips the write and still runs the assertions.
-- Ends with assertions: no difference from dbt_dev.substation_mesh in either direction on all four columns, one row per register station with coordinates and
-- nothing else, the 25 present, dbt_runner reads a row as itself, and the correction_log line.
--
-- No transaction control in this file, so governance/migration_engine_reads.py can rehearse it inside a rolled-back transaction, and db/apply_migrations.py runs it in one
-- transaction with its ledger row (db/migration_txn.py).
-- Reversal: db/rollback/059_substation_mesh_before.sql (deletes the 25 pinned rows, records the reversal in canonical.correction_log, removes the ledger row).

-- 0. the refusal: only the development server
DO $$
DECLARE
  got text;
BEGIN
  SELECT system_identifier::text INTO got FROM pg_control_system();
  IF got IS DISTINCT FROM '7652183840304943142' THEN
    RAISE EXCEPTION 'migrate_059 refuses to run: this server''s system_identifier is % and pgdt-db''s is 7652183840304943142.', got;
  END IF;
END $$;

SET LOCAL lock_timeout = '10s';

-- 1. the preconditions and the write. A second run finds no difference and goes straight to the assertions.
DO $$
DECLARE
  -- the 25 TEPCO register stations the stored table lacks (listed read only on 2026-11-19, counted again on 2026-11-27), in code-point order
  pinned text[] := ARRAY['HL_1', 'HL_1001', 'HL_1103', 'HL_1104', 'HL_1105', 'HL_1213', 'HL_1337', 'HL_1341', 'HL_193', 'HL_395', 'HL_503', 'HL_668', 'HL_669',
                         'HL_670', 'HL_672', 'HL_673', 'HL_675', 'HL_680', 'HL_681', 'HL_684', 'HL_687', 'HL_689', 'HL_692', 'HL_756', 'HL_926'];
  dbt_kind "char";
  dbt_cols text;
  n_rows bigint;
  n_keys bigint;
  stale bigint;
  only_stored bigint;
  changed bigint;
  only_dbt text[];
  n bigint;
BEGIN
  IF to_regclass('dbt_dev.substation_mesh') IS NULL THEN
    RAISE EXCEPTION 'migrate_059: dbt_dev.substation_mesh does not exist: run the DAG pgdt_dbt once, then apply';
  END IF;
  SELECT c.relkind INTO dbt_kind FROM pg_class c WHERE c.oid = 'dbt_dev.substation_mesh'::regclass;
  IF dbt_kind <> 'r' THEN
    RAISE EXCEPTION 'migrate_059: dbt_dev.substation_mesh is not a table (relkind %)', dbt_kind;
  END IF;
  SELECT string_agg(a.attname, ',' ORDER BY a.attnum) INTO dbt_cols
    FROM pg_attribute a WHERE a.attrelid = 'dbt_dev.substation_mesh'::regclass AND a.attnum > 0 AND NOT a.attisdropped;
  IF dbt_cols IS DISTINCT FROM 'utility,station_id,mesh_1km,mesh_500m' THEN
    RAISE EXCEPTION 'migrate_059: dbt_dev.substation_mesh has the columns % (expected utility,station_id,mesh_1km,mesh_500m)', dbt_cols;
  END IF;

  LOCK TABLE canonical.substation_mesh IN SHARE ROW EXCLUSIVE MODE;   -- no other writer until the end; readers go on
  PERFORM 1 FROM dbt_dev.substation_mesh LIMIT 1;                     -- holds ACCESS SHARE to the end: no dbt build can replace it before the write is done

  SELECT count(*), count(DISTINCT (utility, station_id)) INTO n_rows, n_keys FROM dbt_dev.substation_mesh;
  IF n_rows = 0 OR n_rows <> n_keys THEN
    RAISE EXCEPTION 'migrate_059: dbt_dev.substation_mesh has % rows over % keys (expected one row per key, and some rows)', n_rows, n_keys;
  END IF;

  -- the dbt rows are current: their keys are the register's distribution substations with coordinates, both ways
  SELECT count(*) INTO stale FROM (
    (SELECT utility, station_id FROM dbt_dev.substation_mesh
     EXCEPT SELECT utility, station_id FROM lab_data.substation_master WHERE node_type = 'haihen' AND lon IS NOT NULL)
    UNION ALL
    (SELECT utility, station_id FROM lab_data.substation_master WHERE node_type = 'haihen' AND lon IS NOT NULL
     EXCEPT SELECT utility, station_id FROM dbt_dev.substation_mesh)) d;
  IF stale <> 0 THEN
    RAISE EXCEPTION 'migrate_059: dbt_dev.substation_mesh and the register differ in % key(s): the dbt build is older than the register; run the DAG pgdt_dbt, then apply', stale;
  END IF;

  -- the difference from the stored table is exactly the diagnosed one
  SELECT count(*) INTO only_stored FROM canonical.substation_mesh s
   WHERE NOT EXISTS (SELECT 1 FROM dbt_dev.substation_mesh d WHERE d.utility = s.utility AND d.station_id = s.station_id);
  SELECT count(*) INTO changed FROM canonical.substation_mesh s JOIN dbt_dev.substation_mesh d ON d.utility = s.utility AND d.station_id = s.station_id
   WHERE s.mesh_1km IS DISTINCT FROM d.mesh_1km OR s.mesh_500m IS DISTINCT FROM d.mesh_500m;
  SELECT coalesce(array_agg(d.utility || ':' || d.station_id ORDER BY d.utility, d.station_id), ARRAY[]::text[]) INTO only_dbt FROM dbt_dev.substation_mesh d
   WHERE NOT EXISTS (SELECT 1 FROM canonical.substation_mesh s WHERE s.utility = d.utility AND s.station_id = d.station_id);

  IF only_stored = 0 AND changed = 0 AND cardinality(only_dbt) = 0 THEN
    RAISE NOTICE 'migrate_059: canonical.substation_mesh already equals dbt_dev.substation_mesh';
    RETURN;
  END IF;
  IF only_stored <> 0 OR changed <> 0 THEN
    RAISE EXCEPTION 'migrate_059: % stored key(s) are not in the model and % key(s) carry other codes: not the diagnosed difference (25 missing TEPCO rows alone); measure it again', only_stored, changed;
  END IF;
  IF only_dbt IS DISTINCT FROM (SELECT array_agg('TEPCO:' || k ORDER BY 'TEPCO:' || k) FROM unnest(pinned) k) THEN
    RAISE EXCEPTION 'migrate_059: the keys missing from canonical.substation_mesh are % (%), not the 25 pinned TEPCO stations: measure it again', cardinality(only_dbt), array_to_string(only_dbt, ', ');
  END IF;

  INSERT INTO canonical.substation_mesh (utility, station_id, mesh_1km, mesh_500m)
  SELECT d.utility, d.station_id, d.mesh_1km, d.mesh_500m
    FROM dbt_dev.substation_mesh d
   WHERE d.utility = 'TEPCO' AND d.station_id = ANY (pinned)
     AND NOT EXISTS (SELECT 1 FROM canonical.substation_mesh s WHERE s.utility = d.utility AND s.station_id = d.station_id);
  GET DIAGNOSTICS n = ROW_COUNT;
  IF n <> 25 THEN
    RAISE EXCEPTION 'migrate_059: inserted % rows (expected 25)', n;
  END IF;

  INSERT INTO canonical.correction_log (actor, target, action, reason) VALUES
    ('migrate_059', 'canonical.substation_mesh', 'add the 25 TEPCO register stations the table lacked, from dbt_dev.substation_mesh',
     'stale since 2026-07-09 against lab_data.substation_master; found by the strangler proof of the dbt model substation_mesh (backlog row 46)');
END $$;

-- 2. the assertions, on every run
DO $$
DECLARE
  differ bigint;
  n_stored bigint;
  n_register bigint;
  extra bigint;
  seen boolean;
BEGIN
  SELECT count(*) INTO differ FROM (
    (SELECT utility, station_id, mesh_1km, mesh_500m FROM canonical.substation_mesh
     EXCEPT SELECT utility, station_id, mesh_1km, mesh_500m FROM dbt_dev.substation_mesh)
    UNION ALL
    (SELECT utility, station_id, mesh_1km, mesh_500m FROM dbt_dev.substation_mesh
     EXCEPT SELECT utility, station_id, mesh_1km, mesh_500m FROM canonical.substation_mesh)) d;
  IF differ <> 0 THEN
    RAISE EXCEPTION 'migrate_059: canonical.substation_mesh and dbt_dev.substation_mesh still differ in % row(s)', differ;
  END IF;

  SELECT count(*) INTO n_stored FROM canonical.substation_mesh;
  SELECT count(*) INTO n_register FROM lab_data.substation_master WHERE node_type = 'haihen' AND lon IS NOT NULL;
  SELECT count(*) INTO extra FROM canonical.substation_mesh s
   WHERE NOT EXISTS (SELECT 1 FROM lab_data.substation_master m
                      WHERE m.utility = s.utility AND m.station_id = s.station_id AND m.node_type = 'haihen' AND m.lon IS NOT NULL);
  IF n_stored <> n_register OR extra <> 0 THEN
    RAISE EXCEPTION 'migrate_059: canonical.substation_mesh holds % rows, % of them not a register station with coordinates; the register has %', n_stored, extra, n_register;
  END IF;

  IF (SELECT count(*) FROM canonical.substation_mesh WHERE utility = 'TEPCO' AND station_id = ANY (ARRAY['HL_1', 'HL_1001', 'HL_1103', 'HL_1104', 'HL_1105', 'HL_1213',
        'HL_1337', 'HL_1341', 'HL_193', 'HL_395', 'HL_503', 'HL_668', 'HL_669', 'HL_670', 'HL_672', 'HL_673', 'HL_675', 'HL_680', 'HL_681', 'HL_684', 'HL_687',
        'HL_689', 'HL_692', 'HL_756', 'HL_926'])) <> 25 THEN
    RAISE EXCEPTION 'migrate_059: the 25 pinned TEPCO stations are not all in canonical.substation_mesh';
  END IF;

  -- the grant of 049 survives: dbt_runner reads a row as itself
  IF NOT has_table_privilege('dbt_runner', 'canonical.substation_mesh', 'SELECT') THEN
    RAISE EXCEPTION 'migrate_059: dbt_runner cannot read canonical.substation_mesh';
  END IF;
  SET LOCAL ROLE dbt_runner;
  EXECUTE 'SELECT EXISTS (SELECT 1 FROM canonical.substation_mesh)' INTO seen;
  RESET ROLE;
  IF NOT seen THEN
    RAISE EXCEPTION 'migrate_059: dbt_runner is granted canonical.substation_mesh but reads no row of it';
  END IF;

  IF NOT EXISTS (SELECT 1 FROM canonical.correction_log WHERE actor = 'migrate_059' AND target = 'canonical.substation_mesh') THEN
    RAISE EXCEPTION 'migrate_059: canonical.correction_log has no line for migrate_059';
  END IF;
END $$;
