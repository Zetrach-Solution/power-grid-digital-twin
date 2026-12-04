-- migrate_pub_009: the aggregation lenses (municipality, prefecture) of the publication database
--
-- Hand-written. Decision 0019: hourly values exist per station, and any boundary is an allocation of them. Two tables are added to schema pub, member-safe like the rest:
--     pub.lens_unit   one row per unit of a lens: its column in the frame, its public name, the prefecture it is in, its grain (hourly, or null for a blank unit that no station
--                     with a series contributes to), its coverage (the share of its allocated weight that lies on stations with a series, for demand and for PV), a label point and its polygon
--     pub.lens_frame  one frame per run, lens and variable (net, pv, demand): float16, hour-major, one column per unit in unit_index order, byte offset of hour h, column c is (h * n + c) * 2
-- A lens value is an ALLOCATION of estimated station values by public weights, never a measurement and never a municipal statistic; the build records its definitions, the residual line
-- (the stations in no unit, and the allocated weight on stations with no series) and the coverage level in metadata.build_definition (names lens_*). The allocation, the weights and the
-- checks are in dt/publish/lens.py; this file holds only the shape. Nothing here comes from the proprietary or validation schemas.
-- The tables are in db/pub/grants.yml (pub_tables, and `added`); both API roles get SELECT on them, as on every table of pub, and no write. They are classified in metadata.table_catalog
-- at the end of this file. A run does not need them to be served (the station frames are served without them); the lens routes answer 404 for a run that holds no lens.
-- No transaction control in this file: db/pub/apply_pub.py runs it with psql -1 together with its schema_migrations record.
-- Reversal (before a lens is loaded or relied on): REVOKE SELECT ON pub.lens_unit, pub.lens_frame FROM pub_api_ro, pub_api_internal;
--   DROP TABLE pub.lens_frame, pub.lens_unit;  DELETE FROM metadata.table_catalog WHERE schema_name = 'pub' AND table_name IN ('lens_unit', 'lens_frame');
--   DELETE FROM metadata.schema_migrations WHERE version = 'pub_009';

DO $$
BEGIN
  IF current_database() <> 'pgdt_pub' THEN
    RAISE EXCEPTION 'migrate_pub_009 refuses to run in database %: it runs only in pgdt_pub', current_database();
  END IF;
  IF to_regclass('metadata.table_catalog') IS NULL THEN
    RAISE EXCEPTION 'migrate_pub_009: metadata.table_catalog does not exist (migrate_pub_001 has not been applied)';
  END IF;
  IF to_regclass('pub.frames') IS NULL OR NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = 'pub' AND table_name = 'frames' AND column_name = 'variable') THEN
    RAISE EXCEPTION 'migrate_pub_009: migrate_pub_008 has not been applied (pub.frames has no variable column)';
  END IF;
  IF to_regclass('pub.lens_unit') IS NOT NULL OR to_regclass('pub.lens_frame') IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_pub_009: pub.lens_unit or pub.lens_frame already exists';
  END IF;
END $$;

SET ROLE pub_owner;

CREATE TABLE pub.lens_unit (
  run_id           text    NOT NULL,
  lens             text    NOT NULL CHECK (lens IN ('municipality', 'prefecture')),
  unit_index       integer NOT NULL CHECK (unit_index >= 0),           -- the unit's column in every frame of the lens
  unit_key         text    NOT NULL,                                   -- the municipality key (prefecture name and city name) or the two-digit prefecture code
  name_ja          text    NOT NULL,                                   -- public geography; there is no English name column: the page shows this name in both languages until the glossary has one
  parent           text,                                               -- the two-digit prefecture code of a municipality; null for a prefecture
  grain            text    CHECK (grain IN ('hourly')),       -- null: a blank unit (no station with a series contributes), never a zero
  coverage_demand  real    CHECK (coverage_demand BETWEEN 0 AND 1),    -- the share of the unit's allocated demand weight that lies on stations with a series; null when the unit has no weight
  coverage_pv      real    CHECK (coverage_pv BETWEEN 0 AND 1),
  centre_lon       double precision,
  centre_lat       double precision,
  geometry         jsonb,                                              -- GeoJSON, simplified with topology preserved; null for a unit the polygon file does not carry
  PRIMARY KEY (run_id, lens, unit_index),
  UNIQUE (run_id, lens, unit_key)
);

CREATE TABLE pub.lens_frame (
  run_id    text  NOT NULL,
  lens      text  NOT NULL CHECK (lens IN ('municipality', 'prefecture')),
  variable  text  NOT NULL CHECK (variable IN ('net', 'pv', 'demand')),
  frame     bytea NOT NULL,                                            -- float16 little-endian, hours x units, hour-major; NaN where the unit is blank
  PRIMARY KEY (run_id, lens, variable)
);
ALTER TABLE pub.lens_frame ALTER COLUMN frame SET STORAGE EXTERNAL;

COMMENT ON TABLE pub.lens_unit IS 'the units of a lens (municipality, prefecture): column, public name, grain, coverage, polygon; an allocation of station values, not a measurement';
COMMENT ON TABLE pub.lens_frame IS 'the frame of a lens and variable: hourly values per unit allocated from the station series by public weights; see dt/publish/lens.py';

RESET ROLE;

GRANT SELECT ON pub.lens_unit, pub.lens_frame TO pub_api_ro, pub_api_internal;

INSERT INTO metadata.table_catalog (schema_name, table_name, description, sensitivity, source)
VALUES ('pub', 'lens_unit', 'member-safe read model: the units of the municipality and prefecture lens (public names and boundaries, grain, coverage)', 'public', 'migrate_pub_009'),
       ('pub', 'lens_frame', 'member-safe read model: the hourly frame of a lens and variable, allocated from station values by public weights', 'public', 'migrate_pub_009');

-- closing assertions
DO $$
DECLARE
  bad text;
BEGIN
  IF (SELECT count(*) FROM metadata.table_catalog WHERE schema_name = 'pub' AND table_name IN ('lens_unit', 'lens_frame') AND sensitivity = 'public' AND source = 'migrate_pub_009') <> 2 THEN
    RAISE EXCEPTION 'migrate_pub_009: the catalogue rows of the two tables are not (pub, public) with this source';
  END IF;
  IF to_regclass('pub_internal.lens_unit') IS NOT NULL OR to_regclass('pub_internal.lens_frame') IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_pub_009: a lens table is in pub_internal';
  END IF;
  IF (SELECT array_agg(a.attname::text ORDER BY k.ord) FROM pg_constraint c JOIN LATERAL unnest(c.conkey) WITH ORDINALITY k(attnum, ord) ON true
        JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = k.attnum
       WHERE c.conrelid = 'pub.lens_unit'::regclass AND c.contype = 'p') IS DISTINCT FROM ARRAY['run_id', 'lens', 'unit_index']
     OR (SELECT array_agg(a.attname::text ORDER BY k.ord) FROM pg_constraint c JOIN LATERAL unnest(c.conkey) WITH ORDINALITY k(attnum, ord) ON true
          JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = k.attnum
         WHERE c.conrelid = 'pub.lens_frame'::regclass AND c.contype = 'p') IS DISTINCT FROM ARRAY['run_id', 'lens', 'variable'] THEN
    RAISE EXCEPTION 'migrate_pub_009: a primary key is not what the loader and the API read by';
  END IF;
  IF NOT (has_table_privilege('pub_api_ro', 'pub.lens_unit', 'SELECT') AND has_table_privilege('pub_api_ro', 'pub.lens_frame', 'SELECT')
          AND has_table_privilege('pub_api_internal', 'pub.lens_unit', 'SELECT') AND has_table_privilege('pub_api_internal', 'pub.lens_frame', 'SELECT')) THEN
    RAISE EXCEPTION 'migrate_pub_009: an API role cannot read a lens table';
  END IF;
  SELECT string_agg(r || ':' || t || ':' || p, ',') INTO bad
    FROM unnest(ARRAY['pub_api_ro', 'pub_api_internal', 'pub_log_w', 'pub_log_r']) r, unnest(ARRAY['pub.lens_unit', 'pub.lens_frame']) t,
         unnest(ARRAY['INSERT', 'UPDATE', 'DELETE', 'TRUNCATE', 'REFERENCES', 'TRIGGER']) p
   WHERE has_table_privilege(r, t, p);
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_pub_009: a role can write to a lens table (%)', bad;
  END IF;
  IF has_table_privilege('pub_log_w', 'pub.lens_unit', 'SELECT') OR has_table_privilege('pub_log_r', 'pub.lens_frame', 'SELECT') THEN
    RAISE EXCEPTION 'migrate_pub_009: a log role can read a lens table';
  END IF;
  IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = 'pub' AND table_name IN ('lens_unit', 'lens_frame')
                AND column_name IN ('validation_tier', 'series_basis', 'ineligible_reason', 'rank_eligible_strict', 'load_eligible', 'layer', 'station_key')) THEN
    RAISE EXCEPTION 'migrate_pub_009: a lens table carries a column of the validation tier, the engine layer or a station key';
  END IF;
END $$;
