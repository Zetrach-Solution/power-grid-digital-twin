-- migrate_pub_011: the check-result table of the publication database (backend modernisation, slice 1; PGDT_state/platform/backend_modernisation_2026-11-24.md)
--
-- Hand-written. One table, metadata.check_result, appended to by the producers that already run (the freshness rows, the publication-integrity checks) and read by the API and,
-- through it, by monitoring and the data catalogue. Every row says: which check (check_id), about which dataset (subject, the dataset id of decision 0049), narrowed by which facets
-- (scope, for example {"area":"KYUSHU","fy":2024}: area and year are facets, never part of the subject), what came out (status), who may see the row (audience: member or internal,
-- internal by default), and, for a status that is a figure, what was measured against what threshold.
-- Append-only: a trigger refuses UPDATE, DELETE and TRUNCATE, and no role is granted them; a correction is a later row.
-- The columns follow OpenLineage DataQualityAssertions (check_id = assertion, column_name = column, status = success) and dbt run_results (detail = message, failures = failures, duration_ms = execution_time);
-- source says what produced the row (dbt, contract, freshness, restore, probe: the values of decision 0049).
-- A check that reads the validation or the proprietary schema carries a status only: reads_restricted = true forces measured, threshold, detail and failures to be null and the audience to be
-- internal (a CHECK constraint), so no figure derived from validation data is ever stored on the publication side (V10, C17).
-- Row-level security separates the audiences in the database, as the schemas pub and pub_internal do: pub_api_ro sees only audience = 'member' rows, pub_api_internal sees all rows.
-- No new login role: the producers write through db/pub/apply_pub.py as the existing loaders do (the superuser path, which row-level security does not apply to).
-- Both API roles get SELECT and nothing else (db/pub/grants.yml lists the table under both, and under `added_metadata` so that migrate_pub_003 stays byte-identical).
-- The table is classified in metadata.table_catalog at the end of this file and is left out of the snapshot's data (operational data, like metadata.access_log).
-- No transaction control in this file: db/pub/apply_pub.py runs it with psql -1 together with its schema_migrations record.
-- Reversal (before any row is relied on): DROP TABLE metadata.check_result; DROP FUNCTION metadata.check_result_append_only();
--   DELETE FROM metadata.table_catalog WHERE schema_name = 'metadata' AND table_name = 'check_result';  DELETE FROM metadata.schema_migrations WHERE version = 'pub_011';

DO $$
BEGIN
  IF current_database() <> 'pgdt_pub' THEN
    RAISE EXCEPTION 'migrate_pub_011 refuses to run in database %: it runs only in pgdt_pub', current_database();
  END IF;
  IF to_regclass('metadata.table_catalog') IS NULL THEN
    RAISE EXCEPTION 'migrate_pub_011: metadata.table_catalog does not exist (migrate_pub_001 has not been applied)';
  END IF;
  IF to_regclass('metadata.check_result') IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_pub_011: metadata.check_result already exists';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'pub_owner') OR NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'pub_api_ro')
     OR NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'pub_api_internal') THEN
    RAISE EXCEPTION 'migrate_pub_011: a role of migrate_pub_001 is missing';
  END IF;
END $$;

SET ROLE pub_owner;

CREATE TABLE metadata.check_result (
  result_id        uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  checked_at       timestamptz NOT NULL DEFAULT now(),
  check_id         text NOT NULL CHECK (check_id ~ '^[A-Za-z0-9_.:-]{1,80}$'),         -- the assertion name (a dbt test: its unique_id)
  subject          text NOT NULL CHECK (subject ~ '^[a-z0-9_.-]{1,80}$'),          -- the dataset id (decision 0049; docs/GLOSSARY.md); monitoring and the catalogue key their rows on it
  column_name      text,                                                            -- the column the assertion is about, when it is about one (OpenLineage DataQualityAssertions `column`)
  source           text NOT NULL CHECK (source IN ('dbt', 'contract', 'freshness', 'restore', 'probe')),   -- what produced the row
  failures         integer CHECK (failures >= 0),                                   -- dbt run_results `failures`: the number of rows that failed, when the producer counts them
  scope            jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(scope) = 'object'),   -- facets such as {"area":"KYUSHU","fy":2024}; area and year are not part of the subject
  status           text NOT NULL CHECK (status IN ('pass', 'fail', 'warn', 'skipped')),
  audience         text NOT NULL DEFAULT 'internal' CHECK (audience IN ('member', 'internal')),
  reads_restricted boolean NOT NULL DEFAULT false,                                  -- true when the check reads the validation or the proprietary schema: the row then carries a status only
  measured         text,
  threshold        text,
  detail           text,                                                            -- dbt `message`
  run_id           text,
  producer         text NOT NULL,                                                   -- the script and its git sha
  duration_ms      integer CHECK (duration_ms >= 0),                                -- dbt `execution_time`, in milliseconds
  CONSTRAINT restricted_rows_carry_status_only
    CHECK (NOT reads_restricted OR (measured IS NULL AND threshold IS NULL AND detail IS NULL AND failures IS NULL AND audience = 'internal'))
);
CREATE INDEX check_result_subject_check_time ON metadata.check_result (subject, check_id, checked_at DESC);
CREATE INDEX check_result_time ON metadata.check_result (checked_at DESC);
COMMENT ON TABLE metadata.check_result IS 'the append-only check-result table: one row per check run, keyed by the dataset id (subject) with facets in scope; a check that reads validation or proprietary data carries a status only';

CREATE FUNCTION metadata.check_result_append_only() RETURNS trigger LANGUAGE plpgsql AS $f$
BEGIN
  RAISE EXCEPTION 'metadata.check_result is append-only: % is refused (a correction is a later row)', TG_OP;
END
$f$;
CREATE TRIGGER check_result_no_update_delete BEFORE UPDATE OR DELETE ON metadata.check_result FOR EACH ROW EXECUTE FUNCTION metadata.check_result_append_only();
CREATE TRIGGER check_result_no_truncate BEFORE TRUNCATE ON metadata.check_result FOR EACH STATEMENT EXECUTE FUNCTION metadata.check_result_append_only();

ALTER TABLE metadata.check_result ENABLE ROW LEVEL SECURITY;
CREATE POLICY member_sees_member_rows ON metadata.check_result FOR SELECT TO pub_api_ro USING (audience = 'member');
CREATE POLICY internal_sees_all ON metadata.check_result FOR SELECT TO pub_api_internal USING (true);

RESET ROLE;

GRANT SELECT ON metadata.check_result TO pub_api_ro, pub_api_internal;

INSERT INTO metadata.table_catalog (schema_name, table_name, description, sensitivity, source)
VALUES ('metadata', 'check_result', 'internal check-result table: the append-only results of the checks, keyed by dataset id; member rows are served to members, a check on restricted data carries a status only', 'lab', 'migrate_pub_011');

-- closing assertions
DO $$
DECLARE
  bad text;
  cname text;
  refused boolean := false;
  refused_update boolean := false;
  refused_delete boolean := false;
  refused_truncate boolean := false;
  accepted_member boolean := false;
  accepted_restricted boolean := false;
BEGIN
  IF (SELECT array_agg(column_name::text ORDER BY ordinal_position) FROM information_schema.columns WHERE table_schema = 'metadata' AND table_name = 'check_result')
       IS DISTINCT FROM ARRAY['result_id', 'checked_at', 'check_id', 'subject', 'column_name', 'source', 'failures', 'scope', 'status', 'audience', 'reads_restricted', 'measured', 'threshold', 'detail', 'run_id', 'producer', 'duration_ms'] THEN
    RAISE EXCEPTION 'migrate_pub_011: metadata.check_result does not have the columns this migration defines';
  END IF;
  IF (SELECT count(*) FROM pg_constraint WHERE conrelid = 'metadata.check_result'::regclass AND conname = 'restricted_rows_carry_status_only' AND contype = 'c') <> 1 THEN
    RAISE EXCEPTION 'migrate_pub_011: the restricted-rows constraint is missing';
  END IF;
  IF (SELECT count(*) FROM pg_trigger WHERE tgrelid = 'metadata.check_result'::regclass AND NOT tgisinternal AND tgname IN ('check_result_no_update_delete', 'check_result_no_truncate')) <> 2 THEN
    RAISE EXCEPTION 'migrate_pub_011: the append-only triggers are missing';
  END IF;
  IF NOT (SELECT relrowsecurity FROM pg_class WHERE oid = 'metadata.check_result'::regclass) THEN
    RAISE EXCEPTION 'migrate_pub_011: row-level security is not enabled on metadata.check_result';
  END IF;
  IF (SELECT array_agg(policyname::text ORDER BY policyname) FROM pg_policies WHERE schemaname = 'metadata' AND tablename = 'check_result')
       IS DISTINCT FROM ARRAY['internal_sees_all', 'member_sees_member_rows'] THEN
    RAISE EXCEPTION 'migrate_pub_011: the two row-level security policies are not exactly internal_sees_all and member_sees_member_rows';
  END IF;
  IF NOT (has_table_privilege('pub_api_ro', 'metadata.check_result', 'SELECT') AND has_table_privilege('pub_api_internal', 'metadata.check_result', 'SELECT')) THEN
    RAISE EXCEPTION 'migrate_pub_011: an API role cannot read metadata.check_result';
  END IF;
  SELECT string_agg(r || ':' || p, ',') INTO bad
    FROM unnest(ARRAY['pub_api_ro', 'pub_api_internal', 'pub_log_w', 'pub_log_r']) r, unnest(ARRAY['INSERT', 'UPDATE', 'DELETE', 'TRUNCATE', 'REFERENCES', 'TRIGGER']) p
   WHERE has_table_privilege(r, 'metadata.check_result', p);
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_pub_011: a role can write to metadata.check_result (%)', bad;
  END IF;
  IF has_table_privilege('pub_log_w', 'metadata.check_result', 'SELECT') OR has_table_privilege('pub_log_r', 'metadata.check_result', 'SELECT') THEN
    RAISE EXCEPTION 'migrate_pub_011: a log role can read metadata.check_result';
  END IF;
  IF (SELECT count(*) FROM metadata.table_catalog WHERE schema_name = 'metadata' AND table_name = 'check_result' AND sensitivity = 'lab' AND source = 'migrate_pub_011') <> 1 THEN
    RAISE EXCEPTION 'migrate_pub_011: the catalogue row of metadata.check_result is not (metadata, lab) with this source';
  END IF;
  -- the constraint really refuses a restricted row that carries a figure (the insert is not kept: the sub-block ends in an exception either way). Only a violation of
  -- restricted_rows_carry_status_only counts as the refusal: a probe refused by another constraint would not show that this one holds.
  BEGIN
    INSERT INTO metadata.check_result (check_id, subject, source, status, reads_restricted, measured, producer) VALUES ('probe', 'probe', 'contract', 'pass', true, '1', 'migrate_pub_011');
    RAISE EXCEPTION 'probe-accepted';
  EXCEPTION
    WHEN check_violation THEN GET STACKED DIAGNOSTICS cname = CONSTRAINT_NAME; refused := (cname = 'restricted_rows_carry_status_only');
    WHEN raise_exception THEN refused := false;
  END;
  IF NOT refused THEN
    RAISE EXCEPTION 'migrate_pub_011: a restricted row carrying a measured value was accepted';
  END IF;
  -- and a restricted row that carries a failure count
  refused := false;
  BEGIN
    INSERT INTO metadata.check_result (check_id, subject, source, status, reads_restricted, failures, producer) VALUES ('probe', 'probe', 'contract', 'fail', true, 3, 'migrate_pub_011');
    RAISE EXCEPTION 'probe-accepted';
  EXCEPTION
    WHEN check_violation THEN GET STACKED DIAGNOSTICS cname = CONSTRAINT_NAME; refused := (cname = 'restricted_rows_carry_status_only');
    WHEN raise_exception THEN refused := false;
  END;
  IF NOT refused THEN
    RAISE EXCEPTION 'migrate_pub_011: a restricted row carrying a failure count was accepted';
  END IF;
  -- and a restricted row for the member audience
  refused := false;
  BEGIN
    INSERT INTO metadata.check_result (check_id, subject, source, status, reads_restricted, audience, producer) VALUES ('probe', 'probe', 'contract', 'pass', true, 'member', 'migrate_pub_011');
    RAISE EXCEPTION 'probe-accepted';
  EXCEPTION
    WHEN check_violation THEN GET STACKED DIAGNOSTICS cname = CONSTRAINT_NAME; refused := (cname = 'restricted_rows_carry_status_only');
    WHEN raise_exception THEN refused := false;
  END;
  IF NOT refused THEN
    RAISE EXCEPTION 'migrate_pub_011: a restricted row for the member audience was accepted';
  END IF;
  -- a status-only restricted row and a member row with a figure are accepted (rolled back by the exception that ends each sub-block)
  BEGIN
    INSERT INTO metadata.check_result (check_id, subject, source, status, reads_restricted, producer) VALUES ('probe', 'probe', 'contract', 'pass', true, 'migrate_pub_011');
    RAISE EXCEPTION 'probe-ok-restricted';
  EXCEPTION WHEN raise_exception THEN accepted_restricted := (SQLERRM = 'probe-ok-restricted');
  END;
  BEGIN
    INSERT INTO metadata.check_result (check_id, subject, source, status, audience, measured, threshold, failures, producer) VALUES ('probe', 'probe', 'dbt', 'pass', 'member', '1', '2', 0, 'migrate_pub_011');
    RAISE EXCEPTION 'probe-ok-member';
  EXCEPTION WHEN raise_exception THEN accepted_member := (SQLERRM = 'probe-ok-member');
  END;
  IF NOT (accepted_restricted AND accepted_member) THEN
    RAISE EXCEPTION 'migrate_pub_011: a valid row was refused (status-only restricted: %, member with a figure: %)', accepted_restricted, accepted_member;
  END IF;
  -- UPDATE and DELETE of a row are refused by the row trigger: each sub-block first inserts a probe row, so the trigger has a row to fire on, and only the
  -- trigger's own message counts as the refusal (the probe row goes with the sub-block's rollback)
  BEGIN
    INSERT INTO metadata.check_result (check_id, subject, source, status, producer) VALUES ('probe', 'probe', 'contract', 'pass', 'migrate_pub_011');
    UPDATE metadata.check_result SET status = 'fail' WHERE producer = 'migrate_pub_011';
    RAISE EXCEPTION 'probe-update-accepted';
  EXCEPTION WHEN raise_exception THEN refused_update := (SQLERRM LIKE 'metadata.check_result is append-only: UPDATE is refused%');
  END;
  BEGIN
    INSERT INTO metadata.check_result (check_id, subject, source, status, producer) VALUES ('probe', 'probe', 'contract', 'pass', 'migrate_pub_011');
    DELETE FROM metadata.check_result WHERE producer = 'migrate_pub_011';
    RAISE EXCEPTION 'probe-delete-accepted';
  EXCEPTION WHEN raise_exception THEN refused_delete := (SQLERRM LIKE 'metadata.check_result is append-only: DELETE is refused%');
  END;
  IF NOT (refused_update AND refused_delete) THEN
    RAISE EXCEPTION 'migrate_pub_011: UPDATE or DELETE of a row of metadata.check_result was not refused (update refused: %, delete refused: %)', refused_update, refused_delete;
  END IF;
  -- TRUNCATE is refused by its trigger
  BEGIN
    TRUNCATE metadata.check_result;
  EXCEPTION WHEN raise_exception THEN refused_truncate := (SQLERRM LIKE 'metadata.check_result is append-only: TRUNCATE is refused%');
  END;
  IF NOT refused_truncate THEN
    RAISE EXCEPTION 'migrate_pub_011: TRUNCATE of metadata.check_result was not refused';
  END IF;
  IF (SELECT count(*) FROM metadata.check_result) <> 0 THEN
    RAISE EXCEPTION 'migrate_pub_011: a probe row was kept';
  END IF;
END $$;
