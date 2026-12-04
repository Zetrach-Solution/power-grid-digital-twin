-- migrate_pub_007: the access log names who made a request and how much was sent (L1 and L2 of the security proposal, 2026-11-06)
--
-- Hand-written. metadata.access_log had an audience but no caller, so an export could not be traced to a member. Two nullable columns are added:
--     subject         text    the token's `sub` claim (Keycloak's user id, a UUID): a pseudonym. Never an email or a name; null for a caller with no valid token.
--     response_bytes  bigint  the size of the body the client was sent (0 for HEAD): with the path it audits every export.
-- Both are nullable so the existing rows stay as they are. pub_log_w already has INSERT on the whole table (a table-level grant covers the new columns) and still
-- has no SELECT, no UPDATE and no DELETE; no other role has any privilege on the table, and this file grants nothing. The assertions at the end read that back.
-- The API refuses to write a log row unless both columns exist (dt/api/store.py), so this file must be applied before the API is restarted with the new code.
-- No transaction control in this file: db/pub/apply_pub.py runs it with psql -1 together with its schema_migrations record.
-- Reversal: ALTER TABLE metadata.access_log DROP COLUMN subject, DROP COLUMN response_bytes;  DELETE FROM metadata.schema_migrations WHERE version = 'pub_007';

DO $$
BEGIN
  IF current_database() <> 'pgdt_pub' THEN
    RAISE EXCEPTION 'migrate_pub_007 refuses to run in database %: it runs only in pgdt_pub', current_database();
  END IF;
  IF to_regclass('metadata.access_log') IS NULL THEN
    RAISE EXCEPTION 'migrate_pub_007: metadata.access_log does not exist (migrate_pub_001 has not been applied)';
  END IF;
  IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = 'metadata' AND table_name = 'access_log' AND column_name IN ('subject', 'response_bytes')) THEN
    RAISE EXCEPTION 'migrate_pub_007: metadata.access_log already has subject or response_bytes';
  END IF;
END $$;

ALTER TABLE metadata.access_log ADD COLUMN subject text, ADD COLUMN response_bytes bigint;
COMMENT ON COLUMN metadata.access_log.subject IS 'the token sub claim (a pseudonymous user id); null when the caller had no valid token';
COMMENT ON COLUMN metadata.access_log.response_bytes IS 'bytes of the body sent to the client (0 for HEAD)';

-- closing assertions
DO $$
DECLARE
  bad text;
BEGIN
  IF (SELECT count(*) FROM information_schema.columns WHERE table_schema = 'metadata' AND table_name = 'access_log' AND column_name IN ('subject', 'response_bytes') AND is_nullable = 'YES') <> 2 THEN
    RAISE EXCEPTION 'migrate_pub_007: the two columns are missing or not nullable';
  END IF;
  IF NOT has_table_privilege('pub_log_w', 'metadata.access_log', 'INSERT') THEN
    RAISE EXCEPTION 'migrate_pub_007: pub_log_w lost INSERT on metadata.access_log';
  END IF;
  SELECT string_agg(p, ',') INTO bad FROM unnest(ARRAY['SELECT', 'UPDATE', 'DELETE', 'TRUNCATE', 'REFERENCES', 'TRIGGER']) p
   WHERE has_table_privilege('pub_log_w', 'metadata.access_log', p);
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_pub_007: pub_log_w holds % on metadata.access_log', bad;
  END IF;
  SELECT string_agg(r || ':' || p, ',') INTO bad FROM unnest(ARRAY['pub_api_ro', 'pub_api_internal']) r, unnest(ARRAY['SELECT', 'INSERT', 'UPDATE', 'DELETE']) p
   WHERE has_table_privilege(r, 'metadata.access_log', p);
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_pub_007: an API role can reach metadata.access_log: %', bad;
  END IF;
END $$;
