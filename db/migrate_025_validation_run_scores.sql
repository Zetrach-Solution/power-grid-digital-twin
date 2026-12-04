-- migrate_025: the monthly validation scores move to validation.run_scores (decision 0016 §1, IWA-125)
--
-- Why. The validator's monthly blind scores (IWA-81) live in lab_data.estimation_run.metrics,
-- a row the estimating side writes. A published re-persist therefore wraps them under
-- `superseded`, a second one nests them, no scorer can re-attach them, and the map embeds
-- whatever is there. Every symptom comes from one place: validation output stored on the
-- estimating side, against charter principle 2. Decision 0016 moves it to the validation side.
--
-- What this creates, and nothing else:
--   validation.run_scores, one row per run, keyed by run_id. The key refers to
--   lab_data.estimation_run, which persist upserts (ON CONFLICT (run_id) DO UPDATE) and never
--   deletes; ON DELETE RESTRICT means a run with scores cannot disappear unnoticed. Columns:
--   the four monthly blind scores and their note, as the validator wrote them; who scored
--   the run and when; and where the values came from.
--
--   The ten published FY2024 runs' current scores, copied verbatim from
--   lab_data.estimation_run.metrics (the project lead's lead assistant, 2026-09-15: a copy of
--   the validator's existing output, computing nothing new). The migration fails unless every
--   copied value equals its source, and unless every run holding scores was copied.
--
--   Grants: the owner (postgres) writes, which is how the validator's scorer writes until the
--   validator has its own database role (0016, consequences). pgdt_estimation and
--   pgdt_platform read, from the schema's default privileges. Nobody else. The last block
--   fails if any role but the owner can write.
--
-- Not in this migration, in order after it:
--   1. the map reads the scores from this table by run_id (the next pull request; the
--      embedded JSON must not change);
--   2. the estimation scientist removes the metrics handling from persist, and the
--      validator's scorer (dt.validate.run_scores, governance/policies/layering.yaml) writes here;
--   3. the metrics keys are cleared from lab_data.estimation_run, by whoever the runbook
--      names, after a backup: that one rewrites rows in a live table (0010 §3).
--
-- The engine reads nothing here: governance/migration_engine_reads.py rehearses this file as
-- SAME, run as the role that applies it. Apply only after a fresh backup (0008 §2, 0010 §3).
--
-- Reversal:
--   DROP TABLE validation.run_scores;

CREATE TABLE IF NOT EXISTS validation.run_scores (
  run_id                  text PRIMARY KEY
                          REFERENCES lab_data.estimation_run (run_id) ON DELETE RESTRICT,
  monthly_blind_ratio_med numeric,
  monthly_blind_cv        numeric,
  monthly_blind_min       numeric,
  monthly_blind_max       numeric,
  note                    text,
  scored_by               text        NOT NULL,
  scored_at               timestamptz NOT NULL DEFAULT now(),
  source                  text        NOT NULL
);

COMMENT ON TABLE validation.run_scores IS
  'Monthly validation scores per run (decision 0016 §1, IWA-125). Written only by the validator''s scorer; the estimating side reads. Replaces lab_data.estimation_run.metrics for these keys. migrate_025.';

REVOKE ALL ON validation.run_scores FROM PUBLIC;

-- The copy. Only runs whose metrics carry the scores at the top level; a run whose scores a
-- re-persist has wrapped under `superseded` would not be copied, and the count check below
-- would stop the migration rather than lose it.
INSERT INTO validation.run_scores (run_id, monthly_blind_ratio_med, monthly_blind_cv,
                                   monthly_blind_min, monthly_blind_max, note, scored_by, source)
SELECT r.run_id,
       (r.metrics ->> 'monthly_blind_ratio_med')::numeric,
       (r.metrics ->> 'monthly_blind_cv')::numeric,
       (r.metrics ->> 'monthly_blind_min')::numeric,
       (r.metrics ->> 'monthly_blind_max')::numeric,
       r.metrics ->> 'note',
       'validator (IWA-81, dt/validate/apply_h0_registry.py)',
       'copied from estimation_run.metrics (IWA-81)'
  FROM lab_data.estimation_run r
 WHERE r.metrics ? 'monthly_blind_ratio_med'
ON CONFLICT (run_id) DO NOTHING;

DO $$
DECLARE
  holding int;
  copied  int;
  differ  text;
BEGIN
  SELECT count(*) INTO holding FROM lab_data.estimation_run
   WHERE metrics ? 'monthly_blind_ratio_med' OR metrics -> 'superseded' ? 'monthly_blind_ratio_med';
  SELECT count(*) INTO copied FROM validation.run_scores
   WHERE source = 'copied from estimation_run.metrics (IWA-81)';
  IF copied <> holding THEN
    RAISE EXCEPTION 'migrate_025: % runs hold monthly scores, % were copied', holding, copied;
  END IF;
  -- Verbatim: each copied value, as JSON, equals its source value.
  SELECT string_agg(s.run_id, ' ') INTO differ
    FROM validation.run_scores s JOIN lab_data.estimation_run r USING (run_id)
   WHERE s.source = 'copied from estimation_run.metrics (IWA-81)'
     AND (to_jsonb(s.monthly_blind_ratio_med) IS DISTINCT FROM r.metrics -> 'monthly_blind_ratio_med'
       OR to_jsonb(s.monthly_blind_cv)        IS DISTINCT FROM r.metrics -> 'monthly_blind_cv'
       OR to_jsonb(s.monthly_blind_min)       IS DISTINCT FROM r.metrics -> 'monthly_blind_min'
       OR to_jsonb(s.monthly_blind_max)       IS DISTINCT FROM r.metrics -> 'monthly_blind_max'
       OR s.note                              IS DISTINCT FROM r.metrics ->> 'note');
  IF differ IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_025: copied scores differ from their source for: %', differ;
  END IF;
END $$;

DO $$
DECLARE
  writers text;
BEGIN
  SELECT string_agg(DISTINCT a.grantee::regrole::text || ':' || a.privilege_type, ' ')
    INTO writers
    FROM pg_class c, aclexplode(c.relacl) a
   WHERE c.oid = 'validation.run_scores'::regclass AND a.grantee <> c.relowner
     AND a.privilege_type IN ('INSERT', 'UPDATE', 'DELETE', 'TRUNCATE');
  IF writers IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_025: validation.run_scores grants a write to someone other than its owner: %', writers;
  END IF;
END $$;
