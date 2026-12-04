-- migrate_pub_005: the internal headroom reason `no-covariates`
--
-- Hand-written. The Validator's ruling of 2026-10-23 (headroom_ruling_2026-10-22.md, addendum section 3) takes the covariate-less fallback stations (layer z2, no mesh allocation,
-- PV zero in every hour) out of the member set. Their internal reason in pub_internal.headroom_flags is `no-covariates`, tested after `series-shared` and before `negative-demand`.
-- migrate_pub_002 limits the reason column to four words, so the limit is replaced by one with five. A migration is never edited once it can have been applied, so this is a new one.
-- Nothing changes for members: the member reason stays `noOwnSeries`, and pub_internal.headroom_flags is readable by pub_api_internal only (migrate_pub_003, unchanged).
-- No transaction control in this file: db/pub/apply_pub.py runs it with psql -1 together with its schema_migrations record.
-- Reversal (before any row holds the new word): ALTER TABLE pub_internal.headroom_flags DROP CONSTRAINT headroom_flags_reason_check,
--   ADD CONSTRAINT headroom_flags_reason_check CHECK (reason IN ('no-published-flow', 'no-capacity', 'series-shared', 'negative-demand'));
--   DELETE FROM metadata.schema_migrations WHERE version = 'pub_005';

DO $$
BEGIN
  IF current_database() <> 'pgdt_pub' THEN
    RAISE EXCEPTION 'migrate_pub_005 refuses to run in database %: it runs only in pgdt_pub', current_database();
  END IF;
  IF to_regclass('pub_internal.headroom_flags') IS NULL THEN
    RAISE EXCEPTION 'migrate_pub_005: pub_internal.headroom_flags does not exist (migrate_pub_002 has not been applied)';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'pub_internal.headroom_flags'::regclass AND conname = 'headroom_flags_reason_check') THEN
    RAISE EXCEPTION 'migrate_pub_005: the constraint headroom_flags_reason_check is not where migrate_pub_002 put it';
  END IF;
END $$;

SET ROLE pub_owner;

ALTER TABLE pub_internal.headroom_flags DROP CONSTRAINT headroom_flags_reason_check;
ALTER TABLE pub_internal.headroom_flags
  ADD CONSTRAINT headroom_flags_reason_check CHECK (reason IN ('no-published-flow', 'no-capacity', 'series-shared', 'no-covariates', 'negative-demand'));

RESET ROLE;
