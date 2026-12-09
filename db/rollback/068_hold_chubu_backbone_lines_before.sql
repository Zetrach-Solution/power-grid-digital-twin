-- Reversal of migrate_068: the ten holds it wrote on Chubu 275 kV backbone lines go, with a canonical.correction_log line, and its ledger row.
--
-- What it means. The ten lines return to public_data.flow_estimation_input (87,590 rows), and both residuals key their ends by bare name onto six
-- distribution substations again. That is a release without a ruling, which the runbook forbids for a hold (docs/runbook/db_write_window.md, "Appendix:
-- releasing a hold"): run this only to undo migrate_068 itself, under the project lead's GO. A ruling on the ten is a new migration, not this file.
--
-- It deletes only rows migrate_068 wrote and nobody has decided since: the ten ids, decided_by still migrate_068's default. A row whose decider has
-- changed stops the file (a ruling was recorded on it; undo that first). The holds of migrate_029 are not touched.
--
-- A database write: the Lead runs it under its own GO, on pgdt-db only, as a superuser, in one transaction:
--   (on ESI, as pgdt-svc, with that account's DOCKER_HOST) docker exec -i pgdt-db psql -X -U postgres -d lab_database -1 -v ON_ERROR_STOP=1 < db/rollback/068_hold_chubu_backbone_lines_before.sql
-- Then the dbt model input_coverage needs a manual run of the DAG pgdt_dbt (a change of the hold is not a flow load).

DO $$
DECLARE
  got text;
BEGIN
  SELECT system_identifier::text INTO got FROM pg_control_system();
  -- The migration ran on the Windows warehouse; its result reached the record with the dump of T0 (2026-12-04T01:24:11Z).
  IF got IS DISTINCT FROM '7715257019992313899' THEN
    RAISE EXCEPTION 'the rollback of migrate_068 refuses to run: this server''s system_identifier is % and the warehouse of record''s is 7715257019992313899.', got;
  END IF;
END $$;

CREATE TEMP TABLE migrate_068_ids AS
SELECT n, 'chubu_kikan_line#275kV' || U&'\4EE5\4E0A\9001\96FB\7DDA\516C\8868\7528' || '#' || n AS equipment_id
  FROM unnest(ARRAY[36, 64, 65, 66, 67, 74, 92, 95, 106, 109]) n;

DO $$
DECLARE
  decided text;
  n bigint;
BEGIN
  SELECT string_agg(i.n::text, ', ' ORDER BY i.n) INTO decided
    FROM migrate_068_ids i JOIN public_data.flow_input_hold h
      ON h.utility = 'CHUBU' AND h.fiscal_year = 2024 AND h.equipment_id = i.equipment_id
   WHERE h.decided_by IS DISTINCT FROM 'default: fail closed, pending the project lead';
  IF decided IS NOT NULL THEN
    RAISE EXCEPTION 'the rollback of migrate_068: these held lines carry another decider than migrate_068''s default (a ruling was recorded; undo it first): columns %', decided;
  END IF;
  DELETE FROM public_data.flow_input_hold h USING migrate_068_ids i
   WHERE h.utility = 'CHUBU' AND h.fiscal_year = 2024 AND h.equipment_id = i.equipment_id
     AND h.decided_by = 'default: fail closed, pending the project lead';
  GET DIAGNOSTICS n = ROW_COUNT;
  INSERT INTO canonical.correction_log (actor, target, action, reason) VALUES
    ('rollback of migrate_068', 'public_data.flow_input_hold',
     format('released %s of the ten 275 kV Chubu backbone lines migrate_068 held (columns 36, 64, 65, 66, 67, 74, 92, 95, 106 and 109 of rule_79.xlsm)', n),
     'the reversal of migrate_068, under the project lead''s GO; no ruling on the lines');
  IF EXISTS (SELECT 1 FROM public_data.flow_input_hold h JOIN migrate_068_ids i
                ON h.utility = 'CHUBU' AND h.fiscal_year = 2024 AND h.equipment_id = i.equipment_id) THEN
    RAISE EXCEPTION 'the rollback of migrate_068: a held line is still held';
  END IF;
END $$;

DROP TABLE pg_temp.migrate_068_ids;
DELETE FROM metadata.schema_migrations WHERE version = '068';
