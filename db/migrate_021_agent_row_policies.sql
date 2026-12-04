-- migrate_021: row-level policies, so the agent roles see the rows their grants give them (IWA-86, 2026-09-11)
--
-- Why. lab_data.estimation_run and lab_data.substation_master have row-level
-- security, with policies for student_ro, pi_admin and researcher_rw. migrate_018
-- granted pgdt_estimation and pgdt_platform SELECT on both but added no policy, and
-- a role with no matching policy sees no rows at all, without an error. On
-- 2026-09-11 both tables read as empty to pgdt_platform. An estimation run in an
-- agent session would have used an empty register and still reported a number.
--
-- What this adds, and nothing else; the four existing policies are untouched:
--   pgdt_estimation  SELECT, every row, on both tables. Decision 0003 withholds nothing.
--   pgdt_platform    SELECT, every row, on both tables;
--                    UPDATE on estimation_run, for pipelines.sync_canonical. The column
--                      grant of migrate_018 still limits it to t2_capture_pct;
--                    INSERT and UPDATE on substation_master, for
--                      dt.ingest.ingest_kansai_official_roster.
-- Grants decide which statements and columns a role may use; these policies decide
-- which rows. Each policy is created only if its role exists, and dropped first, so
-- the migration can be re-run.
--
-- The checks that would have caught this come with it:
--   governance/check_role_grants.py  every row-secured table a role reads shows it every row
--   governance/check_my_role.py      every row-secured table a role reads has a policy for it
--
-- Reversal:
--   DROP POLICY IF EXISTS p_run_pgdt_estimation_read ON lab_data.estimation_run;
--   DROP POLICY IF EXISTS p_sub_pgdt_estimation_read ON lab_data.substation_master;
--   DROP POLICY IF EXISTS p_run_pgdt_platform_read   ON lab_data.estimation_run;
--   DROP POLICY IF EXISTS p_run_pgdt_platform_update ON lab_data.estimation_run;
--   DROP POLICY IF EXISTS p_sub_pgdt_platform_read   ON lab_data.substation_master;
--   DROP POLICY IF EXISTS p_sub_pgdt_platform_insert ON lab_data.substation_master;
--   DROP POLICY IF EXISTS p_sub_pgdt_platform_update ON lab_data.substation_master;

DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'pgdt_estimation') THEN
    DROP POLICY IF EXISTS p_run_pgdt_estimation_read ON lab_data.estimation_run;
    CREATE POLICY p_run_pgdt_estimation_read ON lab_data.estimation_run
      FOR SELECT TO pgdt_estimation USING (true);
    DROP POLICY IF EXISTS p_sub_pgdt_estimation_read ON lab_data.substation_master;
    CREATE POLICY p_sub_pgdt_estimation_read ON lab_data.substation_master
      FOR SELECT TO pgdt_estimation USING (true);
  END IF;

  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'pgdt_platform') THEN
    DROP POLICY IF EXISTS p_run_pgdt_platform_read ON lab_data.estimation_run;
    CREATE POLICY p_run_pgdt_platform_read ON lab_data.estimation_run
      FOR SELECT TO pgdt_platform USING (true);
    DROP POLICY IF EXISTS p_run_pgdt_platform_update ON lab_data.estimation_run;
    CREATE POLICY p_run_pgdt_platform_update ON lab_data.estimation_run
      FOR UPDATE TO pgdt_platform USING (true) WITH CHECK (true);

    DROP POLICY IF EXISTS p_sub_pgdt_platform_read ON lab_data.substation_master;
    CREATE POLICY p_sub_pgdt_platform_read ON lab_data.substation_master
      FOR SELECT TO pgdt_platform USING (true);
    DROP POLICY IF EXISTS p_sub_pgdt_platform_insert ON lab_data.substation_master;
    CREATE POLICY p_sub_pgdt_platform_insert ON lab_data.substation_master
      FOR INSERT TO pgdt_platform WITH CHECK (true);
    DROP POLICY IF EXISTS p_sub_pgdt_platform_update ON lab_data.substation_master;
    CREATE POLICY p_sub_pgdt_platform_update ON lab_data.substation_master
      FOR UPDATE TO pgdt_platform USING (true) WITH CHECK (true);
  END IF;
END $$;
