-- migrate_pub_010: pub.station carries the 5-digit municipality code beside the municipality name (#1438)
--
-- Hand-written. The municipality file (dt/publish/register_municipality.py) picks a code and a name for each register station, but pub.station held the name only, so two
-- towns with one name in different prefectures could not be told apart in a served station unit. The column holds the code of the same entry as the name: five digits, the
-- first two the prefecture. A station with no municipality has no code; the check below holds that. The roster loader fills it (db/pub/load_station_roster.py).
-- The code is public (the code of the largest-overlap municipality, the same entry as the name) and member-safe like the name; pub_api_ro
-- already reads the whole table (migrate_pub_003), so no grant changes and no table is added.
-- Rows already in the table, the sealed runs among them, keep NULL: the column has no default and nothing here writes a row. Adding a column changes the text of every row
-- (`t::text`), so a fingerprint of pub.station taken before this migration (db/pub/hash_fill1.py) does not match one taken after it with the same values: take the before and
-- the after snapshot of a reopening on the same side of this migration.
-- No transaction control in this file: db/pub/apply_pub.py runs it with psql -1 together with its schema_migrations record.
-- Reversal: ALTER TABLE pub.station DROP COLUMN municipality_code;  DELETE FROM metadata.schema_migrations WHERE version = 'pub_010';

DO $$
BEGIN
  IF current_database() <> 'pgdt_pub' THEN
    RAISE EXCEPTION 'migrate_pub_010 refuses to run in database %: it runs only in pgdt_pub', current_database();
  END IF;
  IF to_regclass('pub.station') IS NULL THEN
    RAISE EXCEPTION 'migrate_pub_010: pub.station does not exist (migrate_pub_002 has not been applied)';
  END IF;
  IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = 'pub' AND table_name = 'station' AND column_name = 'municipality_code') THEN
    RAISE EXCEPTION 'migrate_pub_010: pub.station already has a municipality_code column';
  END IF;
END $$;

SET ROLE pub_owner;

ALTER TABLE pub.station ADD COLUMN municipality_code text
  CONSTRAINT station_municipality_code_form CHECK (municipality_code ~ '^[0-9]{5}$')
  CONSTRAINT station_municipality_code_needs_name CHECK (municipality_code IS NULL OR municipality IS NOT NULL);
COMMENT ON COLUMN pub.station.municipality_code IS 'the 5-digit code of the municipality named in municipality (the first two digits are the prefecture); null when the station has no municipality';

RESET ROLE;

-- closing assertions
DO $$
BEGIN
  IF (SELECT data_type FROM information_schema.columns WHERE table_schema = 'pub' AND table_name = 'station' AND column_name = 'municipality_code') IS DISTINCT FROM 'text' THEN
    RAISE EXCEPTION 'migrate_pub_010: pub.station.municipality_code is not a text column';
  END IF;
  IF (SELECT column_default FROM information_schema.columns WHERE table_schema = 'pub' AND table_name = 'station' AND column_name = 'municipality_code') IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_pub_010: the municipality_code column has a default';
  END IF;
  IF EXISTS (SELECT 1 FROM pub.station WHERE municipality_code IS NOT NULL) THEN
    RAISE EXCEPTION 'migrate_pub_010: a row has a municipality code before any was loaded';
  END IF;
  IF NOT (has_column_privilege('pub_api_ro', 'pub.station', 'municipality_code', 'SELECT') AND has_column_privilege('pub_api_internal', 'pub.station', 'municipality_code', 'SELECT')) THEN
    RAISE EXCEPTION 'migrate_pub_010: an API role cannot read pub.station.municipality_code';
  END IF;
  IF has_column_privilege('pub_api_ro', 'pub.station', 'municipality_code', 'UPDATE') OR has_column_privilege('pub_api_internal', 'pub.station', 'municipality_code', 'UPDATE')
     OR has_column_privilege('pub_api_ro', 'pub.station', 'municipality_code', 'INSERT') OR has_column_privilege('pub_api_internal', 'pub.station', 'municipality_code', 'INSERT') THEN
    RAISE EXCEPTION 'migrate_pub_010: an API role can write pub.station.municipality_code';
  END IF;
END $$;
