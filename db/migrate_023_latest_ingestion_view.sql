-- migrate_023: the latest load of each table, readable without the metadata schema (IWA-79, 2026-09-12)
--
-- Why. dt.registry.runs records, for every input a run reads, the latest successful
-- load into it (_latest_load), taken from metadata.raw_ingestion. The estimation
-- scientist registers its own runs (migrate_019, IWA-75), but migrate_018 keeps the
-- metadata schema outside that role, as a recorded decision. So a run could not be
-- registered as pgdt_estimation (PR #27). Granting the schema would undo that
-- decision to reach four columns of one table. This view exposes exactly what
-- registration reads: for each target table and source, the time of the latest
-- successful load. Not the loader script, the commit, the load spec, the notes, or
-- who loaded it.
--
-- The view belongs to the role that applies migrations, so it reads raw_ingestion
-- with that role's rights. pgdt_estimation needs, and gets, no privilege on metadata.
-- lab_data's default privileges may also give the view to the other roles that read
-- lab_data; its four columns hold names and times, no data values.
--
-- What this adds, and nothing else:
--   lab_data.latest_ingestion (target_schema, target_table, source_id, loaded_at)
--   SELECT on it for pgdt_estimation and pgdt_platform, where those roles exist.
-- dt/registry/runs.py reads it in the same change.
--
-- The checks that come with it, in governance/role_probes.py:
--   pgdt_estimation reads lab_data.latest_ingestion;
--   pgdt_estimation is still refused metadata.raw_ingestion.
--
-- Reversal:
--   DROP VIEW IF EXISTS lab_data.latest_ingestion;
--   and point _latest_load in dt/registry/runs.py back at metadata.raw_ingestion.

CREATE OR REPLACE VIEW lab_data.latest_ingestion AS
SELECT target_schema, target_table, source_id, max(loaded_at) AS loaded_at
  FROM metadata.raw_ingestion
 WHERE coalesce(status, 'success') = 'success'
 GROUP BY target_schema, target_table, source_id;

COMMENT ON VIEW lab_data.latest_ingestion IS
  'Latest successful load per target table and source, from metadata.raw_ingestion. Read by dt.registry.runs so a run can be registered without the metadata schema. migrate_023, IWA-79.';

DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'pgdt_estimation') THEN
    GRANT SELECT ON lab_data.latest_ingestion TO pgdt_estimation;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'pgdt_platform') THEN
    GRANT SELECT ON lab_data.latest_ingestion TO pgdt_platform;
  END IF;
END $$;
