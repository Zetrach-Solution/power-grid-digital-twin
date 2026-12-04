-- migrate_024: views in lab_data grant no write privilege (IWA-100, 2026-09-12)
--
-- Why. lab_data's default privileges give researcher_rw and pi_admin INSERT, UPDATE and
-- DELETE on every new relation, and PostgreSQL applies default privileges for tables to
-- views as well. So all six views in lab_data carry those write grants (seen when
-- migrate_023 was applied; its header anticipated the default grants).
--
-- Four of the six cannot be written through (they aggregate or join). Two are simple
-- views over one table, and so auto-updatable: estimated_demand_fy2024 over
-- lab_data.estimated_demand, and v_estimation_features over lab_data.substation_master.
-- A write through such a view is checked against the view's grants for the caller, and
-- against the base table for the view's owner, postgres. Today both roles hold the same
-- writes on those base tables directly, so the view grants open no new path. But they
-- say something false about what a view is for, and they would become a real path the
-- day a base-table grant is narrowed. No code in this repository writes through any of
-- these views (checked on main and on #27's branch, 2026-09-12).
--
-- What this changes, and nothing else:
--   REVOKE INSERT, UPDATE, DELETE, TRUNCATE on the six lab_data views from researcher_rw
--   and pi_admin. SELECT stays. The owner (postgres) and every base-table grant are
--   untouched. The last block fails the migration if any lab_data view still grants a
--   write privilege to anyone but its owner.
--
-- Default privileges stay as they are, because they cannot tell a view from a table: the
-- next view created in lab_data will pick up the same grants. governance/check_role_grants.py
-- now fails while any lab_data view grants a write privilege beyond its owner, so a
-- migration that creates a view there must revoke them, as this one does.
--
-- Out of scope, recorded on IWA-100: one view in metadata and one in public_data carry the
-- same default write grants.
--
-- Reversal:
--   GRANT INSERT, UPDATE, DELETE ON lab_data.estimated_demand_fy2024, lab_data.estimated_demand_fy2024_ub,
--     lab_data.estimated_demand_fy2024_v5r, lab_data.grid_node_degree, lab_data.latest_ingestion,
--     lab_data.v_estimation_features TO researcher_rw, pi_admin;

DO $$
DECLARE
  v text;
  r text;
BEGIN
  FOREACH v IN ARRAY ARRAY['lab_data.estimated_demand_fy2024', 'lab_data.estimated_demand_fy2024_ub',
                           'lab_data.estimated_demand_fy2024_v5r', 'lab_data.grid_node_degree',
                           'lab_data.latest_ingestion', 'lab_data.v_estimation_features'] LOOP
    IF to_regclass(v) IS NULL THEN
      CONTINUE;
    END IF;
    FOREACH r IN ARRAY ARRAY['researcher_rw', 'pi_admin'] LOOP
      IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
        EXECUTE format('REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON %s FROM %I', to_regclass(v), r);
      END IF;
    END LOOP;
  END LOOP;
END $$;

DO $$
DECLARE
  left_over text;
BEGIN
  SELECT string_agg(DISTINCT c.relname || ':' || a.grantee::regrole::text, ' ')
    INTO left_over
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace, aclexplode(c.relacl) a
   WHERE n.nspname = 'lab_data' AND c.relkind IN ('v', 'm') AND a.grantee <> c.relowner
     AND a.privilege_type IN ('INSERT', 'UPDATE', 'DELETE', 'TRUNCATE');
  IF left_over IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_024: a lab_data view still grants a write privilege: %', left_over;
  END IF;
END $$;
