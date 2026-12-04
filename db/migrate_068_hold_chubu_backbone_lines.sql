-- migrate_068: ten Chubu 275 kV backbone lines held out of the estimation input until someone has classified them (fail closed, migrate_029's default)
-- (2026-11-28)
--
-- Why. The Chubu reload of 2026-10-13 (load batch 46, #129) brought 109 backbone line devices into public_data.flow_measured (`chubu_kikan_line`,
-- 88 at 275 kV and 21 at 500 kV, all from rule_79.xlsm). Both readers of the line flows, the engine's residual (dt/engine/estimate/v6_5/engine.py,
-- residuals()) and the blend's (dt/validate/stage2_monthly_blend.py, residuals()), read them from public_data.flow_estimation_input and key each end of
-- a line by its bare name (flow_positive_dir split at the arrow, then norm2 or norm2_blend). A backbone line whose end has the bare name of a
-- distribution substation therefore books a 275 kV flow on that substation: the Validator found the blend's Chubu residual moved on four keys
-- (one key new, three changed; one mean residual from 297.4 MW without the backbone lines to 87.2 MW with them, at a level of 14.9 MW) and Chubu's
-- monthly blind check off its golden values, and dropping the
-- backbone lines restored them exactly (214 stations, 0.977, 0.127). migrate_029 held the four 275/33 kV backbone transformers of the same reload for
-- the same reason (same bare name as a distribution substation; undecided) and left the lines in because "the engine reads transformers nowhere (its
-- residual uses lines only)": the lines are exactly the path that reason names. This file applies migrate_029's own default to them.
--
-- Which lines. Those with an end whose bare name, under either reader's key function, is a key of a distribution substation in the readers' own sense:
-- a Chubu row of canonical.haihen_roster with a capacity that passes roster_levels() (no secondary at 66 kV or above, at most 150 MW, not a switching
-- or intermediate station, and a distribution winding where the secondary is 22 or 33 kV). That is 10 of the 109, all at 275 kV, 8,759 hours each,
-- 87,590 rows of the estimation input, over six distribution keys: the three of migrate_029 (register CB_NG-1030, CB_NG-1036, CB_NG-1042) and three
-- more (CB_OK-6009, CB_SZ-2031, and the roster's national_id 40249). The other 99 stay in: 63 have ends only at backbone substations whose roster rows
-- the readers drop (a secondary of 77 kV or above, or 33 kV with no distribution winding) and 36 no end the residual keys to any roster row, so neither
-- reader can join their residual to a distribution substation and there is nothing to decide. The readers use a residual only on keys of roster_levels() (obs and
-- the z1 gate), so holding the ten gives each reader the same residual on every key it uses as holding all 109: the blend's Chubu check returns to its
-- golden values (the Validator's counterfactual, and the read-only comparison in the pull request).
--
-- Identity. An equipment id is deterministic (sheet name and column), so a later reload that renumbered the columns would make an id name another line.
-- Before it writes anything, the file checks every id against the line it was decided on: one name and direction on all its measured rows, whose md5
-- (of equipment_name || '|' || flow_positive_dir) is pinned below, at 275 kV, from rule_79.xlsm. Any mismatch, or an id that matches no measured row,
-- stops the file. The sheet name is written with Unicode escapes (U&'...'), as migrate_046 does, so this file carries no CJK character.
--
-- What it writes, and nothing else: ten rows of public_data.flow_input_hold (migrate_029), decided_by 'default: fail closed, pending the project lead',
-- one reason per row; one canonical.correction_log line. The view public_data.flow_estimation_input (migrate_041) already removes every held device, so
-- it is not redefined. The catalogue row of the table (migrate_029) still says what it is and is unchanged. A hold is not an answer key: none of the ten
-- is a member of validation.flow_truth_membership, and the membership does not change.
--
-- What moves. The estimation input loses 87,590 Chubu rows, so the engine's next Chubu run books no backbone flow on the six keys (a rehearsal with
-- governance/migration_engine_reads.py is expected to report the Chubu line query moved, and nothing else); the input fingerprint
-- (dt/registry/fingerprint.py, row count) records it. The dbt model input_coverage counts the input: a manual run of the DAG pgdt_dbt rebuilds it (a
-- change of the hold is not a flow load, so the scheduled run does not see it; dt/ingest/coverage_refresh.py). No published figure moves until the
-- estimate is persisted again.
--
-- Release. A hold ends by a project-lead ruling, in a migration that moves each device into its decided class and deletes its hold row together
-- (docs/runbook/db_write_window.md, "Appendix: releasing a hold"). Deleting a row alone puts the line back in the input.
--
-- Refuses to run on any server but pgdt-db (the same pin as 030 to 067). Needs 029 (the table) and 041 (the view that applies it). Idempotent: the
-- rows ON CONFLICT DO NOTHING, the correction_log line once; a second run checks and asserts again.
-- Ends with assertions: the ten held with this file's decider and a reason, none a member of the truth membership, none of their rows in the estimation
-- input, every hold matching a measured row (contract C34), and the correction_log line.
--
-- No transaction control in this file, so governance/migration_engine_reads.py can rehearse it inside a rolled-back transaction, and db/apply_migrations.py
-- runs it in one transaction with its ledger row (db/migration_txn.py).
-- Reversal: db/rollback/068_hold_chubu_backbone_lines_before.sql (the ten rows go, a correction_log line, the ledger row): it puts the ten lines back in
--           the estimation input, so it is a release without a ruling and runs only under the project lead's GO.

-- 0. the refusal: only the development server
DO $$
DECLARE
  got text;
BEGIN
  SELECT system_identifier::text INTO got FROM pg_control_system();
  IF got IS DISTINCT FROM '7652183840304943142' THEN
    RAISE EXCEPTION 'migrate_068 refuses to run: this server''s system_identifier is % and pgdt-db''s is 7652183840304943142.', got;
  END IF;
END $$;

-- 1. the preconditions: the hold table (029) and an input view that applies it (029, 041)
DO $$
BEGIN
  IF to_regclass('public_data.flow_input_hold') IS NULL THEN
    RAISE EXCEPTION 'migrate_068: public_data.flow_input_hold does not exist (apply migrate_029 first)';
  END IF;
  IF to_regclass('public_data.flow_estimation_input') IS NULL
     OR NOT EXISTS (SELECT 1 FROM pg_rewrite w JOIN pg_depend d ON d.objid = w.oid AND d.classid = 'pg_rewrite'::regclass
                     WHERE w.ev_class = to_regclass('public_data.flow_estimation_input')
                       AND d.refclassid = 'pg_class'::regclass AND d.refobjid = to_regclass('public_data.flow_input_hold')) THEN
    RAISE EXCEPTION 'migrate_068: public_data.flow_estimation_input does not read public_data.flow_input_hold, so a hold would remove nothing (apply migrate_029 and migrate_041 first)';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM metadata.schema_migrations WHERE version = '041') THEN
    RAISE EXCEPTION 'migrate_068: migrate_041 is not in the ledger';
  END IF;
END $$;

-- 2. the ten lines: the column of rule_79.xlsm, the md5 of the line it was decided on, and the distribution substation its end shares a bare name with
CREATE TEMP TABLE migrate_068_ids AS
SELECT v.n, 'chubu_kikan_line#275kV' || U&'\4EE5\4E0A\9001\96FB\7DDA\516C\8868\7528' || '#' || v.n AS equipment_id, v.pin, v.station
  FROM (VALUES
    ( 36, '5d5c2800af1d99921de9d641ec2cf18d', 'register CB_NG-1030 (roster national_id 40465)'),
    ( 64, '3d09774ac5dee6c5cecb5f207f7ab503', 'register CB_NG-1042 (roster national_id 40475)'),
    ( 65, '6aa41ad32596f7bd6e3685648be94453', 'register CB_NG-1042 (roster national_id 40475)'),
    ( 66, 'db0a38f41bb5cc2aeaf85e7c5f9e764d', 'register CB_NG-1036 (roster national_id 40470)'),
    ( 67, 'e3e237fc42c98c487ba564005db0a327', 'register CB_NG-1036 (roster national_id 40470)'),
    ( 74, 'b8c348ec9561d1a5588bdfb151aa9b03', 'register CB_OK-6009 (roster national_id 40846)'),
    ( 92, 'e0b3ffd81d9fc8e18965b55e242f6ac4', 'register CB_SZ-2031 (roster national_id 40014)'),
    ( 95, '6d0d3b1ed28721e9a354018e99e70ad1', 'register CB_NG-1030 (roster national_id 40465)'),
    (106, '35ecc00a8daa845e23dcd86e909f5a5b', 'roster national_id 40249'),
    (109, '756e3440c5663e8edc570470ba518ba1', 'roster national_id 40249')) v(n, pin, station);

-- 3. the identity check, before anything is written: every id matches measured rows, and they are the line it was decided on
DO $$
DECLARE
  bad text;
BEGIN
  IF (SELECT count(DISTINCT equipment_id) FROM migrate_068_ids) <> 10 THEN
    RAISE EXCEPTION 'migrate_068: % lines listed, expected 10', (SELECT count(DISTINCT equipment_id) FROM migrate_068_ids);
  END IF;
  SELECT string_agg(x.n || ' (' || x.why || ')', ', ' ORDER BY x.n) INTO bad
    FROM (SELECT i.n,
                 CASE WHEN f.equipment_id IS NULL THEN 'matches no measured row'
                      WHEN f.names <> 1 THEN 'more than one name or direction'
                      WHEN f.pin IS DISTINCT FROM i.pin THEN 'another line: its name and direction are not the pinned ones'
                      WHEN NOT f.as_decided THEN 'not a 275 kV line from rule_79.xlsm'
                 END AS why
            FROM migrate_068_ids i
            LEFT JOIN (SELECT m.equipment_id,
                              count(DISTINCT (m.equipment_name, m.flow_positive_dir)) AS names,
                              min(md5(m.equipment_name || '|' || m.flow_positive_dir)) AS pin,
                              coalesce(bool_and(m.equipment_type = 'line' AND m.voltage_kv = 275 AND m.source_file = 'rule_79.xlsm'), false) AS as_decided
                         FROM public_data.flow_measured m
                        WHERE m.utility = 'CHUBU' AND m.fiscal_year = 2024 AND m.equipment_id IN (SELECT equipment_id FROM migrate_068_ids)
                        GROUP BY m.equipment_id) f USING (equipment_id)) x
   WHERE x.why IS NOT NULL;
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_068: held ids that do not name the line they were decided on (nothing was written; columns of rule_79.xlsm): %', bad;
  END IF;
END $$;

-- 4. the holds
INSERT INTO public_data.flow_input_hold (utility, fiscal_year, equipment_id, reason, decided_by)
SELECT 'CHUBU', 2024, i.equipment_id,
       '275 kV Chubu backbone line, column ' || i.n || ' of rule_79.xlsm: an end has the bare name of the distribution substation ' || i.station
         || ', and the residual keys a line end by bare name, so it would book this backbone flow there; undecided',
       'default: fail closed, pending the project lead'
  FROM migrate_068_ids i
ON CONFLICT DO NOTHING;

INSERT INTO canonical.correction_log (actor, target, action, reason)
SELECT 'migrate_068', 'public_data.flow_input_hold',
       'held ten 275 kV Chubu backbone lines (columns 36, 64, 65, 66, 67, 74, 92, 95, 106 and 109 of rule_79.xlsm, load batch 46) out of the estimation input',
       'an end of each has the bare name of a distribution substation, and the residual keys line ends by bare name; migrate_029''s default: fail closed, pending the project lead'
 WHERE NOT EXISTS (SELECT 1 FROM canonical.correction_log WHERE actor = 'migrate_068' AND target = 'public_data.flow_input_hold');

-- 5. the closing assertions
DO $$
DECLARE
  n bigint;
BEGIN
  SELECT count(*) INTO n FROM migrate_068_ids i JOIN public_data.flow_input_hold h
      ON h.utility = 'CHUBU' AND h.fiscal_year = 2024 AND h.equipment_id = i.equipment_id
   WHERE h.decided_by = 'default: fail closed, pending the project lead' AND h.reason ~ '\S';
  IF n <> 10 THEN
    RAISE EXCEPTION 'migrate_068: % of the ten lines are held with a reason and this file''s decider, expected 10', n;
  END IF;
  -- a held device is not an answer key: it must not be in the membership
  SELECT count(*) INTO n FROM migrate_068_ids i JOIN validation.flow_truth_membership m
      ON m.utility = 'CHUBU' AND m.fiscal_year = 2024 AND m.equipment_id = i.equipment_id;
  IF n <> 0 THEN
    RAISE EXCEPTION 'migrate_068: % of the ten lines are members of the truth membership; a hold is not an answer key', n;
  END IF;
  -- and none of their rows reaches the estimation input
  SELECT count(*) INTO n FROM public_data.flow_estimation_input e
   WHERE e.utility = 'CHUBU' AND e.fiscal_year = 2024 AND e.equipment_type = 'line'
     AND e.equipment_id IN (SELECT equipment_id FROM migrate_068_ids);
  IF n <> 0 THEN
    RAISE EXCEPTION 'migrate_068: % rows of the held lines reach the estimation input', n;
  END IF;
  -- every hold names something that exists (contract C34): a hold that matches nothing would pass silently
  SELECT count(*) INTO n FROM public_data.flow_input_hold h
   WHERE NOT EXISTS (SELECT 1 FROM public_data.flow_measured f
                      WHERE f.utility = h.utility AND f.fiscal_year = h.fiscal_year AND f.equipment_id = h.equipment_id);
  IF n <> 0 THEN
    RAISE EXCEPTION 'migrate_068: % holds match no measured row', n;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM canonical.correction_log WHERE actor = 'migrate_068' AND target = 'public_data.flow_input_hold') THEN
    RAISE EXCEPTION 'migrate_068: canonical.correction_log has no line for migrate_068';
  END IF;
END $$;

DROP TABLE pg_temp.migrate_068_ids;      -- the list of step 2 (no ON COMMIT clause: a rehearsal reads COMMIT as transaction control)
