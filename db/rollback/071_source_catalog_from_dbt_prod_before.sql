-- Reversal of migrate_071: canonical.source_catalog stored again as the table dt/foundation/build_canonical_roster.py created (its eight columns and its
-- primary key), filled from dbt_prod.source_catalog, with the readers' grants by role, a canonical.correction_log line, the catalogue row and the ledger row.
--
-- The rows are the seed's, which migrate_071 found equal to the builder's table before the swap but for its six named cells; those keep the seed's
-- neutral wording (no person or lab name comes back).
--
-- Order. Run this BEFORE the code of migrate_071's pull request is reverted; after it, revert the pull request, so the builder's list comes back.
--
-- A database write: the Lead runs it under its own GO, on pgdt-db only, as a superuser, in one transaction:
--   (on ESI, as pgdt-svc, with that account's DOCKER_HOST) docker exec -i pgdt-db psql -X -U postgres -d lab_database -1 -v ON_ERROR_STOP=1 < db/rollback/071_source_catalog_from_dbt_prod_before.sql
-- No dbt run meanwhile.

DO $$
DECLARE
  got text;
BEGIN
  SELECT system_identifier::text INTO got FROM pg_control_system();
  -- The migration ran on the Windows warehouse; its result reached the record with the dump of T0 (2026-12-04T01:24:11Z).
  IF got IS DISTINCT FROM '7715257019992313899' THEN
    RAISE EXCEPTION 'the rollback of migrate_071 refuses to run: this server''s system_identifier is % and the warehouse of record''s is 7715257019992313899.', got;
  END IF;
END $$;

SET LOCAL lock_timeout = '10s';

DO $$
DECLARE
  kind "char";
  owner_ name;
  reads text;
  readers text[];
  r text;
  n bigint;
BEGIN
  SELECT c.relkind, c.relowner::regrole::name INTO kind, owner_ FROM pg_class c WHERE c.oid = 'canonical.source_catalog'::regclass;
  IF kind IS DISTINCT FROM 'v' THEN
    RAISE EXCEPTION 'canonical.source_catalog is not a view (relkind %): nothing of migrate_071 to roll back', kind;
  END IF;
  SELECT string_agg(DISTINCT d.refobjid::regclass::text, ', ') INTO reads
    FROM pg_rewrite w JOIN pg_depend d ON d.objid = w.oid AND d.classid = 'pg_rewrite'::regclass AND d.refclassid = 'pg_class'::regclass
   WHERE w.ev_class = 'canonical.source_catalog'::regclass AND d.refobjid <> w.ev_class;
  IF reads IS DISTINCT FROM 'dbt_prod.source_catalog' THEN
    RAISE EXCEPTION 'canonical.source_catalog reads % (expected migrate_071''s view over dbt_prod.source_catalog): nothing to roll back', coalesce(reads, 'nothing');
  END IF;
  PERFORM 1 FROM dbt_prod.source_catalog LIMIT 1;              -- holds ACCESS SHARE to the end: no seed load can truncate it before the copy is done

  SELECT coalesce(array_agg(DISTINCT a.grantee::regrole::text), ARRAY[]::text[]) INTO readers
    FROM pg_class c, aclexplode(c.relacl) a
   WHERE c.oid = 'canonical.source_catalog'::regclass AND a.grantee <> c.relowner AND a.privilege_type = 'SELECT' AND a.grantee <> 0;

  DROP VIEW canonical.source_catalog;
  CREATE TABLE canonical.source_catalog (
    source_id  text PRIMARY KEY,
    kind       text,
    title      text,
    publisher  text,
    doc_date   date,
    url        text,
    local_path text,
    note       text
  );
  INSERT INTO canonical.source_catalog (source_id, kind, title, publisher, doc_date, url, local_path, note)
  SELECT source_id, kind, title, publisher, doc_date, url, local_path, note
    FROM dbt_prod.source_catalog;
  GET DIAGNOSTICS n = ROW_COUNT;
  IF n = 0 OR n <> (SELECT count(*) FROM dbt_prod.source_catalog) THEN
    RAISE EXCEPTION 'copied % rows (expected every row of dbt_prod.source_catalog, and some)', n;
  END IF;
  EXECUTE format('ALTER TABLE canonical.source_catalog OWNER TO %I', owner_);
  REVOKE ALL ON canonical.source_catalog FROM PUBLIC;
  FOREACH r IN ARRAY readers LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
      EXECUTE format('GRANT SELECT ON canonical.source_catalog TO %I', r);
    END IF;
  END LOOP;

  INSERT INTO canonical.correction_log (actor, target, action, reason) VALUES
    ('rollback of migrate_071', 'canonical.source_catalog', 'stored again as the builder''s table, filled from dbt_prod.source_catalog',
     'the reversal of migrate_071; the rows are the seed''s, which equalled the builder''s table before the swap but for the six cells migrate_071 names');

  UPDATE metadata.table_catalog
     SET description = 'The documents the register''s values rest on, one row per src_* id, STORED: restored from the dbt seed by the rollback of migrate_071',
         source = 'rollback of migrate_071'
   WHERE schema_name = 'canonical' AND table_name = 'source_catalog';
END $$;

DELETE FROM metadata.schema_migrations WHERE version = '071';
