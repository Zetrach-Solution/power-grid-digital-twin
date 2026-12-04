-- migrate_018: a database role per standing agent, and an experiment schema (IWA-63, 2026-09-11)
--
-- Why. Principle 4 of the project charter: a role's limits live in grants, not in
-- its prompt. The platform engineer and the estimation scientist are about to
-- work at once. Until each has its own role, the only boundary between them is an
-- instruction.
--
-- What this binds, and what it does not. The grants bind a session that connects
-- as one of these roles, which means a session with DT_DSN set. Without DT_DSN,
-- dt/db runs `docker exec psql -U postgres` and none of this applies. Nor does it
-- to anything else that reaches the server from inside the container: pg_hba
-- trusts the local socket and loopback. The roles are the boundary for
-- connections through the published port.
--
-- Passwords. None here. Both roles are LOGIN with no password, so through the
-- published port (scram-sha-256) they cannot sign in at all until the project
-- lead sets one by hand:  ALTER ROLE pgdt_estimation PASSWORD '...';
-- Re-running this file never touches a password already set. Unlike
-- pgdt_service_ro (migrate_016) these are not group roles: each is the identity
-- of one standing session, and its connection string goes into that session's
-- DT_DSN.
--
-- pgdt_estimation, the estimation scientist
--   reads   canonical, lab_data, public_data and validation, with nothing withheld:
--           validation truth, the tables computed from it and the examiner
--           statistics, for analysis (decision 0003,
--           docs/decisions/0003-truth-for-analysis.md)
--   writes  exp_estimation only. The tables it creates there are its own.
--   never   proprietary; nor metadata, raw_data, staging, release
--   Reading truth is allowed; routing it into the estimate is not. Outside the
--   TEPCO calibration area nothing computed from truth becomes an input to the
--   estimate: no coefficient, residual correction, trained weight or list of
--   stations chosen by their error. A grant cannot tell analysis from use, so the
--   enforcement stays in code: contract C17 and governance/firewall_scope.py,
--   both unchanged by this migration.
--   The sealed set (decision 0003, point 4), if the professor rules for one, will
--   be withheld from this role row by row, with row-level security on the truth
--   tables, not table by table. It is not built here.
--   Consequences, stated so that nobody widens this to "fix" them:
--     - Production writes by estimation's modules (lab_data.estimated_demand,
--       lab_data.estimation_run registration, the canonical tables its builders
--       rebuild) are not granted. They run on the superuser path after review;
--       persist already demands ALLOW_DB_WRITE=1.
--     - TEPCO calibration (dt/calib p0_phantom_lf, p5_station_lf,
--       p7_hourshape_tepco, dd_monthly_factor) can now read what it needs as this
--       role. Which modules may read validation for the estimate is still decided
--       by the permission table in governance/firewall_scope.py, not by this grant.
--
-- pgdt_platform, the platform engineer
--   reads   every schema except proprietary (C12 and C13 need only the catalogue)
--   writes  what governance/policies/layering.yaml gives its modules (dt.ingest,
--           pipelines.sync_canonical), pinned table by table from the code as it
--           stands on 2026-09-11. The list is the DO block in section 5.
--   Tables two roles write, pinned:
--     lab_data.estimation_run     platform: UPDATE of t2_capture_pct only
--                                 (sync_canonical). Run registration is estimation's.
--     lab_data.substation_master  platform: INSERT, UPDATE
--                                 (ingest_kansai_official_roster). The roster
--                                 builders are estimation's.
--     public_data.haihen_capacity platform: INSERT, UPDATE, DELETE (ingest). The
--                                 capacity crosswalk is estimation's.
--     canonical.correction_log    INSERT only. It is an append-only audit trail.
--   Not granted: DDL on existing tables. Every table is owned by postgres and only
--   an owner may DROP or ALTER one, so ingest scripts that drop and recreate a
--   table, and migrations, keep running as the superuser. CREATE on public_data,
--   raw_data and staging lets the role land a new source as a new table, owned
--   by pgdt_platform.
--   Not granted: validation beyond station_key_map. Loading new truth is platform
--   work, but whether a dataset is truth is asked each time (role charter §3),
--   so it runs on the superuser path.
--
-- Reversal:
--   DROP SCHEMA exp_estimation CASCADE;     -- deletes experiment tables; dump them first
--   REASSIGN OWNED BY pgdt_platform TO postgres;   -- keeps any table platform created
--   DROP OWNED BY pgdt_estimation;  DROP OWNED BY pgdt_platform;   -- grants, default privileges
--   DROP ROLE pgdt_estimation;  DROP ROLE pgdt_platform;
--
-- Check after applying: python governance/check_role_grants.py --container pgdt-db
-- Every probe runs inside BEGIN ... ROLLBACK, so the check writes nothing.

-- ── 1. The roles ─────────────────────────────────────────────────────────────
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'pgdt_estimation') THEN
    CREATE ROLE pgdt_estimation LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'pgdt_platform') THEN
    CREATE ROLE pgdt_platform LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
  END IF;
END $$;

COMMENT ON ROLE pgdt_estimation IS
  'Estimation scientist (standing agent). Reads canonical, lab_data, public_data and validation, nothing withheld (decision 0003: reading truth for analysis is allowed, routing it into the estimate is not; C17 enforces that). Writes only exp_estimation; nothing on proprietary. No password until the project lead sets one. migrate_018, IWA-63.';
COMMENT ON ROLE pgdt_platform IS
  'Platform engineer (standing agent). Reads every schema but proprietary; writes the tables layering.yaml gives dt.ingest and pipelines.sync_canonical, pinned table by table in migrate_018. No password until the project lead sets one. IWA-63.';

-- ── 2. The experiment schema ─────────────────────────────────────────────────
CREATE SCHEMA IF NOT EXISTS exp_estimation;
COMMENT ON SCHEMA exp_estimation IS
  'Estimation scientist''s experiment schema. Candidates are built and compared here, never in lab_data; promotion to the estimate goes through review. Nothing here is published. migrate_018.';
GRANT USAGE, CREATE ON SCHEMA exp_estimation TO pgdt_estimation;
GRANT USAGE ON SCHEMA exp_estimation TO pgdt_platform;
ALTER DEFAULT PRIVILEGES FOR ROLE pgdt_estimation IN SCHEMA exp_estimation
  GRANT SELECT ON TABLES TO pgdt_platform;

-- ── 3. Estimation: what it reads ─────────────────────────────────────────────
-- Decision 0003: validation truth, everything computed from it and the examiner
-- statistics, for analysis. Nothing in these four schemas is withheld.
GRANT USAGE ON SCHEMA canonical, lab_data, public_data, validation TO pgdt_estimation;
GRANT SELECT ON ALL TABLES    IN SCHEMA canonical, lab_data, public_data, validation TO pgdt_estimation;
GRANT SELECT ON ALL SEQUENCES IN SCHEMA canonical, lab_data, public_data, validation TO pgdt_estimation;
-- Tables added later inherit the grant, whoever of the two creates them.
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA canonical, lab_data, public_data, validation
  GRANT SELECT ON TABLES TO pgdt_estimation;
ALTER DEFAULT PRIVILEGES FOR ROLE pgdt_platform IN SCHEMA public_data
  GRANT SELECT ON TABLES TO pgdt_estimation;

-- Say the negative out loud: already absent, and recorded as a decision.
-- proprietary stays closed (decision 0003, point 1); the rest is outside the role.
REVOKE ALL ON SCHEMA proprietary, metadata, raw_data, staging, release FROM pgdt_estimation;
REVOKE ALL ON ALL TABLES IN SCHEMA proprietary FROM pgdt_estimation;

-- ── 4. Platform: what it reads ───────────────────────────────────────────────
GRANT USAGE ON SCHEMA canonical, lab_data, public_data, metadata, raw_data, validation, staging, release
  TO pgdt_platform;
GRANT SELECT ON ALL TABLES    IN SCHEMA canonical, lab_data, public_data, metadata, raw_data, validation, staging, release
  TO pgdt_platform;
GRANT SELECT ON ALL SEQUENCES IN SCHEMA canonical, lab_data, public_data, metadata, raw_data, validation, staging, release
  TO pgdt_platform;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres
  IN SCHEMA canonical, lab_data, public_data, metadata, raw_data, validation, staging, release
  GRANT SELECT ON TABLES TO pgdt_platform;
REVOKE ALL ON SCHEMA proprietary FROM pgdt_platform;
REVOKE ALL ON ALL TABLES IN SCHEMA proprietary FROM pgdt_platform;

-- ── 5. Platform: what it writes, table by table ──────────────────────────────
-- Serial columns need USAGE on their sequence for an INSERT.
GRANT USAGE ON ALL SEQUENCES IN SCHEMA canonical, lab_data, public_data, metadata, raw_data, validation
  TO pgdt_platform;
GRANT CREATE ON SCHEMA public_data, raw_data, staging TO pgdt_platform;

DO $$
DECLARE w record;
BEGIN
  FOR w IN SELECT * FROM (VALUES
    -- public_data, written only by dt.ingest
    ('public_data.area_demand_by_voltage',   'INSERT, UPDATE, DELETE, TRUNCATE'),
    ('public_data.census_dwelling_mesh_1km', 'INSERT, UPDATE, DELETE, TRUNCATE'),
    ('public_data.census_mesh_1km',          'INSERT, UPDATE, DELETE, TRUNCATE'),
    ('public_data.chugoku_syscapa',          'INSERT, UPDATE, DELETE, TRUNCATE'),
    ('public_data.climate_mesh_1km',         'INSERT, UPDATE, DELETE, TRUNCATE'),
    ('public_data.econ_census_mesh_1km',     'INSERT, UPDATE, DELETE, TRUNCATE'),
    ('public_data.fit_setsubi_pv',           'INSERT, UPDATE, DELETE, TRUNCATE'),
    ('public_data.future_pop_mesh_1km',      'INSERT, UPDATE, DELETE, TRUNCATE'),
    ('public_data.landuse_mesh_1km',         'INSERT, UPDATE, DELETE, TRUNCATE'),
    ('public_data.meti_demand_stats',        'INSERT, UPDATE, DELETE, TRUNCATE'),
    ('public_data.msm_surface_repday',       'INSERT, UPDATE, DELETE, TRUNCATE'),
    ('public_data.msm_weather',              'INSERT, UPDATE, DELETE, TRUNCATE'),
    ('public_data.occto_supply_demand',      'INSERT, UPDATE, DELETE, TRUNCATE'),
    ('public_data.official_haihen_roster',   'INSERT, UPDATE, DELETE, TRUNCATE'),
    ('public_data.tepco_yosochoryu_line',    'INSERT, UPDATE, DELETE, TRUNCATE'),
    ('public_data.tepco_yosochoryu_ss',      'INSERT, UPDATE, DELETE, TRUNCATE'),
    -- partitioned: rows reach the leaves through the parent, which is where
    -- privileges are checked. Dropping and recreating leaves is DDL.
    ('public_data.flow_measured',            'INSERT, UPDATE, DELETE'),
    -- shared with estimation, pinned in the header
    ('public_data.haihen_capacity',          'INSERT, UPDATE, DELETE'),
    ('lab_data.substation_master',           'INSERT, UPDATE'),
    ('lab_data.estimation_run',              'UPDATE (t2_capture_pct)'),
    ('canonical.correction_log',             'INSERT'),
    -- the canonical projection, rebuilt by pipelines.sync_canonical
    ('canonical.demand',                     'INSERT, UPDATE, DELETE'),
    ('canonical.node',                       'INSERT, UPDATE'),
    -- the naming bridge: the one validation table platform writes (layering.yaml exception)
    ('validation.station_key_map',           'INSERT'),
    -- the registry
    ('metadata.column_catalog',              'INSERT, UPDATE, DELETE'),
    ('metadata.raw_ingestion',               'INSERT, UPDATE, DELETE'),
    ('metadata.source_catalog',              'INSERT, UPDATE, DELETE'),
    ('metadata.table_catalog',               'INSERT, UPDATE, DELETE')
  ) AS t(tbl, privs)
  LOOP
    IF to_regclass(w.tbl) IS NULL THEN
      RAISE NOTICE 'migrate_018: % does not exist here; no grant', w.tbl;
    ELSE
      EXECUTE format('GRANT %s ON TABLE %s TO pgdt_platform', w.privs, to_regclass(w.tbl));
    END IF;
  END LOOP;
END $$;

-- raw_data and staging: platform is the only writer of the first, and anyone may
-- write the second.
GRANT INSERT, UPDATE, DELETE, TRUNCATE ON ALL TABLES IN SCHEMA raw_data, staging TO pgdt_platform;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA raw_data, staging
  GRANT INSERT, UPDATE, DELETE, TRUNCATE ON TABLES TO pgdt_platform;
