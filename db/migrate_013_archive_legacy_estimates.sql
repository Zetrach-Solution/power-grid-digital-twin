-- migrate_013: move the historical estimate tables into the archive schema (P1, 2026-07-28)
--
-- Background (DATA_CONTRACT §4): 40 estimate tables with a fiscal year in the name (11 GB), left by successive versions, sat
--   beside the current SSOT, and later maintainers and automated agents kept taking an old version for the current one.
-- In scope: the 40 tables lab_data.estimated_demand_<area>_fy<year> (for example estimated_demand_kyushu_fy2023).
-- Out of scope (never moved):
--   - estimated_demand_<area> (no fy) = the partitions that hold the current SSOT lab_data.estimated_demand
--   - estimated_demand_fy2024 / _ub / _v5r = the current compatibility views (0 bytes)
-- Checked beforehand (2026-07-28): no dependent view, no reference from current code (explorer/unified/scripts/core).
-- Reversible: ALTER TABLE archive.<name> SET SCHEMA lab_data restores it fully (the data is not touched).

CREATE SCHEMA IF NOT EXISTS archive;
COMMENT ON SCHEMA archive IS '歴史版の隔離置き場(SSOTではない)。閲覧・比較のみ。産物への使用禁止(DATA_CONTRACT §1)。'; -- cjk-ok: data

DO $$
DECLARE r record; n int := 0;
BEGIN
  FOR r IN
    SELECT c.relname
    FROM pg_class c JOIN pg_namespace ns ON ns.oid = c.relnamespace
    WHERE ns.nspname = 'lab_data'
      AND c.relkind = 'r'
      AND c.relname ~ '^estimated_demand_.+_fy20[0-9][0-9]$'
    ORDER BY c.relname
  LOOP
    EXECUTE format('ALTER TABLE lab_data.%I SET SCHEMA archive', r.relname);
    n := n + 1;
  END LOOP;
  RAISE NOTICE 'archived % legacy tables', n;
END $$;

-- Acceptance: 40 tables in archive, and no table with a fiscal year left in lab_data
SELECT 'archive_tables' k, count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
 WHERE n.nspname='archive' AND c.relkind='r'
UNION ALL
SELECT 'labdata_fy_left', count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
 WHERE n.nspname='lab_data' AND c.relkind='r' AND c.relname ~ '^estimated_demand_.+_fy20[0-9][0-9]$';
