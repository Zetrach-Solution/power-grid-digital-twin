-- Reversal of migrate_063: canonical.station_features stored again as the table of migrate_006 (its 24 columns, its primary key and its two indexes), filled from
-- dbt_prod.station_features, with the readers' grants by role, a canonical.correction_log line, the catalogue row and the ledger row.
--
-- The rows are the model's, not the hand-built table's of before migrate_063: they differ from it only in the hour of the peak on the rows where hours tie
-- at the maximum (migrate_063's NOTICE and its correction_log line name how many), where the model names the earliest hour. The old tie choices cannot be
-- recomputed; a backup of the table taken before migrate_063 is the only copy of them. computed_at keeps the model's build time.
--
-- Order. Run this BEFORE the code of migrate_063's pull request is reverted. The reverted code builds dbt_prod.station_features as a table, and dbt replaces a
-- materialized view by a table with DROP ... CASCADE, which would drop the view this file removes; once this file has run nothing depends on dbt_prod any more.
-- After it, revert the pull request, so the hand-run builder (dt/foundation/build_station_features.py) and the strangler proof come back.
--
-- A database write: the Lead runs it under its own GO, on pgdt-db only, as a superuser, in one transaction:
--   (on ESI, as pgdt-svc, with that account's DOCKER_HOST) docker exec -i pgdt-db psql -X -U postgres -d lab_database -1 -v ON_ERROR_STOP=1 < db/rollback/063_station_features_from_dbt_prod_before.sql
-- The table is created and filled from the materialized view (one read of it, no scan of the estimate). No dbt run meanwhile.

DO $$
DECLARE
  got text;
BEGIN
  SELECT system_identifier::text INTO got FROM pg_control_system();
  -- The migration ran on the Windows warehouse; its result reached the record with the dump of T0 (2026-12-04T01:24:11Z).
  IF got IS DISTINCT FROM '7715257019992313899' THEN
    RAISE EXCEPTION 'the rollback of migrate_063 refuses to run: this server''s system_identifier is % and the warehouse of record''s is 7715257019992313899.', got;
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
  SELECT c.relkind, c.relowner::regrole::name INTO kind, owner_ FROM pg_class c WHERE c.oid = 'canonical.station_features'::regclass;
  IF kind IS DISTINCT FROM 'v' THEN
    RAISE EXCEPTION 'canonical.station_features is not a view (relkind %): nothing of migrate_063 to roll back', kind;
  END IF;
  SELECT string_agg(DISTINCT d.refobjid::regclass::text, ', ') INTO reads
    FROM pg_rewrite w JOIN pg_depend d ON d.objid = w.oid AND d.classid = 'pg_rewrite'::regclass AND d.refclassid = 'pg_class'::regclass
   WHERE w.ev_class = 'canonical.station_features'::regclass AND d.refobjid <> w.ev_class;
  IF reads IS DISTINCT FROM 'dbt_prod.station_features' THEN
    RAISE EXCEPTION 'canonical.station_features reads % (expected migrate_063''s view over dbt_prod.station_features): nothing to roll back', coalesce(reads, 'nothing');
  END IF;
  IF NOT (SELECT relispopulated FROM pg_class WHERE oid = 'dbt_prod.station_features'::regclass) THEN
    RAISE EXCEPTION 'dbt_prod.station_features is not populated: trigger the DAG pgdt_dbt by hand, then roll back';
  END IF;
  PERFORM 1 FROM dbt_prod.station_features LIMIT 1;             -- holds ACCESS SHARE to the end: no dbt refresh can start before the copy is done

  SELECT coalesce(array_agg(DISTINCT a.grantee::regrole::text), ARRAY[]::text[]) INTO readers
    FROM pg_class c, aclexplode(c.relacl) a
   WHERE c.oid = 'canonical.station_features'::regclass AND a.grantee <> c.relowner AND a.privilege_type = 'SELECT' AND a.grantee <> 0;

  DROP VIEW canonical.station_features;
  CREATE TABLE canonical.station_features (
    node_id            text        NOT NULL,
    utility            text        NOT NULL,
    station_key        text        NOT NULL,
    fiscal_year        int         NOT NULL,
    product            text        NOT NULL,
    run_id             text        NOT NULL,
    mean_mw            double precision,
    peak_mw            double precision,
    peak_ts            timestamptz,
    min_mw             double precision,
    load_factor        double precision,
    summer_peak_mw     double precision,
    winter_peak_mw     double precision,
    peak_month         int,
    min_day_load_mw    double precision,
    gross_peak_mw      double precision,
    pv_mean_mw         double precision,
    pv_peak_mw         double precision,
    reverse_hours      int,
    reverse_max_mw     double precision,
    src                text,
    confidence         text,
    n_hours            int,
    computed_at        timestamptz DEFAULT now(),
    PRIMARY KEY (node_id, fiscal_year, product)
  );
  INSERT INTO canonical.station_features
  SELECT node_id, utility, station_key, fiscal_year, product, run_id, mean_mw, peak_mw, peak_ts, min_mw, load_factor, summer_peak_mw, winter_peak_mw,
         peak_month, min_day_load_mw, gross_peak_mw, pv_mean_mw, pv_peak_mw, reverse_hours, reverse_max_mw, src, confidence, n_hours, computed_at
    FROM dbt_prod.station_features;
  GET DIAGNOSTICS n = ROW_COUNT;
  IF n <> (SELECT count(*) FROM dbt_prod.station_features) THEN
    RAISE EXCEPTION 'copied % rows (expected every row of dbt_prod.station_features)', n;
  END IF;
  CREATE INDEX ix_station_features_utility ON canonical.station_features (utility, fiscal_year, product);
  CREATE INDEX ix_station_features_key ON canonical.station_features (utility, station_key);
  EXECUTE format('ALTER TABLE canonical.station_features OWNER TO %I', owner_);
  COMMENT ON TABLE canonical.station_features IS
    'Per station, product (v5_blind, the blind estimate; v5r_reconciled, the reconciled one, which is not a validation claim) and fiscal year, a summary of the hourly estimate. STORED: restored by the rollback of migrate_063 from dbt_prod.station_features, and rebuilt by dt/foundation/build_station_features.py once the pull request of migrate_063 is reverted. No answer key.';
  COMMENT ON COLUMN canonical.station_features.min_day_load_mw IS 'The lowest net flow between 09:00 and 15:59: what limits the PV the station can take before net flow turns below zero.';
  COMMENT ON COLUMN canonical.station_features.confidence IS 'high: measured flow of the station (z1); med: measured shape (z1s); low: the model (z2).';
  REVOKE ALL ON canonical.station_features FROM PUBLIC;
  FOREACH r IN ARRAY readers LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
      EXECUTE format('GRANT SELECT ON canonical.station_features TO %I', r);
    END IF;
  END LOOP;

  INSERT INTO canonical.correction_log (actor, target, action, reason) VALUES
    ('rollback of migrate_063', 'canonical.station_features', 'stored again as the table of migrate_006, filled from dbt_prod.station_features',
     'the reversal of migrate_063; the tied peak hours keep the model''s earliest hour');

  UPDATE metadata.table_catalog
     SET description = 'Per-station summary of the hourly estimate, per product and fiscal year (peaks, seasonal peaks, daytime minimum, PV, hours below zero), STORED: restored from the dbt model by the rollback of migrate_063. Headroom, map, C4, C6, C9. No answer key',
         source = 'migrate_006'
   WHERE schema_name = 'canonical' AND table_name = 'station_features';
END $$;

DELETE FROM metadata.schema_migrations WHERE version = '063';
