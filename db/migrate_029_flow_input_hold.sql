-- migrate_029: devices held out of the estimation input until someone has classified them
-- (IWA-W1, the Reviewer's reading of #153; fail closed)
--
-- Why. The write window reloads Chubu with its backbone file (rule_80: 62 transformers at 275/500 kV
-- substations). Four of them have a 33 kV winding and the same bare names as distribution
-- substations in the roster: 南武平町, 下広井, 金山 and 牛島町 (275/33 kV, equipment ids  cjk-ok: data
-- chubu_kikan_tr#275kV以上バンク公表用#24 to #27). The substation master files the 275 kV nodes  cjk-ok: data
-- as `intermediate` (or `substation`), and the same-named haihen rows are different facilities
-- (7 kV, 38-49 MVA). Whether any of the four is a distribution substation with an answer key has not been
-- decided, and a device that is unmarked and unclassified would sit in the estimation input. Until it
-- is decided, they are held out: this strengthens the firewall and changes no answer key (a held device
-- is NOT a member of the truth membership, which stays exactly as migrate_028 proved it).
--
-- What this creates, and nothing else:
--   public_data.flow_input_hold (utility, fiscal_year, equipment_id, reason, decided_by, held_at): the
--   devices the estimating side must not read, with why. It names no answer key, so it is `reference`
--   and the estimating side may read it. The four rows above; ids are deterministic (sheet name and
--   column), so they can be held before the reload that brings the rows in.
--   public_data.flow_estimation_input redefined: the members removed (as in migrate_028) and, now, the
--   held devices removed. Columns, order and types unchanged.
--
-- Rows are released from the hold by deleting them, by the project lead's ruling, in a migration that
-- says why. The engine reads transformers nowhere (its residual uses lines only), so the hold changes
-- no estimate today; it keeps the question open without an unmarked device in the input.
--
-- **Apply after the Chubu reload**, not before: a hold on an id that matches no measured row would
-- pass silently, and a checker that quietly examines nothing is the incident CLAUDE.md records. The
-- migration stops, before it switches anything, unless every held id exists in public_data.flow_measured,
-- and C34 asserts the same from then on. Re-run it after the reload (it is idempotent).
--
-- No transaction control (migration_engine_reads can rehearse it).
-- Reversal: db/rollback/029_view_before.sql, then DROP TABLE public_data.flow_input_hold; DELETE FROM
-- metadata.table_catalog WHERE source = 'migrate_029'; DELETE FROM metadata.schema_migrations WHERE version = '029'.

CREATE TABLE IF NOT EXISTS public_data.flow_input_hold (
  utility       text    NOT NULL,
  fiscal_year   integer NOT NULL,
  equipment_id  text    NOT NULL,
  reason        text    NOT NULL,
  decided_by    text    NOT NULL,
  held_at       timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (utility, fiscal_year, equipment_id)
);
COMMENT ON TABLE public_data.flow_input_hold IS
  'Measured devices the estimating side must not read until someone has classified them (fail closed). Not an answer key: a held device is not a member of validation.flow_truth_membership. fiscal_year is the year the views give. migrate_029.';
REVOKE ALL ON public_data.flow_input_hold FROM PUBLIC;

-- cjk-ok-begin: data
INSERT INTO public_data.flow_input_hold (utility, fiscal_year, equipment_id, reason, decided_by) VALUES
  ('CHUBU', 2024, 'chubu_kikan_tr#275kV以上バンク公表用#24', '南武平町 275/33 kV backbone transformer: same bare name as a distribution substation (CB_NG-1036); undecided', 'default: fail closed, pending the project lead'),
  ('CHUBU', 2024, 'chubu_kikan_tr#275kV以上バンク公表用#25', '下広井 275/33 kV backbone transformer: undecided (no distribution substation of that name in the roster)', 'default: fail closed, pending the project lead'),
  ('CHUBU', 2024, 'chubu_kikan_tr#275kV以上バンク公表用#26', '金山 275/33 kV backbone transformer: same bare name as a distribution substation (CB_NG-1042); undecided', 'default: fail closed, pending the project lead'),
  ('CHUBU', 2024, 'chubu_kikan_tr#275kV以上バンク公表用#27', '牛島町 275/33 kV backbone transformer: same bare name as a distribution substation (CB_NG-1030); undecided', 'default: fail closed, pending the project lead')
ON CONFLICT DO NOTHING;
-- cjk-ok-end

DO $$
DECLARE
  dangling text;
BEGIN
  SELECT string_agg(h.equipment_id, ' ') INTO dangling FROM public_data.flow_input_hold h
   WHERE NOT EXISTS (SELECT 1 FROM public_data.flow_measured f
                      WHERE f.utility = h.utility AND f.fiscal_year = h.fiscal_year AND f.equipment_id = h.equipment_id);
  IF dangling IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_029: held ids that match no measured row (apply this after the Chubu reload; a hold that matches nothing would pass silently): %', dangling;
  END IF;
END $$;

INSERT INTO metadata.table_catalog (schema_name, table_name, description, source, sensitivity, owner, usage)
VALUES ('public_data', 'flow_input_hold', '推計入力から外す機器の保留表(分類が決まるまで・安全側)。答案ではない', 'migrate_029', 'public', 'platform', 'reference') -- cjk-ok: data
ON CONFLICT (schema_name, table_name) DO NOTHING;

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
                     WHERE h.utility = f.utility AND h.fiscal_year = f.fiscal_year AND h.equipment_id = f.equipment_id);

DO $$
DECLARE
  leak bigint;
  n_hold bigint;
BEGIN
  SELECT count(*) INTO n_hold FROM public_data.flow_input_hold;
  IF n_hold <> 4 THEN
    RAISE EXCEPTION 'migrate_029: % devices are held, expected the four 275/33 kV Chubu transformers', n_hold;
  END IF;
  -- a held device is not an answer key: it must not be in the membership
  SELECT count(*) INTO leak FROM public_data.flow_input_hold h
   WHERE EXISTS (SELECT 1 FROM validation.flow_truth_membership m
                  WHERE m.utility = h.utility AND m.fiscal_year = h.fiscal_year AND m.equipment_id = h.equipment_id);
  IF leak <> 0 THEN
    RAISE EXCEPTION 'migrate_029: % held devices are members of the truth membership; a hold is not an answer key', leak;
  END IF;
  -- and none of them reaches the estimation input
  SELECT count(*) INTO leak FROM public_data.flow_estimation_input i
   WHERE (i.utility, i.fiscal_year, i.equipment_id) IN (SELECT utility, fiscal_year, equipment_id FROM public_data.flow_input_hold);
  IF leak <> 0 THEN
    RAISE EXCEPTION 'migrate_029: % rows of held devices reach the estimation input', leak;
  END IF;
END $$;
