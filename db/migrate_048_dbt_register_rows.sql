-- migrate_048: dbt_runner sees the rows of lab_data.substation_master (the register has row-level security, and no policy named this role)
--
-- GENERATED from dbt/grants.yml (the key policies_by_migration, "048") by db/generate_migrate_048.py.
-- Do not edit it by hand: edit grants.yml and run the generator (a unit test fails if the two disagree).
--
-- Why. migrate_047 granted dbt_runner SELECT on lab_data.substation_master. That table has row-level security, and a role that no policy names sees no rows at all, without
-- an error: as dbt_runner the register counted 0 rows (9,567 as the owner), so the station features built from it came out empty. migrate_021 met the
-- same thing for pgdt_estimation and pgdt_platform. Of the relations 047 granted, only the register is row-secured.
--
-- What this adds, and nothing else: one policy, FOR SELECT TO dbt_runner USING (true), the shape of p_sub_pgdt_estimation_read. The hand-built builder of the
-- station features (dt/foundation/build_station_features.py) joins the register with no is_active condition, and decision 0003 withholds no register row from
-- the estimating side, so the policy shows every row. No grant changes, no write policy, no other policy touched.
--
-- Needs 030 (the role) and 047 (its SELECT on the register). It stops at its first statements if either is missing, or if the policy exists already
-- (this migration never replaces a policy). It refuses to run on any server but pgdt-db (the same pin as migrate_030).
-- Ends with assertions: the policy is the one above and the only one that names the role; and, with the session switched to dbt_runner, the register shows
-- exactly the owner's count and every other relation 047 granted shows a row wherever the owner sees one. A grant that reads as empty fails the migration.
--
-- No transaction control in this file, so governance/migration_engine_reads.py can rehearse it inside a rolled-back transaction.
-- Reversal: DROP POLICY IF EXISTS p_sub_dbt_runner_read ON lab_data.substation_master;
--           DELETE FROM metadata.schema_migrations WHERE version = '048';

-- 0. the refusal: only the development server
DO $$
DECLARE
  got text;
BEGIN
  SELECT system_identifier::text INTO got FROM pg_control_system();
  IF got IS DISTINCT FROM '7652183840304943142' THEN
    RAISE EXCEPTION 'migrate_048 refuses to run: this server''s system_identifier is % and pgdt-db''s is 7652183840304943142.', got;
  END IF;
END $$;

-- 1. the preconditions: the role, its grant on the register (047), the row security this policy is for, and no policy of this name yet
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dbt_runner') THEN
    RAISE EXCEPTION 'migrate_048: the role dbt_runner does not exist (migrate_030 has not been applied)';
  END IF;
  IF to_regclass('lab_data.substation_master') IS NULL OR NOT has_table_privilege('dbt_runner', 'lab_data.substation_master', 'SELECT') THEN
    RAISE EXCEPTION 'migrate_048: dbt_runner has no SELECT on lab_data.substation_master (migrate_047 has not been applied)';
  END IF;
  IF NOT (SELECT c.relrowsecurity FROM pg_class c WHERE c.oid = 'lab_data.substation_master'::regclass) THEN
    RAISE EXCEPTION 'migrate_048: lab_data.substation_master has no row-level security, so there is nothing for this policy to open';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_policy p WHERE p.polrelid = 'lab_data.substation_master'::regclass AND p.polname = 'p_sub_dbt_runner_read') THEN
    RAISE EXCEPTION 'migrate_048: the policy p_sub_dbt_runner_read already exists; this migration never replaces a policy';
  END IF;
END $$;

-- 2. the policy
CREATE POLICY p_sub_dbt_runner_read ON lab_data.substation_master
  FOR SELECT TO dbt_runner USING (true);

-- 3. the assertions
DO $$
DECLARE
  bad text;
  rel text;
  owner_rows bigint;
  role_rows bigint;
  seen boolean;
  owner_seen boolean;
BEGIN
  -- the policy: permissive, select only, this role only, every row; and no other policy names the role
  IF (SELECT count(*) FROM pg_policy p WHERE p.polrelid = 'lab_data.substation_master'::regclass AND p.polname = 'p_sub_dbt_runner_read'
       AND p.polcmd = 'r' AND p.polpermissive AND p.polwithcheck IS NULL AND pg_get_expr(p.polqual, p.polrelid) = 'true'
       AND p.polroles = ARRAY[(SELECT oid FROM pg_roles WHERE rolname = 'dbt_runner')]::oid[]) <> 1 THEN
    RAISE EXCEPTION 'migrate_048: p_sub_dbt_runner_read is not FOR SELECT TO dbt_runner USING (true)';
  END IF;
  SELECT string_agg(p.polrelid::regclass::text || '.' || p.polname, ', ') INTO bad FROM pg_policy p
   WHERE p.polname <> 'p_sub_dbt_runner_read' AND (SELECT oid FROM pg_roles WHERE rolname = 'dbt_runner') = ANY (p.polroles);
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_048: another policy names dbt_runner: %', bad;
  END IF;

  -- readable, not only granted: as the role, the register counts what the owner counts, and every other relation 047 granted shows a row where the owner sees one
  SELECT count(*) INTO owner_rows FROM lab_data.substation_master;
  SET LOCAL ROLE dbt_runner;
  SELECT count(*) INTO role_rows FROM lab_data.substation_master;
  RESET ROLE;
  IF role_rows IS DISTINCT FROM owner_rows OR owner_rows = 0 THEN
    RAISE EXCEPTION 'migrate_048: as dbt_runner lab_data.substation_master has % rows; the owner sees %', role_rows, owner_rows;
  END IF;
  FOREACH rel IN ARRAY ARRAY['lab_data.estimated_demand_fy2024', 'lab_data.estimated_demand_fy2024_v5r', 'canonical.station_features', 'canonical.v_station_key_master'] LOOP
    EXECUTE format('SELECT EXISTS (SELECT 1 FROM %s)', rel) INTO owner_seen;
    SET LOCAL ROLE dbt_runner;
    EXECUTE format('SELECT EXISTS (SELECT 1 FROM %s)', rel) INTO seen;
    RESET ROLE;
    IF owner_seen AND NOT seen THEN
      RAISE EXCEPTION 'migrate_048: dbt_runner is granted % but reads no row of it', rel;
    END IF;
  END LOOP;
END $$;
