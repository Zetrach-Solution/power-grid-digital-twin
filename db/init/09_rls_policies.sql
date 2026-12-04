-- ===========================================================================
-- 09_rls_policies.sql: row-level security (RLS)
--
-- Purpose, for the estimates in lab_data:
--   - students (student_ro)       : read rows with is_published = TRUE only
--   - researchers (researcher_rw) : read every row, and write
--   - the PI (pi_admin)           : every row, every operation
--
-- Note: by default RLS does not apply to the table owner (postgres) or to roles with BYPASSRLS.
--   researcher_rw and pi_admin are not owners, so they need an explicit allow-all policy.
-- ===========================================================================

-- ---------------------------------------------------------------------------
-- estimated_demand
-- ---------------------------------------------------------------------------
ALTER TABLE lab_data.estimated_demand ENABLE ROW LEVEL SECURITY;

-- students: SELECT published rows only
DROP POLICY IF EXISTS p_estdem_student ON lab_data.estimated_demand;
CREATE POLICY p_estdem_student ON lab_data.estimated_demand
  FOR SELECT TO student_ro
  USING (is_published = TRUE);

-- researchers and the PI: every operation on every row
DROP POLICY IF EXISTS p_estdem_research ON lab_data.estimated_demand;
CREATE POLICY p_estdem_research ON lab_data.estimated_demand
  FOR ALL TO researcher_rw, pi_admin
  USING (TRUE) WITH CHECK (TRUE);

-- ---------------------------------------------------------------------------
-- estimation_run (students see the metadata of published runs only)
-- ---------------------------------------------------------------------------
ALTER TABLE lab_data.estimation_run ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS p_run_student ON lab_data.estimation_run;
CREATE POLICY p_run_student ON lab_data.estimation_run
  FOR SELECT TO student_ro
  USING (is_published = TRUE);

DROP POLICY IF EXISTS p_run_research ON lab_data.estimation_run;
CREATE POLICY p_run_research ON lab_data.estimation_run
  FOR ALL TO researcher_rw, pi_admin
  USING (TRUE) WITH CHECK (TRUE);

-- ---------------------------------------------------------------------------
-- substation_master is not sensitive; this is an example of hiding retired equipment from students
--   (students see is_active = TRUE only; delete this block if it is not wanted)
-- ---------------------------------------------------------------------------
ALTER TABLE lab_data.substation_master ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS p_sub_student ON lab_data.substation_master;
CREATE POLICY p_sub_student ON lab_data.substation_master
  FOR SELECT TO student_ro
  USING (is_active = TRUE);

DROP POLICY IF EXISTS p_sub_research ON lab_data.substation_master;
CREATE POLICY p_sub_research ON lab_data.substation_master
  FOR ALL TO researcher_rw, pi_admin
  USING (TRUE) WITH CHECK (TRUE);

\echo 'RLS policies applied (estimated_demand, estimation_run, substation_master)'
\echo '=== Initialization complete ==='
