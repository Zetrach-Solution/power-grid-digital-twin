-- migrate_019: every run records its code, data and model version (IWA-75, 2026-09-11)
--
-- Why. The project lead ruled on 2026-09-11 that estimation experiments are managed
-- on three versions (code, data, model), each traceable from a published number.
-- lab_data.estimation_run cannot carry that alone. Persist writes it with
-- ON CONFLICT (run_id) DO UPDATE, so a run id is a slot whose history each re-run
-- overwrites, and nothing records which data a run read. That is the PLOAD_SCALE
-- failure mode again: a fact the result depends on, recorded nowhere anyone checks.
--
-- Shape (option A on IWA-75). run_id stays the published slot, and history goes
-- into an append-only log beside it:
--   run_registration  one row per registration of a run: code, model, data digest
--   run_input         one row per input of a registration, with its digest
--   champion          each area's current champion; only an explicit promote writes
-- dt/registry/runs.py is the only writer. Append-only is enforced by triggers, not
-- by convention: UPDATE, DELETE and TRUNCATE are refused on the two logs, and on
-- champion the one permitted update is retiring the current row. A superuser can
-- still disable a trigger; that is an act, not an accident.
--
-- Independent of migrate_018 (PR #9): no object is shared. If the roles of 018
-- exist, the estimation role may append registrations for its own runs (it can
-- write nothing else in lab_data), and both roles may read the three tables.
--
-- Reversal (drops the history this records; dump the three tables first):
--   DROP TABLE lab_data.champion, lab_data.run_input, lab_data.run_registration;
--   DROP FUNCTION lab_data.refuse_rewrite(), lab_data.champion_retire_only();

CREATE TABLE IF NOT EXISTS lab_data.run_registration (
  reg_id            bigserial   PRIMARY KEY,
  run_id            text        NOT NULL,
  utility           text,
  registered_at     timestamptz NOT NULL DEFAULT now(),
  registered_by     text        NOT NULL DEFAULT current_user,
  -- code
  code_commit       text,
  code_in_repo      boolean     NOT NULL,
  code_dirty        boolean     NOT NULL,
  code_diff_sha256  text,
  -- model
  model_version     text        NOT NULL,
  model_sha256      text        NOT NULL,
  params_sha256     text        NOT NULL,
  params            jsonb       NOT NULL,
  parent_run_id     text,
  parent_reg_id     bigint      REFERENCES lab_data.run_registration (reg_id),
  -- data
  data_digest       text        NOT NULL,
  input_change      text,
  derived           jsonb       NOT NULL DEFAULT '{}'::jsonb,
  -- a dirty tree is registered only with its diff recorded
  CHECK (code_dirty = (code_diff_sha256 IS NOT NULL))
);
COMMENT ON TABLE lab_data.run_registration IS
  'One append-only row per registration of a run: code, model and data versions (IWA-75, migrate_019). estimation_run.run_id is the published slot; this is its history.';
COMMENT ON COLUMN lab_data.run_registration.input_change IS
  'Reason given when the inputs differed from the previous registration or the parent and the run was registered anyway. NULL when nothing changed.';
CREATE INDEX IF NOT EXISTS run_registration_run_idx
  ON lab_data.run_registration (run_id, reg_id DESC);

CREATE TABLE IF NOT EXISTS lab_data.run_input (
  reg_id     bigint NOT NULL REFERENCES lab_data.run_registration (reg_id),
  kind       text   NOT NULL CHECK (kind IN ('file', 'table', 'manifest', 'model')),
  name       text   NOT NULL,
  digest     text,              -- '<algorithm>:<hex>'; NULL when the input was absent
  rows       bigint,
  latest     text,
  source_id  text,              -- the latest recorded load of this table, where one exists
  loaded_at  timestamptz,
  PRIMARY KEY (reg_id, kind, name)
);
COMMENT ON TABLE lab_data.run_input IS
  'One append-only row per input of a run registration, with its content digest (IWA-75, migrate_019).';

CREATE TABLE IF NOT EXISTS lab_data.champion (
  utility       text        NOT NULL,
  run_id        text        NOT NULL,
  reg_id        bigint      NOT NULL REFERENCES lab_data.run_registration (reg_id),
  promoted_at   timestamptz NOT NULL DEFAULT now(),
  promoted_by   text        NOT NULL DEFAULT current_user,
  reason        text        NOT NULL,
  decision_ref  text,
  retired_at    timestamptz
);
COMMENT ON TABLE lab_data.champion IS
  'Each area''s champion run; experiments name it as their parent. Written only by dt.registry.runs.promote (IWA-75, migrate_019).';
CREATE UNIQUE INDEX IF NOT EXISTS champion_one_current
  ON lab_data.champion (utility) WHERE retired_at IS NULL;

-- ── append-only, enforced ────────────────────────────────────────────────────
CREATE OR REPLACE FUNCTION lab_data.refuse_rewrite() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION '% is append-only (migrate_019): % refused', TG_TABLE_NAME, TG_OP;
END $$;

CREATE OR REPLACE TRIGGER run_registration_append_only
  BEFORE UPDATE OR DELETE ON lab_data.run_registration
  FOR EACH ROW EXECUTE FUNCTION lab_data.refuse_rewrite();
CREATE OR REPLACE TRIGGER run_registration_no_truncate
  BEFORE TRUNCATE ON lab_data.run_registration
  FOR EACH STATEMENT EXECUTE FUNCTION lab_data.refuse_rewrite();
CREATE OR REPLACE TRIGGER run_input_append_only
  BEFORE UPDATE OR DELETE ON lab_data.run_input
  FOR EACH ROW EXECUTE FUNCTION lab_data.refuse_rewrite();
CREATE OR REPLACE TRIGGER run_input_no_truncate
  BEFORE TRUNCATE ON lab_data.run_input
  FOR EACH STATEMENT EXECUTE FUNCTION lab_data.refuse_rewrite();

CREATE OR REPLACE FUNCTION lab_data.champion_retire_only() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'UPDATE' AND OLD.retired_at IS NULL AND NEW.retired_at IS NOT NULL
     AND (NEW.utility, NEW.run_id, NEW.reg_id, NEW.promoted_at, NEW.promoted_by, NEW.reason, NEW.decision_ref)
         IS NOT DISTINCT FROM
         (OLD.utility, OLD.run_id, OLD.reg_id, OLD.promoted_at, OLD.promoted_by, OLD.reason, OLD.decision_ref)
  THEN
    RETURN NEW;
  END IF;
  RAISE EXCEPTION 'champion: only retiring the current row is allowed (migrate_019): % refused', TG_OP;
END $$;

CREATE OR REPLACE TRIGGER champion_retire_only
  BEFORE UPDATE OR DELETE ON lab_data.champion
  FOR EACH ROW EXECUTE FUNCTION lab_data.champion_retire_only();
CREATE OR REPLACE TRIGGER champion_no_truncate
  BEFORE TRUNCATE ON lab_data.champion
  FOR EACH STATEMENT EXECUTE FUNCTION lab_data.refuse_rewrite();

-- ── the roles of migrate_018, where they exist ───────────────────────────────
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'pgdt_estimation') THEN
    GRANT SELECT, INSERT ON lab_data.run_registration, lab_data.run_input TO pgdt_estimation;
    GRANT SELECT ON lab_data.champion TO pgdt_estimation;
    GRANT USAGE ON SEQUENCE lab_data.run_registration_reg_id_seq TO pgdt_estimation;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'pgdt_platform') THEN
    GRANT SELECT ON lab_data.run_registration, lab_data.run_input, lab_data.champion TO pgdt_platform;
  END IF;
END $$;
