-- migrate_004: correct the year label of Kyushu's jisseki_local00_* FY2024 files (2026-07-18)
--
-- Evidence (three independent checks, on the analysis/unified output and the raw CSV):
--   (1) the FY2024 files (2024-04..2025-03) hold 2024/1 (744 h) and 2024/2 (670 h): outside the fiscal year, a contradiction
--   (2) those rows sit between 2024/12 and 2025/2 (2 rows) and 2025/3: in time order they are January and February 2025
--   (3) 2024/2 has 670 h, and with the 2 correctly labelled 2025/2 rows makes 672 h: February 2025, not a leap year
--       (February 2024, a leap year, would have 696 h)
-- So the utility's CSV export has a bug (the year column of January and February stays 2024). The values are intact; only the
-- time label is one year early.
-- Approach: public_data.flow_measured (the raw layer) is not changed, so the source stays faithful. The two consuming views
--   (flow_estimation_input, flow_lt_truth) add one year to ts and set fiscal_year = 2024 on the affected rows only, limited
--   strictly to the 2 source files and ts in [2024-01, 2024-03) (no other year's snapshot is touched).

CREATE OR REPLACE VIEW public_data.flow_estimation_input AS
SELECT utility,
  CASE WHEN utility='KYUSHU'
        AND source_file IN ('jisseki_local00_line_2024_09.csv','jisseki_local00_tr_2024_09.csv')
        AND ts >= '2024-01-01' AND ts < '2024-03-01'
       THEN 2024 ELSE fiscal_year END AS fiscal_year,
  equipment_type, equipment_id,
  CASE WHEN utility='KYUSHU'
        AND source_file IN ('jisseki_local00_line_2024_09.csv','jisseki_local00_tr_2024_09.csv')
        AND ts >= '2024-01-01' AND ts < '2024-03-01'
       THEN ts + interval '1 year' ELSE ts END AS ts,
  flow_mw, equipment_no, equipment_name, voltage_kv, voltage_kv_sec,
  flow_positive_dir, scope, source_file, publication_tag, source_sha256,
  load_batch_id, ingested_at, is_lt_truth
FROM public_data.flow_measured
WHERE NOT is_lt_truth;

CREATE OR REPLACE VIEW validation.flow_lt_truth AS
SELECT utility,
  CASE WHEN utility='KYUSHU'
        AND source_file IN ('jisseki_local00_line_2024_09.csv','jisseki_local00_tr_2024_09.csv')
        AND ts >= '2024-01-01' AND ts < '2024-03-01'
       THEN 2024 ELSE fiscal_year END AS fiscal_year,
  equipment_type, equipment_id,
  CASE WHEN utility='KYUSHU'
        AND source_file IN ('jisseki_local00_line_2024_09.csv','jisseki_local00_tr_2024_09.csv')
        AND ts >= '2024-01-01' AND ts < '2024-03-01'
       THEN ts + interval '1 year' ELSE ts END AS ts,
  flow_mw, equipment_no, equipment_name, voltage_kv, voltage_kv_sec,
  flow_positive_dir, scope, source_file, publication_tag, source_sha256,
  load_batch_id, ingested_at, is_lt_truth
FROM public_data.flow_measured
WHERE is_lt_truth;

-- cjk-ok-begin: data
COMMENT ON VIEW public_data.flow_estimation_input IS
'推計入力(is_lt_truth除外)。migrate_004: 九州local00 FY2024の1-2月年誤記をview層で+1年修正(生層不変·証拠はmigrationヘッダ)';
COMMENT ON VIEW validation.flow_lt_truth IS
'LT真値(検証専用)。migrate_004: 九州local00 FY2024の1-2月年誤記をview層で+1年修正(生層不変)';
-- cjk-ok-end
