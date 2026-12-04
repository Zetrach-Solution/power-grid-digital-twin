-- Reversal of migrate_028's view change: the two views as they were before it, captured from
-- pgdt-db with pg_get_viewdef on 2026-10-06 (the definitions were in no repository: this is the
-- first time they are). They read the is_lt_truth flag again, so this is valid only while the flag
-- column is still on the measured rows (it is dropped by a later, separate step).
--
-- Not a migration (it lives in db/rollback/, which apply_migrations does not read). To reverse
-- migrate_028 completely, in this order, after a backup:
--   1. psql -f db/rollback/028_views_before.sql
--   2. DROP TABLE validation.flow_truth_membership, validation.flow_truth_rule;
--   3. DELETE FROM metadata.table_catalog WHERE source = 'migrate_028';
--      (the stale row of public_data.utility_flow, which migrate_028 removed, is not restored: the table
--      has not existed since 2026-07-20)
--   4. ALTER TABLE metadata.table_catalog DROP CONSTRAINT table_catalog_usage_check, DROP COLUMN usage;
--   5. DELETE FROM metadata.schema_migrations WHERE version = '028';
-- Step 1 first: the views depend on the membership table, which step 2 drops.

CREATE OR REPLACE VIEW validation.flow_lt_truth AS
 SELECT utility,
        CASE
            WHEN utility = 'KYUSHU'::text AND (source_file = ANY (ARRAY['jisseki_local00_line_2024_09.csv'::text, 'jisseki_local00_tr_2024_09.csv'::text])) AND ts >= '2024-01-01 00:00:00+09'::timestamp with time zone AND ts < '2024-03-01 00:00:00+09'::timestamp with time zone THEN 2024
            ELSE fiscal_year
        END AS fiscal_year,
    equipment_type,
    equipment_id,
        CASE
            WHEN utility = 'KYUSHU'::text AND (source_file = ANY (ARRAY['jisseki_local00_line_2024_09.csv'::text, 'jisseki_local00_tr_2024_09.csv'::text])) AND ts >= '2024-01-01 00:00:00+09'::timestamp with time zone AND ts < '2024-03-01 00:00:00+09'::timestamp with time zone THEN ts + '1 year'::interval
            ELSE ts
        END AS ts,
    flow_mw,
    equipment_no,
    equipment_name,
    voltage_kv,
    voltage_kv_sec,
    flow_positive_dir,
    scope,
    source_file,
    publication_tag,
    source_sha256,
    load_batch_id,
    ingested_at,
    is_lt_truth
   FROM public_data.flow_measured
  WHERE is_lt_truth;

CREATE OR REPLACE VIEW public_data.flow_estimation_input AS
 SELECT utility,
        CASE
            WHEN utility = 'KYUSHU'::text AND (source_file = ANY (ARRAY['jisseki_local00_line_2024_09.csv'::text, 'jisseki_local00_tr_2024_09.csv'::text])) AND ts >= '2024-01-01 00:00:00+09'::timestamp with time zone AND ts < '2024-03-01 00:00:00+09'::timestamp with time zone THEN 2024
            ELSE fiscal_year
        END AS fiscal_year,
    equipment_type,
    equipment_id,
        CASE
            WHEN utility = 'KYUSHU'::text AND (source_file = ANY (ARRAY['jisseki_local00_line_2024_09.csv'::text, 'jisseki_local00_tr_2024_09.csv'::text])) AND ts >= '2024-01-01 00:00:00+09'::timestamp with time zone AND ts < '2024-03-01 00:00:00+09'::timestamp with time zone THEN ts + '1 year'::interval
            ELSE ts
        END AS ts,
    flow_mw,
    equipment_no,
    equipment_name,
    voltage_kv,
    voltage_kv_sec,
    flow_positive_dir,
    scope,
    source_file,
    publication_tag,
    source_sha256,
    load_batch_id,
    ingested_at,
    is_lt_truth
   FROM public_data.flow_measured
  WHERE NOT is_lt_truth;
