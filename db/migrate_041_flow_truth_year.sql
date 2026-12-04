-- migrate_041: a year of measured flows is decided before it is estimated or compared (fail closed)
-- (the Validator's ruling of 2026-10-24, section 4; the Lead's spill-row addition)
--
-- Why. Until now nothing said which rule governs which year. validation.flow_truth_membership has a fiscal_year column, but a year with no
-- member rows looks the same whether it was decided to have no answer key or was never looked at. Contracts C1 and C33 passed on such a
-- year because they had nothing to compare it with: the checker that narrows instead of failing (CLAUDE.md). The first year that would
-- have exposed it is FY2025. So absence of a declaration now means "undecided", and an undecided year reaches neither side.
--
-- What this creates, and nothing else:
--   validation.flow_truth_year (utility, fiscal_year, rule, kind, declared_by, declared_at): one row per decided (utility, year); the rule
--   that governs it and that rule's kind (derived, explicit_list, empty). The pair (utility, rule, kind) must be a row of
--   validation.flow_truth_rule, so the kind cannot disagree with the rule (a UNIQUE (utility, rule, kind) is added to flow_truth_rule for
--   the foreign key; it is implied by the primary key and changes no row). Rows are the Validator's, written in an Operator window; a
--   loader writes none. The fiscal_year is the year the views give, so Kyushu's January-March rows that sit in the FY2023 partition
--   count in 2024, and a year that holds only such rows (a spill-only year) is a loaded year like any other.
--   public_data.flow_estimation_input redefined: the rows of any (utility, year) with no declaration are excluded (the whole year waits),
--   on top of what migrate_028 and migrate_029 already remove. Columns, order and types unchanged.
--
-- Years already decided are seeded here, from the membership that migrate_028 proved device by device (one rule per utility and year,
-- stopped if not) and from the area whose rule is `empty` (Hokkaido). A loaded year that neither seeding covers is seeded `held` (the Validator
-- cannot declare before this migration creates the table, so a stop would be a dead end): with a per-utility rule row of kind `held`, kept out
-- of the input until the Validator decides it. The years that stay must keep exactly their input row count; the years that leave (the held ones)
-- are listed in a NOTICE, and the migration stops if any FY2024 pair would leave or any pair would be gained.
--
-- Not changed here: migrate_029's closing count (it expects exactly four held devices). That migration is applied and recorded with its
-- hash, so it is left as it is; the holds a new year adds are the Validator's, and a re-run of 029 after they exist would stop on that count.
--
-- Evaluation-only vs reference. flow_truth_year names a rule and a kind per area and year and no device, so it is `reference` (the loaders
-- must read it: the flow reload refuses a year without a row). The device list stays in flow_truth_membership, which is evaluation_only.
--
-- No transaction control in this file (governance/migration_engine_reads.py can rehearse it inside a rolled-back transaction).
-- Reversal: db/rollback/041_view_before.sql (the view as migrate_029 defined it), then
--   DROP TABLE validation.flow_truth_year;
--   ALTER TABLE validation.flow_truth_rule DROP CONSTRAINT flow_truth_rule_kind_key;
--   (and, once no rule has kind 'held': the constraint flow_truth_rule_kind_check back to ('derived', 'explicit_list', 'empty'))
--   DELETE FROM metadata.table_catalog WHERE source = 'migrate_041';
--   DELETE FROM metadata.schema_migrations WHERE version = '041';

-- 0. the preconditions: the objects this builds on exist
DO $$
DECLARE
  missing text;
BEGIN
  SELECT string_agg(d.s || '.' || d.t, ', ') INTO missing FROM (VALUES
    ('validation', 'flow_truth_rule'), ('validation', 'flow_truth_membership'),
    ('public_data', 'flow_input_hold'), ('public_data', 'flow_estimation_input'), ('public_data', 'flow_measured')) d(s, t)
   WHERE to_regclass(d.s || '.' || d.t) IS NULL;
  IF missing IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_041: these relations do not exist yet (apply 028 and 029 first): %', missing;
  END IF;
END $$;

-- 1. the table
-- A fourth kind, `held` (the Validator's finding on #874): a year that rows exist for but that has no honest rule yet, for instance a year
-- of spill rows alone (the 1 April 00:00 hour of one fiscal year's load that belongs to the next). It is decided to wait: excluded from the
-- estimation input exactly like an undeclared year, replaced by the real rule later. It may keep membership rows it already has (migrate_028's spill membership is evidence; the Validator's ruling of 2026-10-25), and then it stays out of the input all the same. `empty` would say there is no answer
-- key and `derived` or `explicit_list` would need members. A held year needs a flow_truth_rule row of kind `held` (the Validator's, written
-- in an Operator window with the declaration).
ALTER TABLE validation.flow_truth_rule DROP CONSTRAINT IF EXISTS flow_truth_rule_kind_check;
ALTER TABLE validation.flow_truth_rule ADD CONSTRAINT flow_truth_rule_kind_check CHECK (kind IN ('derived', 'explicit_list', 'empty', 'held'));

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'flow_truth_rule_kind_key' AND conrelid = 'validation.flow_truth_rule'::regclass) THEN
    ALTER TABLE validation.flow_truth_rule ADD CONSTRAINT flow_truth_rule_kind_key UNIQUE (utility, rule, kind);
  END IF;
END $$;

CREATE TABLE IF NOT EXISTS validation.flow_truth_year (
  utility      text    NOT NULL,
  fiscal_year  integer NOT NULL,
  rule         text    NOT NULL,
  kind         text    NOT NULL CHECK (kind IN ('derived', 'explicit_list', 'empty', 'held')),
  declared_by  text    NOT NULL,
  declared_at  timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (utility, fiscal_year),
  FOREIGN KEY (utility, rule, kind) REFERENCES validation.flow_truth_rule (utility, rule, kind)
);
COMMENT ON TABLE validation.flow_truth_year IS
  'The (utility, fiscal_year) pairs whose answer-key rule has been decided, with the rule and its kind (derived, explicit_list, empty). A year with no row is undecided and reaches neither the estimation input nor a comparison. Names no device. fiscal_year is the year the views give. Rows are written by the Validator, never by a loader. migrate_041.';
REVOKE ALL ON validation.flow_truth_year FROM PUBLIC;

-- 2. what the input view returns now, by (utility, year): the proof that this changes no estimate
DROP TABLE IF EXISTS pg_temp._m041_before;
CREATE TEMP TABLE _m041_before AS
SELECT utility, fiscal_year, count(*) AS n FROM public_data.flow_estimation_input GROUP BY 1, 2;

-- 3. the years as the views give them, scanned once (spill rows count in the year they belong to)
DROP TABLE IF EXISTS pg_temp._m041_loaded;
CREATE TEMP TABLE _m041_loaded AS
SELECT DISTINCT utility,
       CASE WHEN utility = 'KYUSHU'
                 AND source_file IN ('jisseki_local00_line_2024_09.csv', 'jisseki_local00_tr_2024_09.csv')
                 AND ts >= '2024-01-01 00:00:00+09' AND ts < '2024-03-01 00:00:00+09' THEN 2024
            ELSE fiscal_year END AS fiscal_year
  FROM public_data.flow_measured;

-- 4. seed the years the earlier migrations decided
DO $$
DECLARE
  split text;
BEGIN
  SELECT string_agg(utility || ' ' || fiscal_year, ', ') INTO split FROM (
    SELECT utility, fiscal_year FROM validation.flow_truth_membership GROUP BY 1, 2 HAVING count(DISTINCT rule) > 1) s;
  IF split IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_041: these years have members under more than one rule, the Validator declares them: %', split;
  END IF;
END $$;

INSERT INTO validation.flow_truth_year (utility, fiscal_year, rule, kind, declared_by)
SELECT m.utility, m.fiscal_year, min(m.rule), min(r.kind), 'migrate_041: seeded from the membership migrate_028 proved'
  FROM validation.flow_truth_membership m
  JOIN validation.flow_truth_rule r ON r.utility = m.utility AND r.rule = m.rule
 WHERE m.fiscal_year = 2024 OR (m.utility = 'TEPCO' AND m.fiscal_year = 2023)
 GROUP BY m.utility, m.fiscal_year
ON CONFLICT DO NOTHING;

INSERT INTO validation.flow_truth_year (utility, fiscal_year, rule, kind, declared_by)
SELECT l.utility, l.fiscal_year, r.rule, r.kind, 'migrate_041: the area''s rule is empty (migrate_028)'
  FROM _m041_loaded l
  JOIN validation.flow_truth_rule r ON r.utility = l.utility AND r.kind = 'empty'
 WHERE l.fiscal_year = 2024
   AND NOT EXISTS (SELECT 1 FROM validation.flow_truth_membership m WHERE m.utility = l.utility AND m.fiscal_year = l.fiscal_year)
ON CONFLICT DO NOTHING;

-- 4b. every loaded year nothing above seeded is HELD, not refused: closed by construction (the Lead's mechanism, the Validator's ruling of
-- 2026-10-25). The only years this migration decides are every (utility, 2024) that migrate_028 proved, Hokkaido 2024 from its empty rule, and TEPCO
-- 2023 (the rescued year whose rule C33 already proves). Every other loaded year, spill-only years and years that carry migrate_028 spill
-- membership (CHUGOKU 2025, TOHOKU 2025) included, is held, whatever membership it has; the Validator opens years afterwards, by a recorded script,
-- after the reconciliation. All of it is keyed on the year the VIEW gives (Kyushu's January-March rows in the FY2023 partition are 2024 here, as in
-- _m041_loaded and in the input view), never on the physical partition year: holding 'Kyushu 2023' would otherwise drop FY2024 rows.
-- This is the Lead's trap, and the rehearsal shows Kyushu 2024 unchanged.
-- The Validator cannot declare before this migration creates the table, so a
-- stop here would be a dead end (the Validator's finding on #874). A held year is kept out of the estimation input like an undeclared one,
-- replaced by the real rule when the Validator decides it. A held year may carry membership rows (evidence, kept); it stays out of the input all the
-- same. The held rule row is per utility.
INSERT INTO validation.flow_truth_rule (utility, rule, rule_version, kind, description)
SELECT DISTINCT l.utility, lower(l.utility) || '_held', 1, 'held',
       'Years of this area that migrate_041 did not decide: held, kept out of the estimation input, until the Validator opens them. migrate_041.'
  FROM _m041_loaded l
 WHERE NOT EXISTS (SELECT 1 FROM validation.flow_truth_year y WHERE y.utility = l.utility AND y.fiscal_year = l.fiscal_year)
ON CONFLICT (utility, rule) DO NOTHING;

INSERT INTO validation.flow_truth_year (utility, fiscal_year, rule, kind, declared_by)
SELECT l.utility, l.fiscal_year, lower(l.utility) || '_held', 'held', 'migrate_041: not one of the years the Validator has decided; held until the Validator opens it'
  FROM _m041_loaded l
 WHERE NOT EXISTS (SELECT 1 FROM validation.flow_truth_year y WHERE y.utility = l.utility AND y.fiscal_year = l.fiscal_year)
ON CONFLICT DO NOTHING;

-- 5. the checks that come before anything is switched
DO $$
DECLARE
  undecided text;
  empty_with_members text;
  opened text;
BEGIN
  SELECT string_agg(l.utility || ' ' || l.fiscal_year, ', ' ORDER BY l.utility, l.fiscal_year) INTO undecided
    FROM _m041_loaded l
   WHERE NOT EXISTS (SELECT 1 FROM validation.flow_truth_year y WHERE y.utility = l.utility AND y.fiscal_year = l.fiscal_year);
  IF undecided IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_041: these loaded years are still without a declaration after seeding (should not happen): %', undecided;
  END IF;
  SELECT string_agg(y.utility || ' ' || y.fiscal_year, ', ') INTO empty_with_members
    FROM validation.flow_truth_year y
   WHERE y.kind = 'empty' AND EXISTS (SELECT 1 FROM validation.flow_truth_membership m WHERE m.utility = y.utility AND m.fiscal_year = y.fiscal_year);
  IF empty_with_members IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_041: years declared empty that have members: %', empty_with_members;
  END IF;
  SELECT string_agg(y.utility || ' ' || y.fiscal_year, ', ') INTO opened
    FROM validation.flow_truth_year y
   WHERE y.declared_by LIKE 'migrate_041:%' AND y.kind <> 'held' AND NOT (y.fiscal_year = 2024 OR (y.utility = 'TEPCO' AND y.fiscal_year = 2023));
  IF opened IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_041 decided years it may not (only every 2024 and TEPCO 2023 are seeded decided): %', opened;
  END IF;
END $$;

-- 6. the catalog
INSERT INTO metadata.table_catalog (schema_name, table_name, description, source, sensitivity, owner, usage)
VALUES ('validation', 'flow_truth_year',
        'The (utility, fiscal_year) pairs whose answer-key rule has been decided, with the rule and its kind. A year with no row is undecided and is kept out of the estimation input. Names no device.',
        'migrate_041', 'lab', 'platform', 'reference')
ON CONFLICT (schema_name, table_name) DO NOTHING;

-- 7. the view: the 029 definition, plus the year must be decided
CREATE OR REPLACE VIEW public_data.flow_estimation_input AS
 SELECT f.utility, f.fiscal_year, f.equipment_type, f.equipment_id, f.ts, f.flow_mw, f.equipment_no,
        f.equipment_name, f.voltage_kv, f.voltage_kv_sec, f.flow_positive_dir, f.scope, f.source_file,
        f.publication_tag, f.source_sha256, f.load_batch_id, f.ingested_at,
        false AS is_lt_truth
   FROM (SELECT utility,
                CASE WHEN utility = 'KYUSHU'::text
                          AND source_file = ANY (ARRAY['jisseki_local00_line_2024_09.csv'::text, 'jisseki_local00_tr_2024_09.csv'::text])
                          AND ts >= '2024-01-01 00:00:00+09'::timestamp with time zone
                          AND ts <  '2024-03-01 00:00:00+09'::timestamp with time zone THEN 2024
                     ELSE fiscal_year END AS fiscal_year,
                equipment_type, equipment_id,
                CASE WHEN utility = 'KYUSHU'::text
                          AND source_file = ANY (ARRAY['jisseki_local00_line_2024_09.csv'::text, 'jisseki_local00_tr_2024_09.csv'::text])
                          AND ts >= '2024-01-01 00:00:00+09'::timestamp with time zone
                          AND ts <  '2024-03-01 00:00:00+09'::timestamp with time zone THEN ts + '1 year'::interval
                     ELSE ts END AS ts,
                flow_mw, equipment_no, equipment_name, voltage_kv, voltage_kv_sec, flow_positive_dir, scope,
                source_file, publication_tag, source_sha256, load_batch_id, ingested_at
           FROM public_data.flow_measured) f
  WHERE NOT EXISTS (SELECT 1 FROM validation.flow_truth_membership m
                     WHERE m.utility = f.utility AND m.fiscal_year = f.fiscal_year AND m.equipment_id = f.equipment_id)
    AND NOT EXISTS (SELECT 1 FROM public_data.flow_input_hold h
                     WHERE h.utility = f.utility AND h.fiscal_year = f.fiscal_year AND h.equipment_id = f.equipment_id)
    AND EXISTS (SELECT 1 FROM validation.flow_truth_year y
                 WHERE y.utility = f.utility AND y.fiscal_year = f.fiscal_year AND y.kind <> 'held');

-- 8. the closing assertions: the years that stay do not move, the years that leave are the held ones and are listed, FY2024 never leaves
DO $$
DECLARE
  moved bigint;
  gone text;
  leak bigint;
BEGIN
  -- the pairs that stay (declared and not held): the same row count as before, in both directions
  SELECT count(*) INTO moved FROM (
    SELECT b.utility, b.fiscal_year, b.n FROM _m041_before b
     WHERE NOT EXISTS (SELECT 1 FROM validation.flow_truth_year y WHERE y.utility = b.utility AND y.fiscal_year = b.fiscal_year AND y.kind = 'held')
    EXCEPT
    SELECT utility, fiscal_year, count(*) FROM public_data.flow_estimation_input GROUP BY 1, 2) a;
  IF moved <> 0 THEN
    RAISE EXCEPTION 'migrate_041: the estimation input changed for % (utility, year) pairs that stay; this migration must change no estimate', moved;
  END IF;
  SELECT count(*) INTO moved FROM (
    SELECT utility, fiscal_year, count(*) FROM public_data.flow_estimation_input GROUP BY 1, 2
    EXCEPT
    SELECT utility, fiscal_year, n FROM _m041_before) b;
  IF moved <> 0 THEN
    RAISE EXCEPTION 'migrate_041: the estimation input gained rows for % (utility, year) pairs', moved;
  END IF;
  -- the pairs that leave are exactly those held by this migration (a pair of a declared year cannot leave); they are listed, and FY2024 never leaves
  SELECT string_agg(b.utility || ' ' || b.fiscal_year || ' (' || b.n || ' rows)', ', ' ORDER BY b.utility, b.fiscal_year) INTO gone
    FROM _m041_before b
   WHERE EXISTS (SELECT 1 FROM validation.flow_truth_year y WHERE y.utility = b.utility AND y.fiscal_year = b.fiscal_year AND y.kind = 'held');
  IF gone IS NOT NULL THEN
    RAISE NOTICE 'migrate_041: these years leave the estimation input because they are held: %', gone;
  END IF;
  SELECT count(*) INTO moved FROM _m041_before b
   WHERE (b.fiscal_year = 2024 OR (b.utility = 'TEPCO' AND b.fiscal_year = 2023))
     AND EXISTS (SELECT 1 FROM validation.flow_truth_year y WHERE y.utility = b.utility AND y.fiscal_year = b.fiscal_year AND y.kind = 'held');
  IF moved <> 0 THEN
    RAISE EXCEPTION 'migrate_041: % FY2024 or TEPCO 2023 (utility, year) pairs would leave the estimation input; those must not move', moved;
  END IF;
  SELECT count(*) INTO leak FROM (SELECT DISTINCT utility, fiscal_year FROM public_data.flow_estimation_input) i
   WHERE NOT EXISTS (SELECT 1 FROM validation.flow_truth_year y WHERE y.utility = i.utility AND y.fiscal_year = i.fiscal_year AND y.kind <> 'held');
  IF leak <> 0 THEN
    RAISE EXCEPTION 'migrate_041: % undecided or held (utility, year) pairs reach the estimation input', leak;
  END IF;
END $$;
