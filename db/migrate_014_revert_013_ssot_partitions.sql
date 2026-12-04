-- migrate_014: revert migrate_013 (2026-07-28)
--
-- The incident: migrate_013 took `estimated_demand_<area>_fy<year>` for standalone historical tables and moved them into
--   the archive schema. They were in fact the **leaf partitions** of the two-level partitioning migrate_008 introduced
--   (LIST(utility), then RANGE(fiscal_year)): the current SSOT itself
--   (for example estimated_demand_tepco_fy2024 = the FY2024 production data, 3.5 GB).
--
-- Why it was hard to see: ALTER TABLE ... SET SCHEMA does not detach a partition, so after the move every row
--   (54,925,200) still read through lab_data.estimated_demand, all 15 contracts passed, and the explorer and p0
--   reproduced byte for byte. On the surface everything looked normal.
--
-- Why it was dangerous: the archive schema is documented as "historical, never used for a product, can be dropped".
--   Dropping archive in this state would delete the current SSOT; a frozen snapshot taken per schema would miss the
--   production data.
--
-- Fix: move all 40 leaf partitions back to lab_data (the data is not touched; reversible).
--   What had been moved was not historical after all, so no database asset is left in archive.
--   The truly historical tables had already been retired by migrate_008.

DO $$
DECLARE r record; n int := 0;
BEGIN
  FOR r IN
    SELECT c.relname
    FROM pg_class c
    JOIN pg_namespace ns ON ns.oid = c.relnamespace
    WHERE ns.nspname = 'archive' AND c.relkind = 'r'
      AND c.relname ~ '^estimated_demand_.+_fy20[0-9][0-9]$'
    ORDER BY c.relname
  LOOP
    EXECUTE format('ALTER TABLE archive.%I SET SCHEMA lab_data', r.relname);
    n := n + 1;
  END LOOP;
  RAISE NOTICE 'reverted % partitions to lab_data', n;
END $$;

COMMENT ON SCHEMA archive IS '(空)DB資産の隔離置き場。migrate_013の誤隔離はmigrate_014で撤回済。現時点で隔離対象のDB資産は無い(真の歴史版はmigrate_008で廃止済)。'; -- cjk-ok: data

-- Acceptance: no estimated_demand table left in archive / every SSOT row reads / every leaf is in lab_data
SELECT 'archive_left' k, count(*)::text v FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
 WHERE n.nspname='archive' AND c.relname LIKE 'estimated_demand%'
UNION ALL
SELECT 'ssot_rows_fy2024', count(*)::text FROM lab_data.estimated_demand WHERE fiscal_year=2024
UNION ALL
SELECT 'leaves_outside_lab_data', count(*)::text
 FROM pg_inherits i JOIN pg_class c ON c.oid=i.inhrelid JOIN pg_namespace n ON n.oid=c.relnamespace
 JOIN pg_class p ON p.oid=i.inhparent
 WHERE p.relname LIKE 'estimated_demand%' AND n.nspname <> 'lab_data';
