-- migrate_pub_004: what station search needs (GET /v1/stations?q=)
--
-- Hand-written. pub.station gets the primary-side voltage (kV, an integer), which the search answer names, and two prefix indexes: one on the name, one on the
-- register key. `text_pattern_ops` makes `LIKE 'prefix%'` use the index whatever the database collation is. The columns of pub.station are member-safe
-- (nothing here can single out a held-back station), and pub_api_ro already reads the whole table (migrate_pub_003), so no grant changes.
-- The build fills primary_kv from the canonical roster (canonical.haihen_roster.pri_kv), NOT from substation_master.voltage_kv: for 2,060 stations the register
-- column holds 6 or 7 where the roster's primary is 22 kV or more (Validator's comparison on #821). dt/publish/station_search.primary_kv_problems is the build's check.
-- A station whose roster row has none keeps NULL and is answered with a null.
-- No transaction control in this file: db/pub/apply_pub.py runs it with psql -1 together with its schema_migrations record.
-- Reversal: DROP INDEX pub.station_name_prefix, pub.station_key_prefix;  ALTER TABLE pub.station DROP COLUMN primary_kv;
--           DELETE FROM metadata.schema_migrations WHERE version = 'pub_004';

DO $$
BEGIN
  IF current_database() <> 'pgdt_pub' THEN
    RAISE EXCEPTION 'migrate_pub_004 refuses to run in database %: it runs only in pgdt_pub', current_database();
  END IF;
  IF to_regclass('pub.station') IS NULL THEN
    RAISE EXCEPTION 'migrate_pub_004: pub.station does not exist (migrate_pub_002 has not been applied)';
  END IF;
END $$;

SET ROLE pub_owner;

ALTER TABLE pub.station ADD COLUMN primary_kv integer CHECK (primary_kv > 0);      -- the primary-side voltage in kV (roster pri_kv); not the register's voltage_kv

CREATE INDEX station_name_prefix ON pub.station (run_id, name text_pattern_ops);
CREATE INDEX station_key_prefix  ON pub.station (run_id, station_key text_pattern_ops);

RESET ROLE;
