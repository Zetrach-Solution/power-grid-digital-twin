-- migrate_046: the catalogue row for lab_data.substation_master.opcap_mva says operating capacity, which is what the column holds
--   (the Data engineer, from the product manager's finding, 2026-11-08)
--
-- Why. db/init/06_tables_lab_data.sql wrote this row calling opcap_mva the equipment capacity. It holds the operating capacity in all ten
-- areas. Compared station by station with the canonical roster, which keeps both of the publishers' capacity columns:
--   - of the 6,377 register stations with a capacity, none matches the equipment capacity alone;
--   - 1,936 match the operating capacity alone;
--   - 4,438 match both, because the source gives one number for both there;
--   - 3 match neither.
-- docs/GLOSSARY.md already says operating capacity; the catalogue row was the one that was wrong. The evidence, with its queries, is in the
-- pull request.
--
-- What this changes, and nothing else: the description and notes of ONE row of metadata.column_catalog, to the text db/init/06 now writes.
-- No data, no definition, no grant, no column comment (the column has none). The notes are the same statement as before, in English.
--
-- Closing assertion: exactly one row for the column, carrying the new description.
-- No transaction control in this file, so governance/migration_engine_reads.py can rehearse it inside a rolled-back transaction.
--
-- Reversal (restores the text db/init/06 wrote before, character for character, as Unicode escapes; this row is the only thing this file changed):
--   UPDATE metadata.column_catalog SET description = U&'\8A2D\5099\5BB9\91CF', notes = U&'\5927\53E3\9700\8981\5BB6\9664\5916\95BE\5024\306F80MW\4EE5\4E0A'
--    WHERE schema_name = 'lab_data' AND table_name = 'substation_master' AND column_name = 'opcap_mva';
--   DELETE FROM metadata.schema_migrations WHERE version = '046';

UPDATE metadata.column_catalog
   SET description = 'operating capacity, as the utility files it (not the equipment capacity)',
       notes = 'The large-customer exclusion threshold is 80 MW and above'
 WHERE schema_name = 'lab_data' AND table_name = 'substation_master' AND column_name = 'opcap_mva';

DO $$
DECLARE
  n int;
BEGIN
  SELECT count(*) INTO n FROM metadata.column_catalog
   WHERE schema_name = 'lab_data' AND table_name = 'substation_master' AND column_name = 'opcap_mva'
     AND description = 'operating capacity, as the utility files it (not the equipment capacity)';
  IF n <> 1 THEN
    RAISE EXCEPTION 'migrate_046: expected one catalogue row for lab_data.substation_master.opcap_mva saying operating capacity, found %', n;
  END IF;
END $$;
