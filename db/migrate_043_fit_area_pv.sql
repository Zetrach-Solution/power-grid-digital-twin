-- migrate_043: public_data.fit_area_pv, solar PV in the FIT/FIP area tables of the Agency for Natural Resources and Energy (the Data engineer's request)
--
-- Source: ANRE's FIT/FIP "Table A" (by prefecture) and "Table B" (by municipality), solar PV columns only, one workbook per quarter-end (2017-06 to
-- 2026-03). The C table on the same page is an examiner statistic and is never fetched. Validator label: observation. The loader is
-- dt/ingest/fit_area_tables.py (the Data engineer's branch data-engineer/fit-area-tables); the column list below is its COLUMNS_SQL, and it
-- creates nothing: it refuses if this table is absent.
--
-- What this creates, and nothing else: public_data.fit_area_pv and its catalogue row (usage `reference`, sensitivity `public`). No engine
-- reads it. It grants nothing: public_data's default privileges already give some roles access (as with migrate_042), and the loader's
-- DELETE, INSERT and SELECT are stated explicitly in the loader-role migration.
--
-- One row per quarter-end, table, area, measure, quantity and size band, about 2.8 million rows for the 33 readable quarters.
--   snapshot_end    the quarter's last day.
--   table_code      A (by prefecture) or B (by municipality).
--   area_label_ja   the row label verbatim. In Table B the label carries its prefecture ("Tokyo-to Fuchu-shi" against "Hiroshima-ken Fuchu-shi", in
--                   Japanese), so it is unique within a sheet without a code. A label is not a stable place across quarters (municipalities merge and
--                   change status); mapping labels to municipality codes is a later, derived table.
--   prefecture_ja   derived by the loader (stated processing): for Table B the Table A prefecture name the label starts with (the longest match), for
--                   Table A the label itself, for a total row its own label (a total belongs to no prefecture). Outside the key.
--   is_total        the row is the national total.
--   measure         installed_new | installed_transferred | certified_new.
--   quantity        count | capacity_kw.
--   size_band       lt10kw, lt10kw_with_onsite_generation, ge10kw, ge10kw_lt50kw, ge50kw_lt500kw, ge500kw_lt1000kw, ge1000kw_lt2000kw, ge2000kw.
--   of_which        the value is part of another row's value; never sum it with that row. It is true exactly for the six bands lt10kw_with_onsite_generation
--                   and the five 10 kW-and-over bands; the CHECK binds the flag to the band.
--   value           as the workbook holds it, unrounded; not negative.
--   source_file, source_sha256 (64 lowercase hex), load_batch_id (metadata.raw_ingestion; no foreign key, as in migrate_042), loaded_at.
-- Provenance note: the 2017-06 file already carries post-2018 municipality names, so it looks regenerated after first publication; read that
-- quarter's municipal rows with that in mind.
--
-- No transaction control in this file (governance/migration_engine_reads.py can rehearse it inside a rolled-back transaction); it creates only.
-- Reversal: DROP TABLE public_data.fit_area_pv; DELETE FROM metadata.table_catalog WHERE source = 'migrate_043';
--           DELETE FROM metadata.schema_migrations WHERE version = '043';

CREATE TABLE IF NOT EXISTS public_data.fit_area_pv (
  snapshot_end   date    NOT NULL,
  table_code     text    NOT NULL CHECK (table_code IN ('A', 'B')),
  area_label_ja  text    NOT NULL CHECK (btrim(area_label_ja) <> ''),
  prefecture_ja  text    NOT NULL CHECK (btrim(prefecture_ja) <> ''),
  is_total       boolean NOT NULL,
  measure        text    NOT NULL CHECK (measure IN ('installed_new', 'installed_transferred', 'certified_new')),
  quantity       text    NOT NULL CHECK (quantity IN ('count', 'capacity_kw')),
  size_band      text    NOT NULL CHECK (size_band IN ('lt10kw', 'lt10kw_with_onsite_generation', 'ge10kw', 'ge10kw_lt50kw', 'ge50kw_lt500kw',
                                                       'ge500kw_lt1000kw', 'ge1000kw_lt2000kw', 'ge2000kw')),
  of_which       boolean NOT NULL,
  value          double precision NOT NULL CHECK (value >= 0),
  source_file    text    NOT NULL CHECK (btrim(source_file) <> ''),
  source_sha256  text    NOT NULL CHECK (source_sha256 ~ '^[0-9a-f]{64}$'),
  load_batch_id  bigint  NOT NULL,
  loaded_at      timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (snapshot_end, table_code, area_label_ja, measure, quantity, size_band),
  CONSTRAINT fit_area_pv_of_which_is_the_band CHECK (of_which = (size_band IN ('lt10kw_with_onsite_generation', 'ge10kw_lt50kw', 'ge50kw_lt500kw',
                                                                               'ge500kw_lt1000kw', 'ge1000kw_lt2000kw', 'ge2000kw')))
);
COMMENT ON TABLE public_data.fit_area_pv IS
  'ANRE FIT/FIP solar PV by area (Tables A by prefecture and B by municipality), one row per quarter-end, table, area, measure, quantity and size band. Values as the workbook holds them; a row with of_which is part of another value and is never summed with it. A label is not a stable place across quarters. The 2017-06 file carries post-2018 names. Observation (public statistics); not an answer key, not an engine input. migrate_043.';
COMMENT ON COLUMN public_data.fit_area_pv.area_label_ja IS 'The row label as published; in Table B it starts with the prefecture name.';
COMMENT ON COLUMN public_data.fit_area_pv.prefecture_ja IS 'Derived by the loader: Table B, the prefecture name the label starts with; Table A, the label; a total row, its own label.';
COMMENT ON COLUMN public_data.fit_area_pv.of_which IS 'True exactly for the six bands that are part of another row''s value; never sum such a row with its parent.';
REVOKE ALL ON public_data.fit_area_pv FROM PUBLIC;

INSERT INTO metadata.table_catalog (schema_name, table_name, description, source, sensitivity, owner, usage)
VALUES ('public_data', 'fit_area_pv',
        'ANRE FIT/FIP solar PV by prefecture (Table A) and municipality (Table B), per quarter-end, measure and size band, as published. Observation; no engine reads it. A label is not a stable place across quarters.',
        'migrate_043', 'public', 'platform', 'reference')
ON CONFLICT (schema_name, table_name) DO NOTHING;

DO $$
BEGIN
  IF to_regclass('public_data.fit_area_pv') IS NULL THEN
    RAISE EXCEPTION 'migrate_043: public_data.fit_area_pv was not created';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM metadata.table_catalog WHERE schema_name = 'public_data' AND table_name = 'fit_area_pv' AND usage = 'reference') THEN
    RAISE EXCEPTION 'migrate_043: the catalogue row is missing or is not usage reference';
  END IF;
END $$;
