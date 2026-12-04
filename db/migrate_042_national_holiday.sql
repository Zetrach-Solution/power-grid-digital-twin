-- migrate_042: public_data.national_holiday, the national-holiday calendar (the Data engineer's request, on the Lead's go, 2026-10-25)
--
-- Source: the Cabinet Office's syukujitsu.csv (Public Data License 1.0, compatible with CC BY 4.0; attribution required). The Data engineer's
-- loader replaces the whole table in one transaction from that file; the file itself stays untracked under data/calendar/cabinet_office/ and is
-- pinned in the manifest by the loader's PR. Validator label: observation (a calendar fact, no answer key).
--
-- What this creates, and nothing else:
--   public_data.national_holiday (holiday_date, name_ja, kind, source_id, source_sha256, load_batch_id, loaded_at), and its catalogue row
--   (usage `reference`, sensitivity `public`). No engine reads it: it is not a required input, and wiring it in is the estimation seat's call.
--   Grants nothing (the loader's role gets INSERT, DELETE and SELECT on it in the loader-role migration, later).
--
-- Columns.
--   holiday_date   the date, the key. The Holidays Act (1948-07-20) is the earliest a national holiday can be.
--   name_ja        the name as published, verbatim: a data value, not a label this project coined (docs/GLOSSARY.md covers terms in prose).
--   kind           national_holiday | substitute_holiday | citizens_holiday | special_by_act. The CSV labels a substitute holiday and an
--                  in-between day alike; the loader derives which is which from the Act (Art. 3(2) and 3(3)) and refuses a row neither rule
--                  explains. The 2019 enthronement days and the one-off ceremony days are special_by_act.
--   source_id      the metadata.source_catalog id of the file loaded.
--   source_sha256  the sha256 of the CSV loaded, 64 lowercase hex characters.
--   load_batch_id  the metadata.raw_ingestion id of the load. No foreign key: the loader deletes superseded batches of a source, and the
--                  calendar is replaced whole, so a key would only add an ordering to get wrong.
--   loaded_at      when the rows were written.
--
-- No transaction control in this file (governance/migration_engine_reads.py can rehearse it inside a rolled-back transaction); it creates only.
-- Reversal: DROP TABLE public_data.national_holiday; DELETE FROM metadata.table_catalog WHERE source = 'migrate_042';
--           DELETE FROM metadata.schema_migrations WHERE version = '042';

CREATE TABLE IF NOT EXISTS public_data.national_holiday (
  holiday_date   date    PRIMARY KEY CHECK (holiday_date >= DATE '1948-07-20'),
  name_ja        text    NOT NULL CHECK (btrim(name_ja) <> ''),
  kind           text    NOT NULL CHECK (kind IN ('national_holiday', 'substitute_holiday', 'citizens_holiday', 'special_by_act')),
  source_id      text    NOT NULL CHECK (btrim(source_id) <> ''),
  source_sha256  text    NOT NULL CHECK (source_sha256 ~ '^[0-9a-f]{64}$'),
  load_batch_id  bigint  NOT NULL,
  loaded_at      timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE public_data.national_holiday IS
  'Japanese national holidays from the Cabinet Office syukujitsu.csv (PDL 1.0, compatible with CC BY 4.0; attribution required). Replaced whole on each load. A calendar fact: not an answer key, not a required engine input. migrate_042.';
COMMENT ON COLUMN public_data.national_holiday.name_ja IS 'The holiday name as published, verbatim.';
COMMENT ON COLUMN public_data.national_holiday.kind IS 'national_holiday, substitute_holiday, citizens_holiday or special_by_act; derived by the loader from the Holidays Act, not published in the file.';
REVOKE ALL ON public_data.national_holiday FROM PUBLIC;

INSERT INTO metadata.table_catalog (schema_name, table_name, description, source, sensitivity, owner, usage)
VALUES ('public_data', 'national_holiday',
        'Japanese national holidays (Cabinet Office syukujitsu.csv, PDL 1.0 / CC BY 4.0, attribution required), replaced whole on each load. A calendar fact; no engine reads it.',
        'migrate_042', 'public', 'platform', 'reference')
ON CONFLICT (schema_name, table_name) DO NOTHING;

DO $$
BEGIN
  IF to_regclass('public_data.national_holiday') IS NULL THEN
    RAISE EXCEPTION 'migrate_042: public_data.national_holiday was not created';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM metadata.table_catalog WHERE schema_name = 'public_data' AND table_name = 'national_holiday' AND usage = 'reference') THEN
    RAISE EXCEPTION 'migrate_042: the catalogue row is missing or is not usage reference';
  END IF;
END $$;
