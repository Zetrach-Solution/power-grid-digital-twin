-- migrate_pub_002: the read models the API serves (decision 0033, design note sections 2, 3, 13 and 14)
--
-- Hand-written. Two schemas, by who may see them (Lead ruling 2026-10-22, defence in depth enforced by the database, not only by the middleware):
--   pub           member-safe columns and tables, readable by pub_api_ro.
--   pub_internal  everything that can single out a held-back station: validation tier, series basis, reasons, the strict ranking and eligibility,
--                 the basis marker, the load headroom and the internal opening finding. Readable only by pub_api_internal (migrate_pub_003).
-- Every table carries run_id (the estimate run it was built from) and has it in the primary key, so two runs can sit side by side and the API
-- names the one it serves. The tables are created empty; the build (dbt models and the build-computed values) fills them.
-- Series are float16 bytea with STORAGE EXTERNAL, so a slice of 8,760 hours is read without un-compressing the whole value.
-- The lists of tables are the ones in db/pub/grants.yml (pub_tables, pub_internal_tables); a unit test keeps them equal. Every table is also
-- classified in metadata.table_catalog at the end of this file (pub: public, pub_internal: lab).
-- pub.station_rank holds the ranks among the MEMBER set only; the strict set's ranks are pub_internal.station_rank_strict. Otherwise the stations
-- that have a rank row would separate the validated ones.
-- pub.station_headroom is reverse-flow only; load headroom is pub_internal.headroom_load. The layer (z1, z1s, z2) is pub_internal only: telling z1 from the
-- rest is the basis marker by another name (Lead ruling on #810).
-- No transaction control in this file: db/pub/apply_pub.py runs it with psql -1 together with its schema_migrations record, so a failure rolls both
-- back. Nothing here comes from the proprietary or validation schemas, and no column holds a maximum or a rank of headroom.
-- Reversal (before any build has filled them): DROP each table of pub and pub_internal;  DELETE FROM metadata.schema_migrations WHERE version = 'pub_002';

DO $$
BEGIN
  IF current_database() <> 'pgdt_pub' THEN
    RAISE EXCEPTION 'migrate_pub_002 refuses to run in database %: it runs only in pgdt_pub', current_database();
  END IF;
  IF to_regnamespace('pub') IS NULL OR to_regnamespace('pub_internal') IS NULL THEN
    RAISE EXCEPTION 'migrate_pub_002: schema pub or pub_internal does not exist (migrate_pub_001 has not been applied)';
  END IF;
END $$;

SET ROLE pub_owner;

-- ---- schema pub: member-safe ------------------------------------------------------------------------------------------------------------------

CREATE TABLE pub.area (
  run_id       text NOT NULL,
  utility      text NOT NULL,
  name_en      text NOT NULL,
  name_ja      text NOT NULL,
  north_south  smallint NOT NULL,
  PRIMARY KEY (run_id, utility)
);

CREATE TABLE pub.station (
  run_id                text NOT NULL,
  station_key           text NOT NULL,                  -- the register key (kind 'master'), utility:station_id
  utility               text NOT NULL,
  name                  text NOT NULL,
  municipality          text,
  capacity_mw           real CHECK (capacity_mw > 0),   -- C: the operating capacity (opcap_mva read as MW), the disclosure gate's floor input
  capacity_source       text,                           -- the register field C was read from
  rank_eligible_member  boolean NOT NULL DEFAULT false, -- own series and no FY2024 hour of total demand below zero; validated stations stay in; served as rankEligible
  reverse_eligible      boolean NOT NULL DEFAULT false, -- layers z1, z1s and z2, with a capacity
  PRIMARY KEY (run_id, station_key)
);

CREATE TABLE pub.service_area (
  run_id       text NOT NULL,
  station_key  text NOT NULL,
  geometry     jsonb NOT NULL,                          -- GeoJSON, simplified with topology preserved; the tolerance is in metadata.build_definition
  label_lon    double precision,
  label_lat    double precision,
  frame_col    integer,                                 -- the unit column in the frame file
  PRIMARY KEY (run_id, station_key)
);

CREATE TABLE pub.station_mean (
  run_id       text NOT NULL,
  station_key  text NOT NULL,
  mean_net_mw  real NOT NULL,
  mean_pv_mw   real NOT NULL,
  PRIMARY KEY (run_id, station_key)
);

CREATE TABLE pub.station_series (
  run_id       text NOT NULL,
  station_key  text NOT NULL,
  net          bytea NOT NULL CHECK (length(net)   = 8760 * 2),    -- float16, 8,760 hours
  gross        bytea NOT NULL CHECK (length(gross) = 8760 * 2),
  pv           bytea NOT NULL CHECK (length(pv)    = 8760 * 2),
  PRIMARY KEY (run_id, station_key)
);
ALTER TABLE pub.station_series ALTER COLUMN net   SET STORAGE EXTERNAL;
ALTER TABLE pub.station_series ALTER COLUMN gross SET STORAGE EXTERNAL;
ALTER TABLE pub.station_series ALTER COLUMN pv    SET STORAGE EXTERNAL;

CREATE TABLE pub.station_typical (                      -- the definition of hourly_export.py: Saturday and Sunday are the weekend, holidays count as weekdays
  run_id       text NOT NULL,
  station_key  text NOT NULL,
  month        smallint NOT NULL CHECK (month BETWEEN 1 AND 12),
  daytype      text NOT NULL CHECK (daytype IN ('weekday', 'weekend')),
  net          real[] NOT NULL CHECK (cardinality(net)   = 24),
  gross        real[] NOT NULL CHECK (cardinality(gross) = 24),
  pv           real[] NOT NULL CHECK (cardinality(pv)    = 24),
  PRIMARY KEY (run_id, station_key, month, daytype)
);

CREATE TABLE pub.area_series (
  run_id          text NOT NULL,
  utility         text NOT NULL,
  net_mw          bytea NOT NULL CHECK (length(net_mw) = 8760 * 2),
  reference_mean  real,
  relative_ok     boolean NOT NULL,
  PRIMARY KEY (run_id, utility)
);
ALTER TABLE pub.area_series ALTER COLUMN net_mw SET STORAGE EXTERNAL;

CREATE TABLE pub.frames (                               -- the lead view's frame file as one value, for Range reads
  run_id        text PRIMARY KEY,
  frame         bytea NOT NULL,
  column_order  text[] NOT NULL
);
ALTER TABLE pub.frames ALTER COLUMN frame SET STORAGE EXTERNAL;

CREATE TABLE pub.product_copy (                         -- key namespaced by file stem (shell.headline)
  run_id    text NOT NULL,
  key       text NOT NULL,
  lang      text NOT NULL CHECK (lang IN ('en', 'ja')),
  text      text NOT NULL,
  PRIMARY KEY (run_id, key, lang)
);

CREATE TABLE pub.key_number (
  run_id       text NOT NULL,
  key          text NOT NULL,
  value        text NOT NULL,
  unit         text,
  file_sha256  text NOT NULL,                             -- of docs/key_numbers.json at build time
  PRIMARY KEY (run_id, key)
);

CREATE TABLE pub.finding (                              -- build-computed values on the MEMBER set: the opening finding, peak-finder hours, landmarks
  run_id  text NOT NULL,
  key     text NOT NULL,
  body    jsonb NOT NULL,
  PRIMARY KEY (run_id, key)
);

CREATE TABLE pub.station_rank (                         -- per station of the MEMBER set, its rank among that set in its area for each hour (smallint, 8,760 values)
  run_id       text NOT NULL,
  station_key  text NOT NULL,
  rank         bytea NOT NULL CHECK (length(rank) = 8760 * 2),
  PRIMARY KEY (run_id, station_key)
);
ALTER TABLE pub.station_rank ALTER COLUMN rank SET STORAGE EXTERNAL;

CREATE TABLE pub.station_headroom (                     -- reverse-flow headroom, the data layer's record per station (Product Engineer commit 4bfb7e3)
  run_id              text NOT NULL,
  station_key         text NOT NULL,
  kind                text NOT NULL CHECK (kind = 'reverse'),
  capacity_mw         real,
  capacity_source     text,
  reached90           real,                                -- the level reached in at least 90% of the hours, floored at 0; null with no capacity
  exceeds_capacity    boolean,
  long_feeder_likely  boolean,                             -- equivalent territory radius at or above the named build threshold; its absence is no clearance
  median              real,
  hours_above         integer,
  lowest_hour         integer CHECK (lowest_hour BETWEEN 0 AND 8759),
  lowest_value        real,
  duration_curve      bytea,                               -- sorted hours, float16
  member_reason       text CHECK (member_reason IN ('noOwnSeries', 'negativeDemand')),   -- present only where the value is absent
  as_of               date NOT NULL,
  claim_id            text NOT NULL,
  PRIMARY KEY (run_id, station_key, kind)
);
ALTER TABLE pub.station_headroom ALTER COLUMN duration_curve SET STORAGE EXTERNAL;

-- ---- schema pub_internal: anything that can single out a held-back station ----------------------------------------------------------------------

CREATE TABLE pub_internal.station_internal (
  run_id                text NOT NULL,
  station_key           text NOT NULL,
  validation_tier       text CHECK (validation_tier IN ('T1', 'T2', 'T3')),
  layer                 text CHECK (layer IN ('z1', 'z1s', 'z2')),   -- z1 tells a station with a published flow from the rest: the basis marker by another name
  series_basis          text,
  ineligible_reason     text,
  rank_eligible_strict  boolean NOT NULL DEFAULT false,   -- the strict rule: validated (T1) stations out
  load_eligible         boolean NOT NULL DEFAULT false,   -- layer z1 only, with a capacity; tells z1 from the rest
  PRIMARY KEY (run_id, station_key)
);

CREATE TABLE pub_internal.station_rank_strict (          -- ranks among the STRICT set
  run_id       text NOT NULL,
  station_key  text NOT NULL,
  rank         bytea NOT NULL CHECK (length(rank) = 8760 * 2),
  PRIMARY KEY (run_id, station_key)
);
ALTER TABLE pub_internal.station_rank_strict ALTER COLUMN rank SET STORAGE EXTERNAL;

CREATE TABLE pub_internal.headroom_load (                -- load headroom: C minus net flow; z1 only
  run_id              text NOT NULL,
  station_key         text NOT NULL,
  capacity_mw         real,
  capacity_source     text,
  reached90           real,
  exceeds_capacity    boolean,
  long_feeder_likely  boolean,
  median              real,
  hours_above         integer,
  lowest_hour         integer CHECK (lowest_hour BETWEEN 0 AND 8759),
  lowest_value        real,
  duration_curve      bytea,
  as_of               date NOT NULL,
  claim_id            text NOT NULL,
  PRIMARY KEY (run_id, station_key)
);
ALTER TABLE pub_internal.headroom_load ALTER COLUMN duration_curve SET STORAGE EXTERNAL;

CREATE TABLE pub_internal.headroom_flags (               -- the basis marker and the full reason for a station and kind
  run_id       text NOT NULL,
  station_key  text NOT NULL,
  kind         text NOT NULL CHECK (kind IN ('load', 'reverse')),
  basis        text,
  reason       text CHECK (reason IN ('no-published-flow', 'no-capacity', 'series-shared', 'negative-demand')),
  PRIMARY KEY (run_id, station_key, kind)
);

CREATE TABLE pub_internal.finding (                      -- build values on the STRICT set: the internal opening finding
  run_id  text NOT NULL,
  key     text NOT NULL,
  body    jsonb NOT NULL,
  PRIMARY KEY (run_id, key)
);

-- ---- the classification of every table (C28's question, answered in this database) ------------------------------------------------------------

INSERT INTO metadata.table_catalog (schema_name, table_name, description, sensitivity, source)
SELECT n.nspname, c.relname,
       CASE n.nspname WHEN 'pub' THEN 'member-safe read model, served to the member and internal views'
                      ELSE 'can single out a held-back station: served to the internal view only' END,
       CASE n.nspname WHEN 'pub' THEN 'public' ELSE 'lab' END,
       'migrate_pub_002'
  FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
 WHERE n.nspname IN ('pub', 'pub_internal') AND c.relkind = 'r'
 ORDER BY 1, 2;

RESET ROLE;
