-- migrate_076: the publication cadence of each table a scheduled loader writes, in the catalogue (issue #743, data-platform plan P1)
--
-- Why. The public-data loaders run as Airflow DAGs, one per source family (orchestration/pgdt_loaders.py). Each DAG looks every day, and its first
-- task asks dt/ingest/cadence.py whether the run loads, from metadata.table_catalog.update_freq of the tables the family writes. The cadence is
-- written here, once: no DAG file and no module holds it. Until now update_freq was free text (Japanese words, or nothing), which no program reads.
--
-- The words (dt/ingest/cadence.py CADENCES): daily | monthly | quarterly | yearly in <Month> | irregular | once. `irregular` and `once` never load
-- by the clock: a manual run of the DAG loads them. A table's cadence is its publisher's, as each loader's docstring states it:
--   public_data.jepx_spot             yearly in April    one file per fiscal year (spot_summary_<FY>.csv), complete once the year has ended
--   public_data.national_holiday      yearly in March    the Cabinet Office adds a year to syukujitsu.csv each February
--   public_data.fit_area_pv           quarterly          ANRE's area tables, one workbook per quarter-end
--   public_data.meti_demand_stats     monthly            the electric power survey statistics (the catalogue's earlier word was monthly)
--   public_data.flow_measured         irregular          the utilities' fiscal-year files, each year declared and held by the project lead's ruling
--                                                       (data/flow_sources.yaml `hold`), never on a date
--   public_data.fit_setsubi_pv        irregular          the per-facility list is live, revised without a schedule
--   public_data.msm_weather           irregular          the held MSM-GPV range (FY2024); a new range is a decision, not a date
--   public_data.chugoku_syscapa,
--   public_data.haihen_capacity,
--   public_data.official_haihen_roster,
--   public_data.tepco_yosochoryu_ss,
--   public_data.tepco_yosochoryu_line irregular          the utilities' capacity lists and rosters, revised without notice
--   public_data.census_mesh_1km,
--   public_data.econ_census_mesh_1km,
--   public_data.climate_mesh_1km      once               one edition each (the 2020 census, the 2021 economic census, the climate normals)
--
-- What it writes. For each table that exists here: its update_freq, and nothing else of a row that is already in the catalogue (ON CONFLICT updates
-- update_freq and updated_at alone, so sensitivity, usage and the rest stay as they are). A table with no row gets one, sensitivity public, owner
-- platform, source migrate_076. A table that does not exist on this server gets no row (a NOTICE says so), and its DAG's first task is red until
-- it does. The column's comment names the words. Nothing is created, dropped or granted.
--
-- It runs on pgdt-db and nowhere else (the frozen baseline is never written). No transaction control in this file: apply_migrations.py runs it in
-- one transaction with its ledger row.
-- Reversal: DELETE FROM metadata.table_catalog WHERE source = 'migrate_076'; for the other rows, update_freq to its earlier value (git history of
--           the migration that wrote the row); DELETE FROM metadata.schema_migrations WHERE version = '076';

-- 0. the refusal: only the development server
DO $$
DECLARE
  got text;
BEGIN
  SELECT system_identifier::text INTO got FROM pg_control_system();
  IF got IS DISTINCT FROM '7715257019992313899' THEN
    RAISE EXCEPTION 'migrate_076 refuses to run: this server''s system_identifier is % and pgdt-db''s is 7715257019992313899.', got;
  END IF;
END $$;

SET LOCAL lock_timeout = '10s';

-- 1. the cadences, each asserted once written
DO $$
DECLARE
  w record;
BEGIN
  FOR w IN SELECT * FROM (VALUES
    ('public_data', 'jepx_spot',             'yearly in April', 'JEPX day-ahead spot market summary, per 30-minute slot and price area'),
    ('public_data', 'national_holiday',      'yearly in March', 'Japanese national holidays, from the Cabinet Office list'),
    ('public_data', 'fit_area_pv',           'quarterly',       'Solar PV columns of ANRE''s FIT/FIP area tables, by prefecture and municipality'),
    ('public_data', 'meti_demand_stats',     'monthly',         'Electricity demand and PV reverse flow by municipality, METI electric power survey statistics'),
    ('public_data', 'flow_measured',         'irregular',       'The utilities'' published hourly power-flow records, value for value'),
    ('public_data', 'fit_setsubi_pv',        'irregular',       'FIT business-plan certifications, one row per facility'),
    ('public_data', 'msm_weather',           'irregular',       'JMA MSM-GPV weather at the held sites'),
    ('public_data', 'chugoku_syscapa',       'irregular',       'Chugoku''s published available-capacity list, every winding'),
    ('public_data', 'haihen_capacity',       'irregular',       'Distribution-substation operating capacity'),
    ('public_data', 'official_haihen_roster','irregular',       'Kansai''s published available-capacity roster'),
    ('public_data', 'tepco_yosochoryu_ss',   'irregular',       'TEPCO''s published expected-flow list, substations'),
    ('public_data', 'tepco_yosochoryu_line', 'irregular',       'TEPCO''s published expected-flow list, lines'),
    ('public_data', 'census_mesh_1km',       'once',            '2020 Population Census, population and households by 1 km mesh'),
    ('public_data', 'econ_census_mesh_1km',  'once',            'Economic Census for Business Activity by 1 km mesh'),
    ('public_data', 'climate_mesh_1km',      'once',            'Climate normals by 1 km mesh (National Land Numerical Information G02)')
  ) AS t(schema_name, table_name, cadence, description)
  LOOP
    IF to_regclass(format('%I.%I', w.schema_name, w.table_name)) IS NULL THEN
      RAISE NOTICE 'migrate_076: %.% does not exist here; no catalogue row', w.schema_name, w.table_name;
    ELSE
      INSERT INTO metadata.table_catalog (schema_name, table_name, description, source, sensitivity, update_freq, owner)
      VALUES (w.schema_name, w.table_name, w.description, 'migrate_076', 'public', w.cadence, 'platform')
      ON CONFLICT (schema_name, table_name) DO UPDATE SET update_freq = EXCLUDED.update_freq, updated_at = now();
      -- the assertion: the row now carries its cadence
      IF NOT EXISTS (SELECT 1 FROM metadata.table_catalog c
                     WHERE c.schema_name = w.schema_name AND c.table_name = w.table_name AND c.update_freq = w.cadence) THEN
        RAISE EXCEPTION 'migrate_076: %.% does not carry its cadence % in metadata.table_catalog', w.schema_name, w.table_name, w.cadence;
      END IF;
    END IF;
  END LOOP;
END $$;

COMMENT ON COLUMN metadata.table_catalog.update_freq IS
  'The publisher''s cadence. For a table a scheduled loader writes, one of: daily, monthly, quarterly, yearly in <Month>, irregular, once (dt/ingest/cadence.py reads it; migrate_076). Other rows keep free text.';
