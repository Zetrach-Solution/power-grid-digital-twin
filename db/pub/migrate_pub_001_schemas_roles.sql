-- migrate_pub_001: the publication database's schemas and roles (decision 0033, Phase 1; design note section 2)
--
-- Runs only in the database `pgdt_pub`, never in lab_database. Hand-written; the grants are in migrate_pub_003 (generated from db/pub/grants.yml).
-- Creates: schemas pub, pub_internal, metadata and tenancy; the roles pub_owner, pub_api_ro, pub_api_internal, pub_log_w and pub_log_r (none with a
-- password); the metadata tables (including the build definitions and the table catalogue);
-- the tenancy seam (row-level security ON, one policy that allows everything today).
-- No transaction control in this file, so a rehearsal can wrap it in a rolled-back transaction.
-- Reversal (an empty database only): DROP SCHEMA pub, pub_internal, metadata, tenancy CASCADE;
--   DROP ROLE pub_api_ro, pub_api_internal, pub_log_w, pub_log_r, pub_owner;
-- Run by db/pub/apply_pub.py with psql -1, so the whole file and its schema_migrations record are one transaction.

-- 0. the refusal: this is the publication database and nothing else
DO $$
BEGIN
  IF current_database() <> 'pgdt_pub' THEN
    RAISE EXCEPTION 'migrate_pub_001 refuses to run in database %: it runs only in pgdt_pub', current_database();
  END IF;
  IF EXISTS (SELECT 1 FROM pg_namespace WHERE nspname IN ('proprietary', 'validation', 'lab_data', 'grid', 'canonical')) THEN
    RAISE EXCEPTION 'migrate_pub_001: this database holds a schema of the development database; it is not a publication database';
  END IF;
END $$;

-- 1. roles (no password: the deployment sets one for the three that log in)
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'pub_owner')  THEN CREATE ROLE pub_owner NOLOGIN; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'pub_api_ro') THEN CREATE ROLE pub_api_ro LOGIN; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'pub_api_internal') THEN CREATE ROLE pub_api_internal LOGIN; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'pub_log_w')  THEN CREATE ROLE pub_log_w LOGIN; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'pub_log_r')  THEN CREATE ROLE pub_log_r LOGIN; END IF;
END $$;

-- 2. nothing is open by default
REVOKE ALL ON SCHEMA public FROM PUBLIC;
REVOKE ALL ON DATABASE pgdt_pub FROM PUBLIC;
GRANT CONNECT ON DATABASE pgdt_pub TO pub_api_ro, pub_api_internal, pub_log_w, pub_log_r;

-- 3. schemas, owned by pub_owner
CREATE SCHEMA IF NOT EXISTS pub          AUTHORIZATION pub_owner;
CREATE SCHEMA IF NOT EXISTS pub_internal AUTHORIZATION pub_owner;      -- readable by pub_api_internal only (migrate_pub_003)
CREATE SCHEMA IF NOT EXISTS metadata AUTHORIZATION pub_owner;
CREATE SCHEMA IF NOT EXISTS tenancy  AUTHORIZATION pub_owner;

SET ROLE pub_owner;

CREATE TABLE IF NOT EXISTS metadata.schema_migrations (
  version     text PRIMARY KEY,
  filename    text NOT NULL,
  sha256      text NOT NULL,
  applied_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS metadata.build_info (            -- one row per build: what the content was built from
  run_id               text PRIMARY KEY,
  main_sha             text NOT NULL,
  estimate_version     text NOT NULL,
  tier_notes_sha256    text NOT NULL,
  key_numbers_sha256   text NOT NULL,
  built_at             timestamptz NOT NULL
);

CREATE TABLE IF NOT EXISTS metadata.metric_catalogue (
  metric_key     text PRIMARY KEY,
  definition_en  text NOT NULL,
  definition_ja  text
);

CREATE TABLE IF NOT EXISTS metadata.build_definition (       -- named definitions a build records with its run: a definition, never a result
  run_id  text NOT NULL,
  name    text NOT NULL,                                       -- for example long_feeder_radius_km, opening_finding_margin_pp, service_area_tolerance_deg
  value   text NOT NULL,
  unit    text,
  PRIMARY KEY (run_id, name)
);

CREATE TABLE IF NOT EXISTS metadata.table_catalog (          -- every table of this database, classified (the shape of lab_database's catalogue)
  schema_name  text NOT NULL,
  table_name   text NOT NULL,
  description  text,
  sensitivity  text NOT NULL CHECK (sensitivity IN ('public', 'lab')),   -- public: served to members; lab: internal only (schema pub_internal)
  source       text,
  PRIMARY KEY (schema_name, table_name)
);

CREATE TABLE IF NOT EXISTS metadata.access_log (            -- written by the gate through an insert-only role; never updated
  entry_id    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  at          timestamptz NOT NULL DEFAULT now(),
  audience    text NOT NULL CHECK (audience IN ('internal', 'authenticated', 'partner', 'public')),
                                                                -- the token's audience claim; a caller with no valid token is the public, so a 401 row has audience 'public' (the status tells refused from served; a 403 keeps the caller's own audience)
  tenant_id   text,
  method      text NOT NULL,
  path        text NOT NULL,
  status      integer NOT NULL,
  run_id      text,
  refusal     text                                              -- the rule that refused, when one did
);

-- 4. the tenancy seam: empty, row-level security on, one policy that allows everything today (the first tenant is a data change)
CREATE TABLE IF NOT EXISTS tenancy.tenant (
  tenant_id  text PRIMARY KEY,
  name       text NOT NULL
);
ALTER TABLE tenancy.tenant ENABLE ROW LEVEL SECURITY;
ALTER TABLE tenancy.tenant FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS allow_all_today ON tenancy.tenant;
CREATE POLICY allow_all_today ON tenancy.tenant USING (true) WITH CHECK (true);

RESET ROLE;
