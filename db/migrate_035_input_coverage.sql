-- migrate_035: public_data.input_coverage, what the estimation input actually holds per utility and fiscal year
-- (Demo 2 freshness page, the Control Plane's pgdt_heartbeat DAG)
--
-- Why. The freshness page compares what each utility has published with what is loaded in the database.
-- The "loaded" side needs one small, cheap-to-read answer: per utility and fiscal year, how many rows the
-- estimation input holds, how many devices, the first and last hour, and when it was last loaded. Reading
-- public_data.flow_estimation_input directly for that would put a full scan of the measured flows in every
-- consumer; this view is the one agreed shape, and the one place the question is answered.
--
-- What this creates, and nothing else:
--   public_data.input_coverage (utility, fiscal_year, n_rows, n_devices, min_ts, max_ts, loaded_at):
--     one row per utility x fiscal year of public_data.flow_estimation_input, and of nothing else. It reads that view only, so a
--     device that has an answer key (the truth membership) or is held out of the input (migrate_029) is not in it: the view
--     cannot say which devices have an answer key, and it names no device.
--     loaded_at is max(ingested_at) of the rows, so it is the load time of the newest row, not a claim about the file.
--   one catalog row, usage `reference`: the estimating side may read it, and it carries no answer key.
--   the closing assertion: the view has exactly those seven columns, in that order. It stops the migration if not.
--
-- Cost. The view aggregates the whole input: its read is a full scan of the measured flows. It is meant to be read by a
-- scheduled task once a night, not by a page on every request.
--
-- Needs migrate_028 (the catalog `usage` column) and migrate_029 (the redefined input view with ingested_at).
-- No transaction control in this file, so governance/migration_engine_reads.py can rehearse it inside a rolled-back
-- transaction: the engine reads nothing it creates.
-- Reversal: DROP VIEW public_data.input_coverage; DELETE FROM metadata.table_catalog WHERE source = 'migrate_035';
--           DELETE FROM metadata.schema_migrations WHERE version = '035';

CREATE OR REPLACE VIEW public_data.input_coverage AS
 SELECT utility,
        fiscal_year,
        count(*)                       AS n_rows,
        count(DISTINCT equipment_id)   AS n_devices,
        min(ts)                        AS min_ts,
        max(ts)                        AS max_ts,
        max(ingested_at)               AS loaded_at
   FROM public_data.flow_estimation_input
  GROUP BY utility, fiscal_year;

COMMENT ON VIEW public_data.input_coverage IS
  'Per utility and fiscal year, what public_data.flow_estimation_input holds: rows, devices, first and last hour, newest load time. Reads that view only (no answer key, no held device). A full scan of the input: read it once a night, not per request. migrate_035.';
REVOKE ALL ON public_data.input_coverage FROM PUBLIC;

-- public_data's default privileges give researcher_rw and pi_admin INSERT, UPDATE, DELETE on every new relation, views included,
-- and REVOKE ... FROM PUBLIC does not remove a role-specific default (migrate_024's case). The view is read-only: take them back,
-- then stop if anyone but the owner holds a write on it (the same guard as migrate_031).
DO $$
DECLARE r text;
BEGIN
  FOREACH r IN ARRAY ARRAY['researcher_rw', 'pi_admin'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
      EXECUTE format('REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON public_data.input_coverage FROM %I', r);
    END IF;
  END LOOP;
END $$;

DO $$
DECLARE writers text;
BEGIN
  SELECT string_agg(DISTINCT a.grantee::regrole::text || ':' || a.privilege_type, ' ') INTO writers
    FROM pg_class c, aclexplode(c.relacl) a
   WHERE c.oid = 'public_data.input_coverage'::regclass AND a.grantee <> c.relowner
     AND a.privilege_type IN ('INSERT', 'UPDATE', 'DELETE', 'TRUNCATE');
  IF writers IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_035: public_data.input_coverage grants a write to someone other than its owner: %', writers;
  END IF;
END $$;

INSERT INTO metadata.table_catalog (schema_name, table_name, description, source, sensitivity, owner, usage)
VALUES ('public_data', 'input_coverage', 'What the estimation input holds per utility and fiscal year (rows, devices, first and last hour, newest load time). Freshness page. No answer key', 'migrate_035', 'public', 'platform', 'reference')
ON CONFLICT (schema_name, table_name) DO NOTHING;

DO $$
DECLARE
  got text;
BEGIN
  SELECT string_agg(a.attname, ',' ORDER BY a.attnum) INTO got
    FROM pg_attribute a
   WHERE a.attrelid = 'public_data.input_coverage'::regclass AND a.attnum > 0 AND NOT a.attisdropped;
  IF got IS DISTINCT FROM 'utility,fiscal_year,n_rows,n_devices,min_ts,max_ts,loaded_at' THEN
    RAISE EXCEPTION 'migrate_035: public_data.input_coverage has the columns % (expected utility,fiscal_year,n_rows,n_devices,min_ts,max_ts,loaded_at)', got;
  END IF;
END $$;
