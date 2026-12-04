-- migrate_056: lab_data.estimation_run.persist_record: what a run's rows contain, recorded when they are persisted (2026-11-23)
--
-- Why. C15 (dt/publish/gen_key_numbers.py --check) counted stations, runs and the source mix by scanning lab_data.estimated_demand_fy2024 (about 55 million rows:
-- 19 s + 7 s + 2 s + 19 s of its 56 s in CI). Those figures are properties of a run's rows, known the moment persist writes them. Discipline 5: derived quantities
-- are computed and recorded, never configured. So pipelines/persist_stage2_fy2024.py records them in the same transaction as the rows (a new column here), C15 reads
-- the record, and the full recomputation from the rows moves to the full tier (dt/registry/run_record.py compare()), where it must equal the record.
--
-- The record (jsonb): {"fiscal_year": 2024, "stations": N, "rows": N, "by_src": {"<src>": [["<utility>", "<station_id>"], ...]}, "recorded_by": "..."}.
-- The station lists are kept (not only the counts) because the register bridge (the 5,968 headline) joins them to validation.station_key_map live: a record of the
-- bridged count would go stale when the key map moves; the lists do not. Nothing in it is an estimate value, a measured flow or an examiner statistic: it counts
-- the rows of the estimate that was written. The column is additive and nothing reads it but C15 and the full-tier comparison.
--
-- This file ADDS the column and BACKFILLS it once, from the rows now in the table, for the runs that have rows in lab_data.estimated_demand_fy2024. The backfill
-- uses the same grouping as C15's old queries (max(src) per station; one count per row), and is shown equal to a fresh computation run by run by
-- dt/registry/run_record.py compare(). Idempotent: the column is added IF NOT EXISTS and only a NULL record is filled. pgdt-db only (system_identifier pin).
--
-- Lock footprint: the one scan first (no lock on estimation_run), then the ACCESS EXCLUSIVE section (column, comment, update, check) for seconds, with lock_timeout 10 s.
--
-- Reversal: ALTER TABLE lab_data.estimation_run DROP COLUMN persist_record; DELETE FROM metadata.schema_migrations WHERE version = '056'.

DO $$
DECLARE
  got text;
BEGIN
  SELECT system_identifier::text INTO got FROM pg_control_system();
  IF got IS DISTINCT FROM '7652183840304943142' THEN
    RAISE EXCEPTION 'migrate_056 refuses to run: this server''s system_identifier is % and pgdt-db''s is 7652183840304943142.', got;
  END IF;
END $$;

-- one row per (run, utility, station): the same grouping the old C15 queries used
CREATE TEMP TABLE _persist_g ON COMMIT DROP AS
  SELECT run_id, utility, station_id, coalesce(max(src), '') AS src, count(*) AS n
    FROM lab_data.estimated_demand_fy2024
   GROUP BY run_id, utility, station_id;

-- the record of each run, built from that (still no lock on estimation_run)
CREATE TEMP TABLE _persist_rec ON COMMIT DROP AS
WITH s AS (
  SELECT run_id, src, jsonb_agg(jsonb_build_array(utility, station_id) ORDER BY utility, station_id) AS ids, count(*) AS k, sum(n) AS n
    FROM _persist_g GROUP BY run_id, src
), r AS (
  SELECT run_id, sum(k) AS stations, sum(n) AS rows, jsonb_object_agg(src, ids) AS by_src FROM s GROUP BY run_id
)
SELECT * FROM r;

-- Lock order (the Lead's review of #1762): ALTER TABLE takes ACCESS EXCLUSIVE on lab_data.estimation_run until COMMIT, so everything slow is done BEFORE it.
-- The scan above reads only the estimate (lab_data.estimated_demand, ACCESS SHARE) and takes no lock on estimation_run. From here to COMMIT the file
-- adds a column and updates about ten rows: seconds. lock_timeout makes it fail rather than queue behind a long reader and block every reader after it.
SET LOCAL lock_timeout = '10s';
ALTER TABLE lab_data.estimation_run ADD COLUMN IF NOT EXISTS persist_record jsonb;
COMMENT ON COLUMN lab_data.estimation_run.persist_record IS
  'What the run''s rows contain, written by persist in the transaction that writes them: stations, rows and the stations by source layer. Read by C15; the full tier compares it with a fresh count of the rows (dt/registry/run_record.py). migrate_056.';

UPDATE lab_data.estimation_run e
   SET persist_record = jsonb_build_object('fiscal_year', 2024, 'stations', r.stations, 'rows', r.rows, 'by_src', r.by_src,
                                           'recorded_by', 'migrate_056 backfill')
  FROM _persist_rec r
 WHERE e.run_id = r.run_id AND e.persist_record IS NULL;

DO $$
DECLARE
  missing text;
BEGIN
  SELECT string_agg(DISTINCT g.run_id, ', ') INTO missing
    FROM _persist_g g LEFT JOIN lab_data.estimation_run e ON e.run_id = g.run_id
   WHERE e.persist_record IS NULL;
  IF missing IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_056: run(s) with rows in lab_data.estimated_demand_fy2024 have no lab_data.estimation_run row to carry the record: %', missing;
  END IF;
END $$;
