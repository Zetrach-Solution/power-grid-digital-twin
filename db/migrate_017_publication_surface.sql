-- migrate_017: declare the publication surface (2026-09-08)
--
-- Phase 1 splits the database in two: a development copy that stays on this
-- machine with the NDA data and the raw sources, and a publication copy small
-- enough to travel (1.04 GB against 76 GB, measured 2026-09-08).
--
-- The question this migration answers is not how to dump it. It is **what may
-- leave**. Without a record, that gets decided by whoever types the dump command,
-- and the decision lives in a shell argument nobody reviews. Every other boundary
-- in this project is written down and checked by machine; this one was not.
--
-- metadata.table_catalog already exists, already carries `sensitivity`, and is
-- already read by contract C13. Reusing it beats inventing a parallel list --
-- two registers of the same fact drift, and this project has paid for that.
--
-- Coverage before this migration: 37 of 221 tables, and none of them in canonical
-- or release. The schemas that would become the published product were exactly
-- the ones the catalogue knew nothing about.
--
-- Two checks were run before classifying, and both are why the default can be
-- 'public' rather than 'review':
--   * no view or materialised view in canonical or release references
--     proprietary (contract C12's test, applied to the publication face)
--   * across dt/, pipelines/ and governance/, the only file that references the
--     proprietary schema at all is governance/check_contracts.py -- the contract
--     that guards it. The estimating side does not touch the NDA data.
--
-- Reversible: DELETE FROM metadata.table_catalog WHERE source = 'migrate_017';

INSERT INTO metadata.table_catalog (schema_name, table_name, description, source, sensitivity, owner)
SELECT
  t.table_schema,
  t.table_name,
  'publication surface: served to sponsors via ' || t.table_schema,
  'migrate_017',
  'public',
  'pgdt'
FROM information_schema.tables t
WHERE t.table_schema IN ('canonical', 'release')
  AND t.table_type = 'BASE TABLE'
  AND NOT EXISTS (
    SELECT 1 FROM metadata.table_catalog c
    WHERE c.schema_name = t.table_schema AND c.table_name = t.table_name
  );

-- Three exceptions, marked rather than quietly shipped. Each was found by looking
-- at the rows, not at the table name.

-- 1. A backup table is not part of the product. Keeping the previous version of
--    an allocation matrix is the right thing to do inside a working database and
--    the wrong thing to hand to a customer.
UPDATE metadata.table_catalog
   SET sensitivity = 'lab',
       description = 'previous version of the allocation matrix, kept for comparison. Not product.'
 WHERE schema_name = 'canonical' AND table_name = 'mesh_substation_allocation_v1_bak';

-- 2. The correction log is internal engineering history. Its `actor` column holds
--    script filenames and its `reason` column holds notes written for us --
--    references to past audits, retired engines, and drift incidents. Provenance
--    that sponsors should see is served by canonical.release and the run registry;
--    this table is the workshop floor.
UPDATE metadata.table_catalog
   SET sensitivity = 'lab',
       description = 'append-only internal correction history (actor = script, reason = engineering note). Not product.'
 WHERE schema_name = 'canonical' AND table_name = 'correction_log';

-- 3. ★ The audit scorecard is our own self-assessment, graded A to C per
--    dimension with the violations spelled out in text. As of the latest run
--    D4_method stands at C. This is a tool for improving the system, and it only
--    keeps working if it can record a bad grade honestly -- which it cannot do if
--    it ships to the companies funding the work. Publishing it would also invite
--    a reader to treat an internal grade as a statement about the data's quality,
--    which it is not.
--
--    This one is the reason the contract exists: nothing about the table's name
--    or its schema would have stopped it from being dumped.
UPDATE metadata.table_catalog
   SET sensitivity = 'lab',
       description = 'internal self-assessment, graded per dimension with violation text. Never leaves the machine.'
 WHERE schema_name = 'canonical' AND table_name = 'audit_scorecard';
