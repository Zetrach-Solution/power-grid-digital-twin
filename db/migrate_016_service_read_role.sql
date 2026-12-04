-- migrate_016: a read-only role for the service layer (2026-09-08)
--
-- Why now, before the service exists. Phase 1 puts an API in front of this
-- database, and the API must never hold write rights. Deciding that after the
-- service is written means retrofitting a boundary onto code that grew without
-- one, which is the expensive order. Declaring it while there is nothing to break
-- costs one migration.
--
-- Why only canonical and release. Those two are what a reader of published
-- results needs: canonical is the projection the map consumes, release is the
-- delivery layer. Everything else is deliberately out of reach --
--   lab_data      the working estimates, including runs that were never published
--   validation    the answer key. Nothing that serves results may read it
--   proprietary   paid NDA smart-meter data
--   public_data   raw ingested sources, far larger than anything a reader needs
--   staging       scratch
-- A role that can see the answer key is a firewall with a door in it.
--
-- No LOGIN and no password. This is a group role, matching the shape the existing
-- roles already use (student_ro, researcher_rw, proprietary_ro are all NOLOGIN and
-- are reached through a login role that inherits them). The service's own login
-- role is created when there is a service to hold it; minting a credential before
-- anything can use it only creates something to leak.
--
-- Reversible: DROP OWNED BY pgdt_service_ro; DROP ROLE pgdt_service_ro;

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'pgdt_service_ro') THEN
    CREATE ROLE pgdt_service_ro NOLOGIN;
  END IF;
END $$;

COMMENT ON ROLE pgdt_service_ro IS
  'Read-only over canonical and release, for the Phase 1 service layer. Cannot see lab_data, validation, proprietary, public_data or staging. Group role: give a login role membership rather than granting it a password.';

GRANT USAGE ON SCHEMA canonical, release TO pgdt_service_ro;

GRANT SELECT ON ALL TABLES    IN SCHEMA canonical, release TO pgdt_service_ro;
GRANT SELECT ON ALL SEQUENCES IN SCHEMA canonical, release TO pgdt_service_ro;

-- Tables added later must inherit the same grant, or the role silently goes stale
-- and someone "fixes" it by handing out a wider one.
ALTER DEFAULT PRIVILEGES IN SCHEMA canonical, release
  GRANT SELECT ON TABLES TO pgdt_service_ro;
ALTER DEFAULT PRIVILEGES IN SCHEMA canonical, release
  GRANT SELECT ON SEQUENCES TO pgdt_service_ro;

-- Say the negative out loud. These are already absent, and this records that their
-- absence is a decision rather than an oversight.
REVOKE ALL ON SCHEMA lab_data, validation, proprietary, public_data, staging, raw_data, metadata
  FROM pgdt_service_ro;
