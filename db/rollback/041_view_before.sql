-- Reversal of migrate_041's view change: the input view as migrate_029 defined it (members and held devices removed; every year visible).
-- Then: DROP TABLE validation.flow_truth_year; ALTER TABLE validation.flow_truth_rule DROP CONSTRAINT flow_truth_rule_kind_key;
--       DELETE FROM metadata.table_catalog WHERE source = 'migrate_041'; DELETE FROM metadata.schema_migrations WHERE version = '041';
-- Run the view first: it depends on the table.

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
