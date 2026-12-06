-- Reversal of migrate_059: canonical.substation_mesh without the 25 TEPCO register stations that migrate_059 added, as it stood from 2026-07-09; one line in
-- canonical.correction_log records the reversal (the log is append-only, so migrate_059's line stays), and the ledger row goes.
--
-- After it the strangler proof strangler_substation_mesh_identical is red again on TEPCO, as it was before migrate_059. No code depends on the 25 rows, so it can
-- run before or after a revert of migrate_059's pull request.
--
-- A database write: the Lead runs it under its own GO, on pgdt-db only, as a superuser, in one transaction:
--   (on ESI, as pgdt-svc, with that account's DOCKER_HOST) docker exec -i pgdt-db psql -X -U postgres -d lab_database -1 -v ON_ERROR_STOP=1 < db/rollback/059_substation_mesh_before.sql

DO $$
DECLARE
  got text;
BEGIN
  SELECT system_identifier::text INTO got FROM pg_control_system();
  -- The migration ran on the Windows warehouse; its result reached the record with the dump of T0 (2026-12-04T01:24:11Z).
  IF got IS DISTINCT FROM '7715257019992313899' THEN
    RAISE EXCEPTION 'the rollback of migrate_059 refuses to run: this server''s system_identifier is % and the warehouse of record''s is 7715257019992313899.', got;
  END IF;
END $$;

SET LOCAL lock_timeout = '10s';

DO $$
DECLARE
  -- the same 25 keys migrate_059 pins
  pinned text[] := ARRAY['HL_1', 'HL_1001', 'HL_1103', 'HL_1104', 'HL_1105', 'HL_1213', 'HL_1337', 'HL_1341', 'HL_193', 'HL_395', 'HL_503', 'HL_668', 'HL_669',
                         'HL_670', 'HL_672', 'HL_673', 'HL_675', 'HL_680', 'HL_681', 'HL_684', 'HL_687', 'HL_689', 'HL_692', 'HL_756', 'HL_926'];
  n bigint;
BEGIN
  IF NOT EXISTS (SELECT 1 FROM canonical.correction_log WHERE actor = 'migrate_059' AND target = 'canonical.substation_mesh') THEN
    RAISE EXCEPTION 'canonical.correction_log has no line for migrate_059: nothing to roll back';
  END IF;
  LOCK TABLE canonical.substation_mesh IN SHARE ROW EXCLUSIVE MODE;
  DELETE FROM canonical.substation_mesh WHERE utility = 'TEPCO' AND station_id = ANY (pinned);
  GET DIAGNOSTICS n = ROW_COUNT;
  IF n <> 25 THEN
    RAISE EXCEPTION 'the rollback of migrate_059 would delete % rows (expected the 25 it added): nothing is changed', n;
  END IF;
  INSERT INTO canonical.correction_log (actor, target, action, reason) VALUES
    ('rollback of migrate_059', 'canonical.substation_mesh', 'remove the 25 TEPCO register stations migrate_059 added',
     'db/rollback/059_substation_mesh_before.sql, run under the Lead''s GO');
  DELETE FROM metadata.schema_migrations WHERE version = '059';
END $$;
