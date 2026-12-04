-- migrate_036: reword the column comment on grid.crosswalk_substation.station_key (data-platform-0.1.0, the /dbt/ catalogue)
--
-- Why. dbt copies the database's column comments into catalog.json, and the gateway's scan refuses that file because the
-- comment written by migrate_027 names an object of the validation layer. The catalogue stays empty until the comment says what the
-- key means without naming one. migrate_027 itself is already applied and is not edited.
--
-- What this changes, and nothing else: the text of ONE column comment. No data, no definition, no grant, no catalog row.
--   grid.crosswalk_substation.station_key: the register's master station key of the substation, resolved on (utility, station_id = src_name).
--   The note about the 57 of 6,105 substations with no register counterpart (56 TOHOKU, 1 KYUSHU, all purely numeric station ids) is kept:
--   those rows stay visible with a NULL key, never dropped.
--
-- Closing assertion: the new comment exists, keeps the 57, and names no object of the validation layer.
-- No transaction control in this file, so governance/migration_engine_reads.py can rehearse it inside a rolled-back transaction.
--
-- Reversal (restores the text migrate_027 wrote, character for character; the comment is the only thing this file changed):
--   COMMENT ON COLUMN grid.crosswalk_substation.station_key IS
--     'validation.station_key_map (kind=master) key, resolved on (utility, station_id=src_name). NULL for the 57 of 6,105 with no validation-layer counterpart (56 TOHOKU, 1 KYUSHU, all purely numeric station ids) -- kept visible, never dropped, per CLAUDE.md''s "checker that shrank" case law.';
--   DELETE FROM metadata.schema_migrations WHERE version = '036';

COMMENT ON COLUMN grid.crosswalk_substation.station_key IS
  'The register''s master station key for this substation, resolved on (utility, station_id = src_name). NULL for the 57 of 6,105 substations with no register counterpart (56 TOHOKU, 1 KYUSHU, all purely numeric station ids) -- kept visible, never dropped.';

DO $$
DECLARE
  got text;
BEGIN
  SELECT col_description('grid.crosswalk_substation'::regclass, a.attnum) INTO got
    FROM pg_attribute a
   WHERE a.attrelid = 'grid.crosswalk_substation'::regclass AND a.attname = 'station_key';
  IF got IS NULL OR got NOT LIKE '%57 of 6,105%' THEN
    RAISE EXCEPTION 'migrate_036: the station_key comment is missing or lost the note about the 57 unresolved substations: %', got;
  END IF;
  IF got ILIKE '%validation%' THEN
    RAISE EXCEPTION 'migrate_036: the station_key comment still names the validation layer: %', got;
  END IF;
END $$;
