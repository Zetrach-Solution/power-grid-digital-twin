-- migrate_pub_008: pub.frames holds one frame per run AND variable (net, pv, demand), so the station map can show all four layers
--
-- Hand-written. Until now pub.frames held one row per run: the net-flow frame. Stage 1 of the demo needs PV and gross demand as station frames of the same shape,
-- so the table is keyed by (run_id, variable). The existing rows are the net frames and become variable = 'net'; nothing else about them changes (same bytes, same
-- column order, same build definitions, same ETag). No table is added and no grant is touched: the table keeps its table-level SELECT for the two API roles, so a new column is read the same way.
-- Every reader of pub.frames must now name the variable (dt/api/store.py and db/pub/load_frames.py do): a reader that grouped by run alone would find three rows.
-- The column has no default after the backfill, so a loader that does not name the variable fails instead of writing a net frame by accident.
-- No transaction control in this file: db/pub/apply_pub.py runs it with psql -1 together with its schema_migrations record.
-- Reversal (only while no pv or demand frame is loaded): DELETE FROM pub.frames WHERE variable <> 'net'; ALTER TABLE pub.frames DROP CONSTRAINT frames_pkey;
--   ALTER TABLE pub.frames DROP COLUMN variable; ALTER TABLE pub.frames ADD PRIMARY KEY (run_id);  DELETE FROM metadata.schema_migrations WHERE version = 'pub_008';

DO $$
BEGIN
  IF current_database() <> 'pgdt_pub' THEN
    RAISE EXCEPTION 'migrate_pub_008 refuses to run in database %: it runs only in pgdt_pub', current_database();
  END IF;
  IF to_regclass('pub.frames') IS NULL THEN
    RAISE EXCEPTION 'migrate_pub_008: pub.frames does not exist (migrate_pub_002 has not been applied)';
  END IF;
  IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = 'pub' AND table_name = 'frames' AND column_name = 'variable') THEN
    RAISE EXCEPTION 'migrate_pub_008: pub.frames already has a variable column';
  END IF;
END $$;

ALTER TABLE pub.frames ADD COLUMN variable text NOT NULL DEFAULT 'net' CHECK (variable IN ('net', 'pv', 'demand'));
ALTER TABLE pub.frames ALTER COLUMN variable DROP DEFAULT;
ALTER TABLE pub.frames DROP CONSTRAINT frames_pkey;
ALTER TABLE pub.frames ADD CONSTRAINT frames_pkey PRIMARY KEY (run_id, variable);
COMMENT ON COLUMN pub.frames.variable IS 'which series the frame holds: net (net flow), pv (PV generation) or demand (gross demand); the same units, floor and grain in all three';

-- closing assertions
DO $$
DECLARE
  bad text;
BEGIN
  IF EXISTS (SELECT 1 FROM pub.frames WHERE variable <> 'net') THEN
    RAISE EXCEPTION 'migrate_pub_008: a frame other than net exists before any was loaded';
  END IF;
  IF (SELECT array_agg(a.attname::text ORDER BY k.ord) FROM pg_constraint c JOIN LATERAL unnest(c.conkey) WITH ORDINALITY k(attnum, ord) ON true
        JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = k.attnum
       WHERE c.conrelid = 'pub.frames'::regclass AND c.contype = 'p') IS DISTINCT FROM ARRAY['run_id', 'variable'] THEN
    RAISE EXCEPTION 'migrate_pub_008: the primary key of pub.frames is not (run_id, variable)';
  END IF;
  IF (SELECT column_default FROM information_schema.columns WHERE table_schema = 'pub' AND table_name = 'frames' AND column_name = 'variable') IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_pub_008: the variable column still has a default';
  END IF;
  IF NOT (has_table_privilege('pub_api_ro', 'pub.frames', 'SELECT') AND has_table_privilege('pub_api_internal', 'pub.frames', 'SELECT')) THEN
    RAISE EXCEPTION 'migrate_pub_008: an API role lost SELECT on pub.frames';
  END IF;
  SELECT string_agg(r || ':' || p, ',') INTO bad FROM unnest(ARRAY['pub_api_ro', 'pub_api_internal']) r, unnest(ARRAY['INSERT', 'UPDATE', 'DELETE', 'TRUNCATE', 'REFERENCES', 'TRIGGER']) p
   WHERE has_table_privilege(r, 'pub.frames', p);
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_pub_008: an API role can write to pub.frames (%)', bad;
  END IF;
END $$;
