-- migrate_028: a table's usage is recorded apart from its sensitivity, and truth-set membership is
-- recorded per device (decision 0020, IWA-W1)
--
-- Why. The firewall protects the claim of how far public data alone can reach, so what the estimating
-- side may read is a question of usage, not confidentiality. Today usage lives in a hand-kept Python
-- list (FORBIDDEN in governance/firewall_scope.py) and in schema names, and the answer key is a flag
-- stored on 60 million measured rows, set by statements that are in no repository. Nothing checks
-- that the list and the database agree, and reloading a partition can change the answer key as a side
-- effect. Decision 0020 §2-§4.
--
-- What this does, in this order:
--   1. metadata.table_catalog gains `usage` (estimation_input, evaluation_only, source, reference,
--      retired). The stale row of public_data.utility_flow, a table dropped on 2026-07-20, is removed.
--   2. validation.flow_truth_rule and validation.flow_truth_membership: which devices are the answer
--      key, per area and fiscal year, with the rule and rule version that produced each row and why.
--      Version 1 reproduces today's flag exactly:
--        TEPCO FY2023   derived by migrate_005's rule (transformer banks KT and the 6 kV lines LL6,
--                       kept conservative on purpose; its re-verification caveat is carried);
--        TEPCO FY2024   explicit list (3,608 transformers), selection rule not recovered;
--        eight areas    explicit lists (652 banks in FY2024, plus the same devices in the other fiscal
--                       years that carry them), selection rule not recovered;
--        Hokkaido       explicitly empty.
--      A list is not a rule, and the rows say so. The migration stops unless the membership and the
--      flag agree in both directions, device by device.
--   3. The catalog rows: every table in FORBIDDEN, public_data.flow_measured as `source`, the two new
--      tables as `evaluation_only`, and the two views.
--   4. validation.flow_lt_truth and public_data.flow_estimation_input are redefined over the
--      membership instead of over the flag. Their columns are unchanged (is_lt_truth stays, as a
--      constant), so no reader changes. The flag column on the measured rows is NOT dropped here:
--      decision 0020 drops it only after version 1 has been seen to reproduce it and both views have
--      been switched, which is this migration, and C1 has been rewritten, which is in the same
--      change. The drop is a later, separate step.
--
-- This labels and derives; it grants nothing. The estimating side reaches measured flow only through
-- public_data.flow_estimation_input, by code (C17a), not by grant: decision 0003 gives pgdt_estimation
-- read access to the whole validation schema, and governance/check_role_grants.py checks that nothing
-- there is withheld. The two new tables follow the schema's default privileges (read for
-- pgdt_estimation and pgdt_platform, nothing for anyone else, no write for anyone but the owner) and are
-- revoked from PUBLIC. They name every device that has an answer key; whether the role should be denied
-- them is a change to decision 0003, not made here.
--
-- No transaction control in this file, so governance/migration_engine_reads.py can rehearse it inside a
-- rolled-back transaction as SAME: the engine's queries must return the same rows afterwards. Nothing
-- is switched until the membership has been shown equal to the flag, and the closing blocks stop the
-- migration if grants or the catalog are not as stated. A failure before the views are switched leaves
-- only the two new tables and the catalog column, which the reversal removes.
--
-- Apply only after a fresh backup (0008 §2, 0010 §3), after migrate_025 (it adds a validation table
-- whose usage is declared here).
--
-- Reversal: db/rollback/028_views_before.sql restores the two views as they were (captured from the
-- database; they were in no repository) and lists the other four steps. Valid while the flag column
-- is still on the measured rows.

-- 1. the catalog's usage column ------------------------------------------------------------------
ALTER TABLE metadata.table_catalog ADD COLUMN IF NOT EXISTS usage text;
ALTER TABLE metadata.table_catalog DROP CONSTRAINT IF EXISTS table_catalog_usage_check;
ALTER TABLE metadata.table_catalog ADD CONSTRAINT table_catalog_usage_check
  CHECK (usage IS NULL OR usage IN ('estimation_input', 'evaluation_only', 'source', 'reference', 'retired'));
COMMENT ON COLUMN metadata.table_catalog.usage IS
  'What the table may be used for (decision 0020): estimation_input, evaluation_only (answer keys and examiner statistics: FORBIDDEN to the estimating side), source (a base table holding an answer key among other rows; reached by the estimating side only through a view), reference, retired. Sensitivity says who may see it; usage says what it may be used for. Labels, grants nothing.';

DO $$
BEGIN
  IF to_regclass('public_data.utility_flow') IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_028: public_data.utility_flow exists again; its catalog row is not stale';
  END IF;
END $$;
DELETE FROM metadata.table_catalog WHERE schema_name = 'public_data' AND table_name = 'utility_flow';

-- 2. the rule and the membership ----------------------------------------------------------------
CREATE TABLE IF NOT EXISTS validation.flow_truth_rule (
  utility       text    NOT NULL,
  rule          text    NOT NULL,
  rule_version  integer NOT NULL,
  kind          text    NOT NULL CHECK (kind IN ('derived', 'explicit_list', 'empty')),
  description   text    NOT NULL,
  caveat        text,
  PRIMARY KEY (utility, rule)
);
COMMENT ON TABLE validation.flow_truth_rule IS
  'How each area''s answer key was decided (decision 0020 §4). kind=derived: the rule recomputes the members from the measured rows; explicit_list: a list whose selection rule was not recovered; empty: the area has no answer key. Evaluation-only. migrate_028.';

CREATE TABLE IF NOT EXISTS validation.flow_truth_membership (
  utility       text    NOT NULL,
  fiscal_year   integer NOT NULL,
  equipment_id  text    NOT NULL,
  rule          text    NOT NULL,
  rule_version  integer NOT NULL,
  reason        text    NOT NULL,
  recorded_by   text    NOT NULL DEFAULT 'migrate_028',
  recorded_at   timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (utility, fiscal_year, equipment_id),
  FOREIGN KEY (utility, rule) REFERENCES validation.flow_truth_rule (utility, rule)
);
COMMENT ON TABLE validation.flow_truth_membership IS
  'Which measured devices form the answer key, per area and fiscal year (decision 0020 §4). fiscal_year is the year the views give (Kyushu''s January-March rows already corrected). Names every device that has an answer key, so the estimating side must never read it: it reads public_data.flow_estimation_input, which excludes these devices. Evaluation-only. migrate_028.';

REVOKE ALL ON validation.flow_truth_rule, validation.flow_truth_membership FROM PUBLIC;

INSERT INTO validation.flow_truth_rule (utility, rule, rule_version, kind, description, caveat) VALUES
  ('TEPCO', 'tepco_fy2023_kt_ll6', 1, 'derived',
   'TEPCO FY2023 (rescued from the retired utility_flow by migrate_005): main transformer banks (channel KT) and the 6 kV distribution lines (channel LL6) are the answer key. LL6 is included conservatively: it is downstream of the distribution substation and shares names with 66 kV lines, so masking too much costs nothing and leaking is fatal.',
   'migrate_005''s own caveat: this classification must be re-verified before FY2023 is ever estimated.'),
  ('TEPCO', 'tepco_fy2024_explicit', 1, 'explicit_list',
   'TEPCO FY2024: the 3,608 transformers flagged at the time of migrate_028. These rows carry no secondary voltage.',
   'rule not yet recovered: no writer of this flag exists in the repository; a list, not a rule'),
  ('CHUBU', 'chubu_explicit', 1, 'explicit_list',
   'Chubu: the transformer banks flagged at the time of migrate_028 (each with a secondary voltage of at most 33 kV; every such bank in the file is flagged).',
   'rule not yet recovered; the 33 kV pattern describes the set and is not a rule (decision 0020). Four 275/33 kV transformers in the backbone file are undecided until their identity in the register is checked.'),
  ('CHUGOKU', 'chugoku_explicit', 1, 'explicit_list',
   'Chugoku: the transformer banks flagged at the time of migrate_028 (secondary voltage at most 33 kV).',
   'rule not yet recovered; the 33 kV pattern describes the set and is not a rule'),
  ('HOKURIKU', 'hokuriku_explicit', 1, 'explicit_list',
   'Hokuriku: the transformer banks flagged at the time of migrate_028 (secondary voltage at most 33 kV).',
   'rule not yet recovered; the 33 kV pattern describes the set and is not a rule'),
  ('KANSAI', 'kansai_explicit', 1, 'explicit_list',
   'Kansai: the transformer banks flagged at the time of migrate_028 (secondary voltage at most 33 kV).',
   'rule not yet recovered; the 33 kV pattern describes the set and is not a rule: applied to the 154 kV-and-above file it selects 16 devices that are not distribution substations, and they do not join the key'),
  ('KYUSHU', 'kyushu_explicit', 1, 'explicit_list',
   'Kyushu: the transformer banks flagged at the time of migrate_028 (secondary voltage at most 33 kV).',
   'rule not yet recovered; the 33 kV pattern describes the set and is not a rule'),
  ('OKINAWA', 'okinawa_explicit', 1, 'explicit_list',
   'Okinawa: the transformer banks flagged at the time of migrate_028 (secondary voltage at most 33 kV).',
   'rule not yet recovered; the 33 kV pattern describes the set and is not a rule'),
  ('SHIKOKU', 'shikoku_explicit', 1, 'explicit_list',
   'Shikoku: the transformer banks flagged at the time of migrate_028 (secondary voltage at most 33 kV).',
   'rule not yet recovered; the 33 kV pattern describes the set and is not a rule'),
  ('TOHOKU', 'tohoku_explicit', 1, 'explicit_list',
   'Tohoku: the transformer banks flagged at the time of migrate_028 (secondary voltage at most 33 kV).',
   'rule not yet recovered; the 33 kV pattern describes the set and is not a rule'),
  ('HOKKAIDO', 'hokkaido_empty', 1, 'empty',
   'Hokkaido has no answer key: no device is flagged, and its estimates are checked only at the area level.',
   NULL)
ON CONFLICT (utility, rule) DO NOTHING;

-- The flagged devices as the views give their year, scanned once.
DROP TABLE IF EXISTS pg_temp._m028_flagged;
CREATE TEMP TABLE _m028_flagged AS
SELECT utility,
       CASE WHEN utility = 'KYUSHU'
                 AND source_file IN ('jisseki_local00_line_2024_09.csv', 'jisseki_local00_tr_2024_09.csv')
                 AND ts >= '2024-01-01 00:00:00+09' AND ts < '2024-03-01 00:00:00+09' THEN 2024
            ELSE fiscal_year END AS fiscal_year,
       equipment_id
  FROM public_data.flow_measured
 WHERE is_lt_truth
 GROUP BY 1, 2, 3;

-- TEPCO FY2023 by migrate_005's rule, computed from the measured rows, not copied from the flag.
INSERT INTO validation.flow_truth_membership (utility, fiscal_year, equipment_id, rule, rule_version, reason)
SELECT 'TEPCO', 2023, equipment_id, 'tepco_fy2023_kt_ll6', 1,
       CASE WHEN bool_or(scope = 'KT') THEN 'main transformer bank (channel KT), migrate_005'
            ELSE '6 kV distribution line (channel LL6), kept conservatively, migrate_005' END
  FROM public_data.flow_measured
 WHERE utility = 'TEPCO' AND fiscal_year = 2023 AND scope IN ('KT', 'LL6')
 GROUP BY equipment_id
ON CONFLICT DO NOTHING;

-- Every other flagged device, as an explicit list marked "rule not recovered".
INSERT INTO validation.flow_truth_membership (utility, fiscal_year, equipment_id, rule, rule_version, reason)
SELECT f.utility, f.fiscal_year, f.equipment_id,
       CASE WHEN f.utility = 'TEPCO' THEN 'tepco_fy2024_explicit' ELSE lower(f.utility) || '_explicit' END, 1,
       'flagged at migrate_028; selection rule not recovered (decision 0020)'
  FROM _m028_flagged f
 WHERE NOT (f.utility = 'TEPCO' AND f.fiscal_year = 2023)
ON CONFLICT DO NOTHING;

-- The proof that comes before anything is switched: the membership and the flag, device by device,
-- in both directions; and the figures decision 0020 states.
DO $$
DECLARE
  lost   bigint;
  gained bigint;
  n_fm   bigint;
  n_t23  bigint;
  n_t24  bigint;
  n_8    bigint;
  n_hok  bigint;
  band   text;
BEGIN
  SELECT count(*) INTO n_fm FROM (SELECT 1 FROM public_data.flow_measured LIMIT 1) x;
  SELECT count(*) INTO lost   FROM _m028_flagged f
   WHERE NOT EXISTS (SELECT 1 FROM validation.flow_truth_membership m
                      WHERE m.utility = f.utility AND m.fiscal_year = f.fiscal_year AND m.equipment_id = f.equipment_id);
  SELECT count(*) INTO gained FROM validation.flow_truth_membership m
   WHERE NOT EXISTS (SELECT 1 FROM _m028_flagged f
                      WHERE m.utility = f.utility AND m.fiscal_year = f.fiscal_year AND m.equipment_id = f.equipment_id);
  IF lost <> 0 OR gained <> 0 THEN
    RAISE EXCEPTION 'migrate_028: version 1 does not reproduce the flag: % flagged devices are missing from the membership, % members are not flagged', lost, gained;
  END IF;
  IF n_fm = 1 THEN   -- a database with measured flow in it: the figures of decision 0020
    SELECT count(*) INTO n_t23 FROM validation.flow_truth_membership WHERE utility = 'TEPCO' AND fiscal_year = 2023;
    SELECT count(*) INTO n_t24 FROM validation.flow_truth_membership WHERE utility = 'TEPCO' AND fiscal_year = 2024;
    SELECT count(*) INTO n_8   FROM validation.flow_truth_membership
     WHERE fiscal_year = 2024 AND utility IN ('CHUBU','CHUGOKU','HOKURIKU','KANSAI','KYUSHU','OKINAWA','SHIKOKU','TOHOKU');
    SELECT count(*) INTO n_hok FROM validation.flow_truth_membership WHERE utility = 'HOKKAIDO';
    IF n_t23 <> 535 OR n_t24 <> 3608 OR n_8 <> 652 OR n_hok <> 0 THEN
      RAISE EXCEPTION 'migrate_028: the membership is not the set decision 0020 describes: TEPCO FY2023 % (535), TEPCO FY2024 % (3608), eight areas FY2024 % (652), Hokkaido % (0)',
        n_t23, n_t24, n_8, n_hok;
    END IF;
  END IF;
  -- the 33 kV pattern, as a consistency check only (decision 0020: a pattern, not a rule)
  SELECT string_agg(format('%s: %s flagged, %s outside the pattern, %s in the pattern but not flagged', u, flagged, outside, missed), '; ' ORDER BY u)
    INTO band
    FROM (SELECT d.utility AS u,
                 count(*) FILTER (WHERE m.equipment_id IS NOT NULL) AS flagged,
                 count(*) FILTER (WHERE m.equipment_id IS NOT NULL AND NOT (d.equipment_type = 'transformer' AND d.kv_sec <= 33)) AS outside,
                 count(*) FILTER (WHERE m.equipment_id IS NULL AND d.equipment_type = 'transformer' AND d.kv_sec <= 33) AS missed
            FROM (SELECT utility, fiscal_year, equipment_id, min(equipment_type) AS equipment_type, min(voltage_kv_sec) AS kv_sec
                    FROM public_data.flow_measured
                   WHERE fiscal_year = 2024 AND utility IN ('CHUBU','CHUGOKU','HOKURIKU','KANSAI','KYUSHU','OKINAWA','SHIKOKU','TOHOKU')
                   GROUP BY 1, 2, 3) d
            LEFT JOIN validation.flow_truth_membership m USING (utility, fiscal_year, equipment_id)
           GROUP BY d.utility) z;
  RAISE NOTICE 'migrate_028: version 1 reproduces the flag exactly; 33 kV pattern check (consistency only): %', band;
END $$;
DROP TABLE IF EXISTS pg_temp._m028_flagged;

-- 3. the catalog --------------------------------------------------------------------------------
-- Sensitivity is who may see a table; every table here holds public data or derives from it, the
-- membership and the rule being the lab's own designation (`lab`).
INSERT INTO metadata.table_catalog (schema_name, table_name, description, source, sensitivity, owner, usage)
SELECT v.s, v.t, v.d, 'migrate_028', v.sens, 'platform', v.u
  FROM (VALUES
    -- cjk-ok-begin: data
    ('public_data', 'flow_measured',        '潮流実績(生層)。答案(真値)を他の行と同居させる基底表: 推計側は public_data.flow_estimation_input だけを読む', 'public', 'source'),
    ('public_data', 'flow_estimation_input','推計入力の遮断済み視図: flow_measured から答案の機器を除いたもの(契約C1)',                                  'public', 'estimation_input'),
    ('validation',  'flow_lt_truth',        'LT真値の視図: flow_measured のうち答案の機器(validation.flow_truth_membership)',                         'public', 'evaluation_only'),
    ('validation',  'flow_truth_rule',      '答案の決め方(区域別): 導出・明示リスト・空',                                                              'lab',    'evaluation_only'),
    ('validation',  'flow_truth_membership','答案の機器の一覧(区域×年度×機器)。どの機器に答案があるかを明かす',                                      'lab',    'evaluation_only'),
    ('validation',  'lt_truth_ts',          'LT真値(時系列)',                                                                                          'public', 'evaluation_only'),
    ('validation',  'tepco_bank_fy2024',    '東電バンク真値',                                                                                          'public', 'evaluation_only'),
    ('validation',  'tepco_lt_scalar',      'LT真値(スカラ・予測値との対)',                                                                            'public', 'evaluation_only'),
    ('validation',  'truth_completeness',   '真値の被覆メタ(どの局に答案があるかを明かす)',                                                            'lab',    'evaluation_only'),
    ('validation',  'station_key_map',      '名寄せの橋(測定値なし)',                                                                                  'lab',    'reference'),
    ('validation',  'run_scores',           '推計runの月次検証スコア(検証側が書く出力。真値の指定は含まない)',                                          'lab',    'reference'),
    ('public_data', 'area_demand_by_voltage','EGC 電圧別エリア需要(考官統計)',                                                                         'public', 'evaluation_only'),
    ('raw_data',    'occto_area_demand',    'OCCTO エリア需要(取り込み原表・考官統計)',                                                                'public', 'evaluation_only')
    -- cjk-ok-end
  ) AS v(s, t, d, sens, u)
 WHERE to_regclass(v.s || '.' || v.t) IS NOT NULL
ON CONFLICT (schema_name, table_name) DO NOTHING;

-- rows that already existed keep their sensitivity; their usage is set here
UPDATE metadata.table_catalog c SET usage = v.u, updated_at = now()
  FROM (VALUES
    ('public_data', 'flow_measured',         'source'),
    ('public_data', 'flow_estimation_input', 'estimation_input'),
    ('public_data', 'meti_demand_stats',     'evaluation_only'),
    ('public_data', 'occto_supply_demand',   'evaluation_only'),
    ('validation',  'tepco_bank_fy2024_full','evaluation_only')
  ) AS v(s, t, u)
 WHERE c.schema_name = v.s AND c.table_name = v.t AND c.usage IS DISTINCT FROM v.u;

-- 4. the two views, over the membership instead of over the flag ----------------------------------
-- Columns, their order and types are those of the views they replace (is_lt_truth stays, as a
-- constant, so that no reader changes and the column can be dropped with the flag later).
CREATE OR REPLACE VIEW validation.flow_lt_truth AS
 SELECT f.utility, f.fiscal_year, f.equipment_type, f.equipment_id, f.ts, f.flow_mw, f.equipment_no,
        f.equipment_name, f.voltage_kv, f.voltage_kv_sec, f.flow_positive_dir, f.scope, f.source_file,
        f.publication_tag, f.source_sha256, f.load_batch_id, f.ingested_at,
        true AS is_lt_truth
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
  WHERE EXISTS (SELECT 1 FROM validation.flow_truth_membership m
                 WHERE m.utility = f.utility AND m.fiscal_year = f.fiscal_year AND m.equipment_id = f.equipment_id);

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
                     WHERE m.utility = f.utility AND m.fiscal_year = f.fiscal_year AND m.equipment_id = f.equipment_id);

-- 5. closing checks: the grants and the catalog are as stated ---------------------------------------
DO $$
DECLARE
  leak text;
  writers text;
  unmarked text;
BEGIN
  SELECT string_agg(c.relname || ':' || a.grantee::regrole::text, ' ') INTO leak
    FROM pg_class c, aclexplode(c.relacl) a
   WHERE c.oid IN ('validation.flow_truth_rule'::regclass, 'validation.flow_truth_membership'::regclass)
     AND a.grantee <> c.relowner AND a.grantee::regrole::text NOT IN ('pgdt_platform', 'pgdt_estimation');
  IF leak IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_028: the truth membership is readable by someone besides its owner and the two project roles: %', leak;
  END IF;
  SELECT string_agg(c.relname || ':' || a.grantee::regrole::text || ':' || a.privilege_type, ' ') INTO writers
    FROM pg_class c, aclexplode(c.relacl) a
   WHERE c.oid IN ('validation.flow_truth_rule'::regclass, 'validation.flow_truth_membership'::regclass)
     AND a.grantee <> c.relowner AND a.privilege_type IN ('INSERT', 'UPDATE', 'DELETE', 'TRUNCATE');
  IF writers IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_028: the truth membership grants a write to someone other than its owner: %', writers;
  END IF;
  -- every relation in the validation schema has a usage (decision 0020 §2)
  SELECT string_agg(c.relname, ' ') INTO unmarked
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname = 'validation' AND c.relkind IN ('r', 'v', 'm', 'p')
     AND NOT EXISTS (SELECT 1 FROM metadata.table_catalog t
                      WHERE t.schema_name = 'validation' AND t.table_name = c.relname AND t.usage IS NOT NULL);
  IF unmarked IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_028: relations in the validation schema without a catalog usage: %', unmarked;
  END IF;
END $$;
