-- rehearse_pub_011: the checks that db/pub/restore_drill.py --rehearse-pending runs on its drill copy (pgdt_pub_drill) once migrate_pub_011 is applied there.
--
-- Not a migration (apply_pub.py applies migrate_pub_*.sql only). The drill sends this file as the administrative role inside one transaction that it rolls
-- back, so the probe rows below are never kept, and it sends the file to no other container. No transaction control in this file.
-- Each check raises an exception when it does not hold, which stops the session (ON_ERROR_STOP) and fails the rehearsal; a check that holds prints one line.
-- After this file, in the same transaction, the drill runs the statement GET /v1/checks sends (dt/api/store.py) under each API role, so that statement reads
-- the two probe rows too.

-- Two probe rows, one per audience. The administrative role is a superuser, to which row-level security does not apply.
INSERT INTO metadata.check_result (check_id, subject, source, status, audience, producer) VALUES
  ('rehearse.member', 'rehearse', 'restore', 'warn', 'member', 'restore_drill'),
  ('rehearse.internal', 'rehearse', 'restore', 'warn', 'internal', 'restore_drill');

-- pub_api_ro: SELECT only (db/pub/grants.yml), and row-level security shows it the member rows alone
SET LOCAL ROLE pub_api_ro;
DO $$
DECLARE
  attempt text;
  refused boolean;
BEGIN
  IF (SELECT count(*) FROM metadata.check_result WHERE producer = 'restore_drill') <> 1
     OR (SELECT count(*) FROM metadata.check_result WHERE producer = 'restore_drill' AND audience = 'member') <> 1
     OR (SELECT count(*) FROM metadata.check_result WHERE audience <> 'member') <> 0 THEN
    RAISE EXCEPTION 'rehearse_pub_011: pub_api_ro does not see exactly the member rows of metadata.check_result';
  END IF;
  FOREACH attempt IN ARRAY ARRAY[
      'INSERT INTO metadata.check_result (check_id, subject, source, status, producer) VALUES (''rehearse.write'', ''rehearse'', ''restore'', ''warn'', ''restore_drill'')',
      'UPDATE metadata.check_result SET status = ''fail'' WHERE producer = ''restore_drill''',
      'DELETE FROM metadata.check_result WHERE producer = ''restore_drill''']
  LOOP
    refused := false;
    BEGIN
      EXECUTE attempt;
    EXCEPTION
      WHEN insufficient_privilege THEN refused := true;
      WHEN raise_exception THEN refused := false;          -- the append-only trigger fired: the grant let the statement through
    END;
    IF NOT refused THEN
      RAISE EXCEPTION 'rehearse_pub_011: pub_api_ro was not refused by its grants: %', attempt;
    END IF;
  END LOOP;
END $$;
SELECT 'ok: pub_api_ro reads metadata.check_result, sees the member row only, and its grants refuse INSERT, UPDATE and DELETE';
RESET ROLE;

-- pub_api_internal: SELECT only (db/pub/grants.yml), and row-level security shows it every row
SET LOCAL ROLE pub_api_internal;
DO $$
DECLARE
  attempt text;
  refused boolean;
BEGIN
  IF (SELECT count(*) FROM metadata.check_result WHERE producer = 'restore_drill') <> 2
     OR (SELECT count(*) FROM metadata.check_result WHERE producer = 'restore_drill' AND audience = 'internal') <> 1 THEN
    RAISE EXCEPTION 'rehearse_pub_011: pub_api_internal does not see both probe rows of metadata.check_result';
  END IF;
  FOREACH attempt IN ARRAY ARRAY[
      'INSERT INTO metadata.check_result (check_id, subject, source, status, producer) VALUES (''rehearse.write'', ''rehearse'', ''restore'', ''warn'', ''restore_drill'')',
      'UPDATE metadata.check_result SET status = ''fail'' WHERE producer = ''restore_drill''',
      'DELETE FROM metadata.check_result WHERE producer = ''restore_drill''']
  LOOP
    refused := false;
    BEGIN
      EXECUTE attempt;
    EXCEPTION
      WHEN insufficient_privilege THEN refused := true;
      WHEN raise_exception THEN refused := false;          -- the append-only trigger fired: the grant let the statement through
    END;
    IF NOT refused THEN
      RAISE EXCEPTION 'rehearse_pub_011: pub_api_internal was not refused by its grants: %', attempt;
    END IF;
  END LOOP;
END $$;
SELECT 'ok: pub_api_internal reads metadata.check_result, sees both rows, and its grants refuse INSERT, UPDATE and DELETE';
RESET ROLE;

-- The migration's own probes again, now on the table apply_pub committed on the drill copy: in the same transaction as the probe rows above, which the drill
-- rolls back, and as the administrative role (after RESET ROLE). The triggers refuse UPDATE, DELETE and TRUNCATE, the superuser included
DO $$
DECLARE
  attempt text;
  refused boolean;
BEGIN
  FOREACH attempt IN ARRAY ARRAY['UPDATE', 'DELETE', 'TRUNCATE'] LOOP
    refused := false;
    BEGIN
      IF attempt = 'UPDATE' THEN
        UPDATE metadata.check_result SET status = 'fail' WHERE producer = 'restore_drill';
      ELSIF attempt = 'DELETE' THEN
        DELETE FROM metadata.check_result WHERE producer = 'restore_drill';
      ELSE
        TRUNCATE metadata.check_result;
      END IF;
    EXCEPTION WHEN raise_exception THEN refused := (SQLERRM LIKE 'metadata.check_result is append-only: ' || attempt || ' is refused%');
    END;
    IF NOT refused THEN
      RAISE EXCEPTION 'rehearse_pub_011: % of metadata.check_result was not refused by its trigger', attempt;
    END IF;
  END LOOP;
  IF (SELECT count(*) FROM metadata.check_result WHERE producer = 'restore_drill' AND status = 'warn') <> 2 THEN
    RAISE EXCEPTION 'rehearse_pub_011: the probe rows did not come through the refused UPDATE, DELETE and TRUNCATE unchanged';
  END IF;
END $$;
SELECT 'ok: the triggers refuse UPDATE, DELETE and TRUNCATE of metadata.check_result, for the administrative role too';
