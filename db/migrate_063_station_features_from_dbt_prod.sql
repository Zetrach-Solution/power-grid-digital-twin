-- migrate_063: canonical.station_features becomes a view over the prod target's build of the dbt model station_features, dbt_prod.station_features (2026-11-27)
--
-- Why. Convergence lane A, one writer per relation. The rows had two writers: the hand-run dt/foundation/build_station_features.py (DELETE and INSERT per product
-- and year) and the dbt model dbt/models/station_features.sql, built into dbt_prod by the Airflow DAG pgdt_dbt alone (migrate_061). The strangler proof
-- strangler_station_features_identical found them different only in the hour of the peak, on rows where hours tie at the maximum, and the model's hour (the
-- earliest of the tied hours) is the agreed answer. One definition is enough (decision 0049: dbt defines a dataset). This file keeps the readers' name, their 24
-- columns in the same order with the same types, and their grants, and points the name at the model: the builder, and the proof that compared the two, are
-- retired in the same pull request. The readers, all read only: dt/foundation/hc_engine.py, build_national_atlas.py and build_national_studio.py,
-- dt/validate/tier_notes.py, contracts C4, C6 and C9 (governance/check_contracts.py), the lineage names of orchestration/lineage_datasets.py and
-- orchestration/dags/pgdt_verify.py, and dbt_runner's SELECT of migrate_047 (the source declaration C43 needs). None of them writes it.
--
-- What it does, in one transaction:
--   * preconditions: dbt_prod exists and is owned by dbt_runner (migrate_061); dbt_prod.station_features exists as dbt builds it (a materialized view owned by
--     dbt_runner, populated, with the 24 columns and types pinned below, which are migrate_006's); canonical.station_features is still the table of migrate_006
--     (the same 24 columns and types), owned by a superuser, with no row-level security, no trigger, no view over it and no foreign key to it, and with its
--     catalogue row; the model's rows are fresh (computed_at at or after the newest registration of the runs they carry in lab_data.estimation_run, which
--     persist sets to now() on every write of a run's rows); and the rows equal the table's but for the tied peak hours, bounded below. A failed precondition
--     stops the file and changes nothing.
--   * the bound on the difference: the same key set both ways (node_id, product, fiscal_year); every column equal but peak_ts and peak_month (mean_mw,
--     load_factor and pv_mean_mw to the strangler macro's relative 1e-12, every other column exactly; computed_at is each one's own build time and is left
--     out); peak_month never differs alone; on every row whose peak_ts differs, peak_mw is equal, the stored hour reaches peak_mw in the estimate, the model's
--     hour reaches it, and no earlier hour does (the model's hour is the earliest that reaches the maximum). That per-row proof is the guard. The number of
--     such rows is pinned as well: exactly 1,588, the Lead's read-only count on pgdt-db of 2026-11-28 (both relations 11,928 rows; 1,588 differ on peak_ts
--     and peak_month, all of them on peak_ts, across the ten utilities; #1930's changelog recorded 1,593 before the rule). A different count, or any other
--     difference, is not the diagnosed one: the file refuses, and the difference is measured again.
--   * the swap: DROP TABLE canonical.station_features (RESTRICT: a relation that depends on it stops the file); CREATE VIEW canonical.station_features AS the
--     24 columns of dbt_prod.station_features; the owner is the table's owner, a superuser, so the view reads dbt_prod without any grant on it and dbt_prod
--     stays closed to every other role (migrate_061); PUBLIC revoked, every write a default privilege of canonical gave the new relation revoked, and SELECT
--     granted again to exactly the roles that held it; one canonical.correction_log line (the tied hours that change); the catalogue row says so (source
--     migrate_063).
--
-- computed_at survives with the same meaning: now() inside the model's definition, the time of the last dbt build, as it was the time of the builder's insert.
--
-- Who rebuilds. Airflow: a manual run of the DAG pgdt_dbt builds the whole project, this model among it, as dbt_runner. A scheduled run (every 15 minutes) selects
-- only what reads the flow input, which this model does not, so after a persist of the estimate (a new run, or the register or the key bridge changed) the DAG is
-- triggered by hand (RUNBOOK.md). dbt keeps the relation across builds (a refresh, never a replace: materialized_view with full_refresh false), so this view
-- survives every build; a replace would end in DROP ... CASCADE and take the view with it. A refresh holds ACCESS EXCLUSIVE on dbt_prod.station_features
-- while it runs, so a reader of canonical.station_features waits for it.
--
-- The firewall is unchanged: the model reads the estimate (lab_data.estimated_demand_fy2024 and its _v5r view), the register (lab_data.substation_master) and
-- the register-key bridge's master rows (canonical.v_station_key_master), as the builder did. This file reads the two relations it compares, the estimate for
-- the tied stations alone (the model's own sources and run ids), lab_data.estimation_run (the registration times) and the catalogue: nothing of the answer
-- key or the held data.
--
-- Lock. The table is locked in SHARE ROW EXCLUSIVE mode before it is compared (no other writer; readers go on until the DROP), and the first read of the model
-- holds ACCESS SHARE to the end, so no dbt refresh can interleave; lock_timeout makes the file fail, not queue, if either is busy. Apply it when no dbt run is in
-- progress.
--
-- Order. Needs 006 (the table), 047 (dbt_runner reads it), 061 (the schema) and one prod build of the model as a materialized view: merge the pull request
-- that carries this file, let the Airflow clone take the merged DAG and dbt project, trigger pgdt_dbt by hand once (dbt replaces the table it built before by
-- the materialized view; nothing depends on it yet), then apply this file. Refuses to run on any server but pgdt-db (the same pin as 030 to 062).
-- Idempotent: a second run finds the view over dbt_prod.station_features, skips the swap and still runs the assertions.
-- Ends with assertions: the view, its owner a superuser, reading dbt_prod.station_features and nothing else, the 24 columns in order with the pinned types on
-- both relations, not a security_invoker view, no write held by anyone, nothing for PUBLIC on the view, on dbt_prod.station_features or on dbt_prod, every role
-- that holds SELECT and has USAGE on canonical reads a row as itself, dbt_runner neither owner nor member of the owner nor able to create in canonical, both
-- products with the same number of rows (C6's rule) and, on the run that swapped, the rows per product unchanged, the rows fresh, the correction_log line and
-- the catalogue row.
--
-- No transaction control in this file, so governance/migration_engine_reads.py can rehearse it inside a rolled-back transaction, and db/apply_migrations.py runs it in one
-- transaction with its ledger row (db/migration_txn.py).
-- Reversal: db/rollback/063_station_features_from_dbt_prod_before.sql (the table of migrate_006 again, filled from dbt_prod.station_features, with its key, its
--           indexes and the readers' grants, a correction_log line, the catalogue row, the ledger row), run BEFORE the code of this pull request is reverted:
--           reverted code builds the model as a table, and that replace would drop this view.

-- 0. the refusal: only the development server
DO $$
DECLARE
  got text;
BEGIN
  SELECT system_identifier::text INTO got FROM pg_control_system();
  IF got IS DISTINCT FROM '7652183840304943142' THEN
    RAISE EXCEPTION 'migrate_063 refuses to run: this server''s system_identifier is % and pgdt-db''s is 7652183840304943142.', got;
  END IF;
END $$;

SET LOCAL lock_timeout = '10s';

-- 1. the preconditions and the swap. A second run finds the view over dbt_prod and goes straight to the assertions.
DO $$
DECLARE
  -- migrate_006's columns of canonical.station_features, in order, with their types: the readers' shape, kept by the view
  typed constant text := 'node_id text, utility text, station_key text, fiscal_year integer, product text, run_id text, mean_mw double precision, '
                         'peak_mw double precision, peak_ts timestamp with time zone, min_mw double precision, load_factor double precision, '
                         'summer_peak_mw double precision, winter_peak_mw double precision, peak_month integer, min_day_load_mw double precision, '
                         'gross_peak_mw double precision, pv_mean_mw double precision, pv_peak_mw double precision, reverse_hours integer, '
                         'reverse_max_mw double precision, src text, confidence text, n_hours integer, computed_at timestamp with time zone';
  expected_ties constant bigint := 1588;                        -- the Lead's read-only count of the tied rows, pgdt-db, 2026-11-28: a different count refuses
  kind "char";
  prod_kind "char";
  owner_ name;
  owner_super boolean;
  reads text;
  stored_cols text;
  prod_cols text;
  blocker text;
  newest timestamptz;
  built timestamptz;
  rows_before text;
  n_rows bigint;
  n_keys bigint;
  only_one_side bigint;
  other_differs bigint;
  month_alone bigint;
  n_ties bigint;
  ties_by_product text;
  not_a_tie bigint;
  stored_not_at_peak bigint;
  dbt_not_at_peak bigint;
  earlier_reaches bigint;
  readers text[];
  writers text[];
  r text;
BEGIN
  SELECT ro.rolname INTO owner_ FROM pg_namespace n JOIN pg_roles ro ON ro.oid = n.nspowner WHERE n.nspname = 'dbt_prod';
  IF owner_ IS DISTINCT FROM 'dbt_runner' THEN
    RAISE EXCEPTION 'migrate_063: dbt_prod is owned by % (expected dbt_runner): apply migrate_061 first', coalesce(owner_, 'nobody: it does not exist');
  END IF;
  IF to_regclass('dbt_prod.station_features') IS NULL THEN
    RAISE EXCEPTION 'migrate_063: dbt_prod.station_features does not exist: trigger the DAG pgdt_dbt by hand once after the pull request of this file merged, then apply';
  END IF;
  SELECT c.relkind, c.relowner::regrole::name INTO prod_kind, owner_ FROM pg_class c WHERE c.oid = 'dbt_prod.station_features'::regclass;
  IF prod_kind <> 'm' THEN
    RAISE EXCEPTION 'migrate_063: dbt_prod.station_features is not a materialized view (relkind %): it was built by code older than this file''s; run the DAG pgdt_dbt at the merged head', prod_kind;
  END IF;
  IF owner_ <> 'dbt_runner' THEN
    RAISE EXCEPTION 'migrate_063: dbt_prod.station_features is owned by %, not by dbt_runner, so dbt could not refresh it', owner_;
  END IF;
  IF NOT (SELECT relispopulated FROM pg_class WHERE oid = 'dbt_prod.station_features'::regclass) THEN
    RAISE EXCEPTION 'migrate_063: dbt_prod.station_features is not populated';
  END IF;
  PERFORM 1 FROM dbt_prod.station_features LIMIT 1;             -- holds ACCESS SHARE to the end: no dbt refresh can start before the swap is done

  SELECT string_agg(a.attname || ' ' || format_type(a.atttypid, a.atttypmod), ', ' ORDER BY a.attnum) INTO prod_cols
    FROM pg_attribute a WHERE a.attrelid = 'dbt_prod.station_features'::regclass AND a.attnum > 0 AND NOT a.attisdropped;
  IF prod_cols IS DISTINCT FROM typed THEN
    RAISE EXCEPTION 'migrate_063: dbt_prod.station_features has the columns (%), expected migrate_006''s (%)', prod_cols, typed;
  END IF;

  IF to_regclass('canonical.station_features') IS NULL THEN
    RAISE EXCEPTION 'migrate_063: canonical.station_features does not exist';
  END IF;
  SELECT c.relkind INTO kind FROM pg_class c WHERE c.oid = 'canonical.station_features'::regclass;
  IF kind = 'v' THEN
    SELECT string_agg(DISTINCT d.refobjid::regclass::text, ', ') INTO reads
      FROM pg_rewrite w JOIN pg_depend d ON d.objid = w.oid AND d.classid = 'pg_rewrite'::regclass AND d.refclassid = 'pg_class'::regclass
     WHERE w.ev_class = 'canonical.station_features'::regclass AND d.refobjid <> w.ev_class;
    IF reads = 'dbt_prod.station_features' THEN
      RAISE NOTICE 'migrate_063: canonical.station_features is already the view over dbt_prod.station_features';
      RETURN;
    END IF;
    RAISE EXCEPTION 'migrate_063: canonical.station_features is a view over % (expected migrate_006''s table, or this file''s view over dbt_prod.station_features)', coalesce(reads, 'nothing');
  END IF;
  IF kind IS DISTINCT FROM 'r' THEN
    RAISE EXCEPTION 'migrate_063: canonical.station_features is neither the table of migrate_006 nor the view of this file (relkind %)', kind;
  END IF;

  SELECT ro.rolsuper, c.relowner::regrole::name INTO owner_super, owner_
    FROM pg_class c JOIN pg_roles ro ON ro.oid = c.relowner WHERE c.oid = 'canonical.station_features'::regclass;
  IF NOT owner_super THEN
    RAISE EXCEPTION 'migrate_063: canonical.station_features is owned by %, which is not a superuser; the view would need a grant on dbt_prod', owner_;
  END IF;
  SELECT string_agg(a.attname || ' ' || format_type(a.atttypid, a.atttypmod), ', ' ORDER BY a.attnum) INTO stored_cols
    FROM pg_attribute a WHERE a.attrelid = 'canonical.station_features'::regclass AND a.attnum > 0 AND NOT a.attisdropped;
  IF stored_cols IS DISTINCT FROM typed THEN
    RAISE EXCEPTION 'migrate_063: the columns differ: canonical.station_features has (%), migrate_006 created (%)', stored_cols, typed;
  END IF;

  -- what a view cannot carry over, and what DROP would take with it: refused, not dropped
  IF (SELECT relrowsecurity FROM pg_class WHERE oid = 'canonical.station_features'::regclass) THEN
    RAISE EXCEPTION 'migrate_063: canonical.station_features has row-level security, which a view over dbt_prod would not keep';
  END IF;
  SELECT string_agg(t.tgname, ', ') INTO blocker FROM pg_trigger t WHERE t.tgrelid = 'canonical.station_features'::regclass AND NOT t.tgisinternal;
  IF blocker IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_063: canonical.station_features has the trigger(s) %: something writes through it', blocker;
  END IF;
  SELECT string_agg(DISTINCT w.ev_class::regclass::text, ', ') INTO blocker
    FROM pg_depend d JOIN pg_rewrite w ON w.oid = d.objid AND d.classid = 'pg_rewrite'::regclass
   WHERE d.refclassid = 'pg_class'::regclass AND d.refobjid = 'canonical.station_features'::regclass AND w.ev_class <> d.refobjid;
  IF blocker IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_063: % depend(s) on canonical.station_features: a DROP would stop on it', blocker;
  END IF;
  SELECT string_agg(conname || ' on ' || conrelid::regclass::text, ', ') INTO blocker
    FROM pg_constraint WHERE confrelid = 'canonical.station_features'::regclass;
  IF blocker IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_063: the foreign key(s) % reference canonical.station_features', blocker;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM metadata.table_catalog WHERE schema_name = 'canonical' AND table_name = 'station_features') THEN
    RAISE EXCEPTION 'migrate_063: canonical.station_features has no catalogue row in metadata.table_catalog (contract C28 holds one)';
  END IF;

  LOCK TABLE canonical.station_features IN SHARE ROW EXCLUSIVE MODE;   -- no other writer until the end; readers go on until the DROP

  -- the model's rows are fresh: built at or after the newest registration of the runs they carry (persist sets created_at to now() on every write of a run)
  SELECT max(e.created_at) INTO newest
    FROM lab_data.estimation_run e WHERE e.run_id IN (SELECT DISTINCT run_id FROM dbt_prod.station_features);
  SELECT min(computed_at) INTO built FROM dbt_prod.station_features;
  IF newest IS NULL THEN
    RAISE EXCEPTION 'migrate_063: none of the runs dbt_prod.station_features carries is registered in lab_data.estimation_run, so its freshness cannot be judged';
  END IF;
  IF built IS NULL OR built < newest THEN
    RAISE EXCEPTION 'migrate_063: dbt_prod.station_features was built at % and a run it carries was written at %: trigger the DAG pgdt_dbt, then apply', built, newest;
  END IF;

  -- the row count of each product before any write, for the closing assertions (local to this transaction)
  SELECT coalesce(string_agg(product || '=' || k, ',' ORDER BY product), '') INTO rows_before
    FROM (SELECT product, count(*) AS k FROM canonical.station_features GROUP BY product) c;
  PERFORM set_config('pgdt.migrate_063_rows_before', rows_before, true);

  SELECT count(*), count(DISTINCT (node_id, product, fiscal_year)) INTO n_rows, n_keys FROM dbt_prod.station_features;
  IF n_rows = 0 OR n_rows <> n_keys THEN
    RAISE EXCEPTION 'migrate_063: dbt_prod.station_features has % rows over % keys (expected one row per key, and some rows)', n_rows, n_keys;
  END IF;

  -- the bound, 1: the same keys both ways
  SELECT count(*) INTO only_one_side FROM (
    (SELECT node_id, product, fiscal_year FROM dbt_prod.station_features
     EXCEPT SELECT node_id, product, fiscal_year FROM canonical.station_features)
    UNION ALL
    (SELECT node_id, product, fiscal_year FROM canonical.station_features
     EXCEPT SELECT node_id, product, fiscal_year FROM dbt_prod.station_features)) k;
  IF only_one_side <> 0 THEN
    RAISE EXCEPTION 'migrate_063: % key(s) are in one of dbt_prod.station_features and canonical.station_features only: not the diagnosed difference (tied hours alone); measure it again', only_one_side;
  END IF;

  -- the bound, 2: no column differs but peak_ts and peak_month (the three averages to the strangler macro's relative 1e-12, every other column exactly)
  SELECT count(*) INTO other_differs
    FROM canonical.station_features s JOIN dbt_prod.station_features d USING (node_id, product, fiscal_year)
   WHERE s.utility IS DISTINCT FROM d.utility OR s.station_key IS DISTINCT FROM d.station_key OR s.run_id IS DISTINCT FROM d.run_id
      OR s.peak_mw IS DISTINCT FROM d.peak_mw OR s.min_mw IS DISTINCT FROM d.min_mw
      OR s.summer_peak_mw IS DISTINCT FROM d.summer_peak_mw OR s.winter_peak_mw IS DISTINCT FROM d.winter_peak_mw
      OR s.min_day_load_mw IS DISTINCT FROM d.min_day_load_mw OR s.gross_peak_mw IS DISTINCT FROM d.gross_peak_mw
      OR s.pv_peak_mw IS DISTINCT FROM d.pv_peak_mw OR s.reverse_hours IS DISTINCT FROM d.reverse_hours
      OR s.reverse_max_mw IS DISTINCT FROM d.reverse_max_mw OR s.src IS DISTINCT FROM d.src
      OR s.confidence IS DISTINCT FROM d.confidence OR s.n_hours IS DISTINCT FROM d.n_hours
      OR (s.mean_mw IS NULL) <> (d.mean_mw IS NULL) OR abs(s.mean_mw - d.mean_mw) > 1e-12 * greatest(abs(s.mean_mw), abs(d.mean_mw))
      OR (s.load_factor IS NULL) <> (d.load_factor IS NULL) OR abs(s.load_factor - d.load_factor) > 1e-12 * greatest(abs(s.load_factor), abs(d.load_factor))
      OR (s.pv_mean_mw IS NULL) <> (d.pv_mean_mw IS NULL) OR abs(s.pv_mean_mw - d.pv_mean_mw) > 1e-12 * greatest(abs(s.pv_mean_mw), abs(d.pv_mean_mw));
  IF other_differs <> 0 THEN
    RAISE EXCEPTION 'migrate_063: % key(s) differ in a column other than peak_ts and peak_month: not the diagnosed difference (tied hours alone); measure it again', other_differs;
  END IF;
  SELECT count(*) INTO month_alone
    FROM canonical.station_features s JOIN dbt_prod.station_features d USING (node_id, product, fiscal_year)
   WHERE s.peak_month IS DISTINCT FROM d.peak_month AND s.peak_ts IS NOT DISTINCT FROM d.peak_ts;
  IF month_alone <> 0 THEN
    RAISE EXCEPTION 'migrate_063: % key(s) differ in peak_month with the same peak_ts: not the diagnosed difference; measure it again', month_alone;
  END IF;

  -- the bound, 3: the rows whose peak_ts differs, exactly expected_ties of them, each a tie at the maximum
  SELECT coalesce(sum(k), 0), coalesce(string_agg(product || ' ' || k, ', ' ORDER BY product), 'none') INTO n_ties, ties_by_product FROM (
    SELECT product, count(*) AS k
      FROM canonical.station_features s JOIN dbt_prod.station_features d USING (node_id, product, fiscal_year)
     WHERE s.peak_ts IS DISTINCT FROM d.peak_ts
     GROUP BY product) t;
  IF n_ties <> expected_ties THEN
    RAISE EXCEPTION 'migrate_063: % row(s) differ in peak_ts (%), not the % tied rows the Lead counted read only on 2026-11-28: not the diagnosed difference; measure it again', n_ties, ties_by_product, expected_ties;
  END IF;
  SELECT count(*) INTO not_a_tie
    FROM canonical.station_features s JOIN dbt_prod.station_features d USING (node_id, product, fiscal_year)
   WHERE s.peak_ts IS DISTINCT FROM d.peak_ts AND (s.peak_mw IS NULL OR s.peak_mw IS DISTINCT FROM d.peak_mw);
  IF not_a_tie <> 0 THEN
    RAISE EXCEPTION 'migrate_063: % row(s) differ in peak_ts with a different or empty peak_mw: not a tie; measure it again', not_a_tie;
  END IF;
  -- and a tie in the estimate itself: both hours reach peak_mw, and no hour before the model's does. The model's sources and run ids, the tied stations alone.
  WITH tie AS (
    SELECT s.product, s.utility, s.station_key, s.run_id, s.peak_mw, s.peak_ts AS stored_ts, d.peak_ts AS dbt_ts
      FROM canonical.station_features s JOIN dbt_prod.station_features d USING (node_id, product, fiscal_year)
     WHERE s.peak_ts IS DISTINCT FROM d.peak_ts
  ),
  checked AS (
    SELECT t.*,
           CASE t.product
             WHEN 'v5_blind' THEN EXISTS (SELECT 1 FROM lab_data.estimated_demand_fy2024 e
                                           WHERE e.utility = t.utility AND e.station_id = t.station_key AND e.run_id = t.run_id
                                             AND e.ts = t.stored_ts AND e.demand_net_mw::double precision = t.peak_mw)
             WHEN 'v5r_reconciled' THEN EXISTS (SELECT 1 FROM lab_data.estimated_demand_fy2024_v5r e
                                           WHERE e.utility = t.utility AND e.station_id = t.station_key AND e.run_id = t.run_id
                                             AND e.ts = t.stored_ts AND e.demand_net_mw::double precision = t.peak_mw)
           END AS stored_at_peak,
           CASE t.product
             WHEN 'v5_blind' THEN EXISTS (SELECT 1 FROM lab_data.estimated_demand_fy2024 e
                                           WHERE e.utility = t.utility AND e.station_id = t.station_key AND e.run_id = t.run_id
                                             AND e.ts = t.dbt_ts AND e.demand_net_mw::double precision = t.peak_mw)
             WHEN 'v5r_reconciled' THEN EXISTS (SELECT 1 FROM lab_data.estimated_demand_fy2024_v5r e
                                           WHERE e.utility = t.utility AND e.station_id = t.station_key AND e.run_id = t.run_id
                                             AND e.ts = t.dbt_ts AND e.demand_net_mw::double precision = t.peak_mw)
           END AS dbt_at_peak,
           CASE t.product
             WHEN 'v5_blind' THEN EXISTS (SELECT 1 FROM lab_data.estimated_demand_fy2024 e
                                           WHERE e.utility = t.utility AND e.station_id = t.station_key AND e.run_id = t.run_id
                                             AND e.ts < t.dbt_ts AND e.demand_net_mw::double precision >= t.peak_mw)
             WHEN 'v5r_reconciled' THEN EXISTS (SELECT 1 FROM lab_data.estimated_demand_fy2024_v5r e
                                           WHERE e.utility = t.utility AND e.station_id = t.station_key AND e.run_id = t.run_id
                                             AND e.ts < t.dbt_ts AND e.demand_net_mw::double precision >= t.peak_mw)
           END AS earlier
      FROM tie t
  )
  SELECT count(*) FILTER (WHERE stored_at_peak IS NOT TRUE),
         count(*) FILTER (WHERE dbt_at_peak IS NOT TRUE),
         count(*) FILTER (WHERE earlier IS NOT FALSE)
    INTO stored_not_at_peak, dbt_not_at_peak, earlier_reaches
    FROM checked;
  IF stored_not_at_peak <> 0 OR dbt_not_at_peak <> 0 OR earlier_reaches <> 0 THEN
    RAISE EXCEPTION 'migrate_063: of % tied row(s), % stored hour(s) and % model hour(s) do not reach peak_mw in the estimate, and % model hour(s) have an earlier hour that reaches it: not the earliest-hour rule; measure it again',
      n_ties, stored_not_at_peak, dbt_not_at_peak, earlier_reaches;
  END IF;
  RAISE NOTICE 'migrate_063: % row(s) where hours tie at the maximum take the model''s hour, the earliest of them (%)', n_ties, ties_by_product;

  -- who may read it today: kept as it is, by role, after the swap
  SELECT coalesce(array_agg(DISTINCT a.grantee::regrole::text), ARRAY[]::text[]) INTO readers
    FROM pg_class c, aclexplode(c.relacl) a
   WHERE c.oid = 'canonical.station_features'::regclass AND a.grantee <> c.relowner AND a.privilege_type = 'SELECT' AND a.grantee <> 0;

  DROP TABLE canonical.station_features;
  CREATE VIEW canonical.station_features AS
   SELECT node_id, utility, station_key, fiscal_year, product, run_id, mean_mw, peak_mw, peak_ts, min_mw, load_factor, summer_peak_mw, winter_peak_mw,
          peak_month, min_day_load_mw, gross_peak_mw, pv_mean_mw, pv_peak_mw, reverse_hours, reverse_max_mw, src, confidence, n_hours, computed_at
     FROM dbt_prod.station_features;
  EXECUTE format('ALTER VIEW canonical.station_features OWNER TO %I', owner_);

  COMMENT ON VIEW canonical.station_features IS
    'Per station, product (v5_blind, the blind estimate; v5r_reconciled, the reconciled one, which is not a validation claim) and fiscal year, a summary of the hourly estimate: mean, peak and lowest net flow, seasonal peaks, the hour (the earliest of tied hours) and month of the peak, the lowest net flow between 09:00 and 15:59, PV, and the hours of net flow below zero, with the run, the method layer and its confidence. A view over dbt_prod.station_features, the dbt model station_features (dbt/models/station_features.sql) as the prod target builds it, which a manual run of the Airflow DAG pgdt_dbt does; computed_at is the time of that build. Read by the headroom calculation, the map and contracts C4, C6 and C9. Computed from the estimate, the register and the master rows of the register-key bridge (no answer key, no held device). migrate_063.';
  REVOKE ALL ON canonical.station_features FROM PUBLIC;

  -- canonical's default privileges may give a role writes on every new relation: no one but the owner keeps a write on the view
  SELECT coalesce(array_agg(DISTINCT a.grantee::regrole::text), ARRAY[]::text[]) INTO writers
    FROM pg_class c, aclexplode(c.relacl) a
   WHERE c.oid = 'canonical.station_features'::regclass AND a.grantee <> c.relowner AND a.grantee <> 0
     AND a.privilege_type IN ('INSERT', 'UPDATE', 'DELETE', 'TRUNCATE', 'REFERENCES', 'TRIGGER');
  FOREACH r IN ARRAY writers LOOP
    EXECUTE format('REVOKE INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER ON canonical.station_features FROM %I', r);
  END LOOP;
  FOREACH r IN ARRAY readers LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
      EXECUTE format('GRANT SELECT ON canonical.station_features TO %I', r);
    END IF;
  END LOOP;

  INSERT INTO canonical.correction_log (actor, target, action, reason) VALUES
    ('migrate_063', 'canonical.station_features',
     format('replaced the hand-built table by a view over dbt_prod.station_features; %s row(s) where hours tie at the maximum take the model''s hour, the earliest of them (%s)', n_ties, ties_by_product),
     'one writer per relation: the dbt model station_features is the definition (decision 0049); the hand-run builder dt/foundation/build_station_features.py and the strangler proof that compared the two are retired');

  UPDATE metadata.table_catalog
     SET description = 'Per-station summary of the hourly estimate, per product and fiscal year (peaks, seasonal peaks, daytime minimum, PV, hours below zero): a view over the dbt model station_features as the prod target builds it, rebuilt by a manual Airflow run after a persist. Headroom, map, C4, C6, C9. No answer key',
         source = 'migrate_063'
   WHERE schema_name = 'canonical' AND table_name = 'station_features';
END $$;

-- 2. the assertions, on every run
DO $$
DECLARE
  typed constant text := 'node_id text, utility text, station_key text, fiscal_year integer, product text, run_id text, mean_mw double precision, '
                         'peak_mw double precision, peak_ts timestamp with time zone, min_mw double precision, load_factor double precision, '
                         'summer_peak_mw double precision, winter_peak_mw double precision, peak_month integer, min_day_load_mw double precision, '
                         'gross_peak_mw double precision, pv_mean_mw double precision, pv_peak_mw double precision, reverse_hours integer, '
                         'reverse_max_mw double precision, src text, confidence text, n_hours integer, computed_at timestamp with time zone';
  v record;
  bad text;
  cols text;
  prod_cols text;
  r text;
  seen boolean;
  rows_before text;
  rows_now text;
  n_products bigint;
  n_counts bigint;
  newest timestamptz;
  built timestamptz;
BEGIN
  SELECT c.relkind, c.reloptions, ro.rolsuper, c.relowner INTO v
    FROM pg_class c JOIN pg_roles ro ON ro.oid = c.relowner WHERE c.oid = 'canonical.station_features'::regclass;
  IF v.relkind <> 'v' THEN
    RAISE EXCEPTION 'migrate_063: canonical.station_features is not a view (relkind %)', v.relkind;
  END IF;
  IF NOT v.rolsuper THEN
    RAISE EXCEPTION 'migrate_063: canonical.station_features is not owned by a superuser, so its readers could not read dbt_prod through it';
  END IF;
  IF v.reloptions IS NOT NULL AND EXISTS (SELECT 1 FROM unnest(v.reloptions) o WHERE o ILIKE 'security_invoker=%' AND o NOT ILIKE 'security_invoker=false') THEN
    RAISE EXCEPTION 'migrate_063: canonical.station_features is a security_invoker view: its readers would need a grant on dbt_prod';
  END IF;

  -- it reads dbt_prod.station_features and nothing else
  SELECT string_agg(DISTINCT d.refobjid::regclass::text, ', ') INTO bad
    FROM pg_rewrite w JOIN pg_depend d ON d.objid = w.oid AND d.classid = 'pg_rewrite'::regclass AND d.refclassid = 'pg_class'::regclass
   WHERE w.ev_class = 'canonical.station_features'::regclass AND d.refobjid <> w.ev_class;
  IF bad IS DISTINCT FROM 'dbt_prod.station_features' THEN
    RAISE EXCEPTION 'migrate_063: canonical.station_features reads % (expected dbt_prod.station_features alone)', coalesce(bad, 'nothing');
  END IF;
  IF (SELECT relkind FROM pg_class WHERE oid = 'dbt_prod.station_features'::regclass) <> 'm' THEN
    RAISE EXCEPTION 'migrate_063: dbt_prod.station_features is not a materialized view';
  END IF;
  IF (SELECT relowner::regrole::name FROM pg_class WHERE oid = 'dbt_prod.station_features'::regclass) <> 'dbt_runner' THEN
    RAISE EXCEPTION 'migrate_063: dbt_prod.station_features is not owned by dbt_runner';
  END IF;

  -- the 24 columns of migrate_006, in order, with their types, on the view and on the model
  SELECT string_agg(a.attname || ' ' || format_type(a.atttypid, a.atttypmod), ', ' ORDER BY a.attnum) INTO cols
    FROM pg_attribute a WHERE a.attrelid = 'canonical.station_features'::regclass AND a.attnum > 0 AND NOT a.attisdropped;
  SELECT string_agg(a.attname || ' ' || format_type(a.atttypid, a.atttypmod), ', ' ORDER BY a.attnum) INTO prod_cols
    FROM pg_attribute a WHERE a.attrelid = 'dbt_prod.station_features'::regclass AND a.attnum > 0 AND NOT a.attisdropped;
  IF cols IS DISTINCT FROM typed THEN
    RAISE EXCEPTION 'migrate_063: canonical.station_features has the columns (%), expected migrate_006''s (%)', cols, typed;
  END IF;
  IF prod_cols IS DISTINCT FROM typed THEN
    RAISE EXCEPTION 'migrate_063: the view (%) and dbt_prod.station_features (%) differ in their columns or types', cols, prod_cols;
  END IF;

  -- no write held by anyone but the owner, nothing for PUBLIC; dbt_prod and its relation stay closed
  SELECT string_agg(DISTINCT CASE WHEN a.grantee = 0 THEN 'PUBLIC' ELSE a.grantee::regrole::text END || ':' || a.privilege_type, ' ') INTO bad
    FROM pg_class c, aclexplode(c.relacl) a
   WHERE c.oid = 'canonical.station_features'::regclass AND a.grantee <> c.relowner
     AND (a.grantee = 0 OR a.privilege_type IN ('INSERT', 'UPDATE', 'DELETE', 'TRUNCATE', 'REFERENCES', 'TRIGGER'));
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_063: canonical.station_features grants more than SELECT, or anything to PUBLIC: %', bad;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_class c, aclexplode(c.relacl) a WHERE c.oid = 'dbt_prod.station_features'::regclass AND a.grantee = 0) THEN
    RAISE EXCEPTION 'migrate_063: PUBLIC holds a privilege on dbt_prod.station_features';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_namespace n, aclexplode(n.nspacl) a WHERE n.nspname = 'dbt_prod' AND a.grantee <> n.nspowner) THEN
    RAISE EXCEPTION 'migrate_063: a role other than dbt_runner holds a privilege on the schema dbt_prod';
  END IF;

  -- readable, not only granted: every role that holds SELECT and could read before (USAGE on canonical) reads a row as itself, where the owner sees one
  IF EXISTS (SELECT 1 FROM canonical.station_features) THEN
    FOR r IN SELECT DISTINCT a.grantee::regrole::text FROM pg_class c, aclexplode(c.relacl) a
              WHERE c.oid = 'canonical.station_features'::regclass AND a.grantee <> c.relowner AND a.grantee <> 0 AND a.privilege_type = 'SELECT'
                AND has_schema_privilege(a.grantee, 'canonical', 'USAGE') LOOP
      EXECUTE format('SET LOCAL ROLE %I', r);
      EXECUTE 'SELECT EXISTS (SELECT 1 FROM canonical.station_features)' INTO seen;
      RESET ROLE;
      IF NOT seen THEN
        RAISE EXCEPTION 'migrate_063: % holds SELECT on canonical.station_features but reads no row of it', r;
      END IF;
    END LOOP;
  END IF;

  -- dbt_runner builds the rows and nothing more: not the view's owner nor a member of it, no CREATE in canonical
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dbt_runner') THEN
    IF pg_has_role('dbt_runner', v.relowner, 'USAGE') THEN
      RAISE EXCEPTION 'migrate_063: dbt_runner owns canonical.station_features or is a member of its owner';
    END IF;
    IF has_schema_privilege('dbt_runner', 'canonical', 'CREATE') THEN
      RAISE EXCEPTION 'migrate_063: dbt_runner can create objects in canonical';
    END IF;
  END IF;

  -- both products, the same number of rows each (contract C6's rule); on the run that swapped, the rows per product as before
  SELECT count(*), count(DISTINCT k) INTO n_products, n_counts
    FROM (SELECT product, count(*) AS k FROM canonical.station_features WHERE fiscal_year = 2024 GROUP BY product) c
   WHERE product IN ('v5_blind', 'v5r_reconciled');
  IF n_products <> 2 OR n_counts <> 1 THEN
    RAISE EXCEPTION 'migrate_063: canonical.station_features does not hold both products with the same number of rows (C6)';
  END IF;
  rows_before := current_setting('pgdt.migrate_063_rows_before', true);
  IF rows_before IS NOT NULL AND rows_before <> '' THEN
    SELECT coalesce(string_agg(product || '=' || k, ',' ORDER BY product), '') INTO rows_now
      FROM (SELECT product, count(*) AS k FROM canonical.station_features GROUP BY product) c;
    IF rows_now IS DISTINCT FROM rows_before THEN
      RAISE EXCEPTION 'migrate_063: canonical.station_features holds % rows per product; before the swap it held %', rows_now, rows_before;
    END IF;
  END IF;

  -- and the rows are fresh: built at or after the newest registration of the runs they carry
  SELECT max(e.created_at) INTO newest
    FROM lab_data.estimation_run e WHERE e.run_id IN (SELECT DISTINCT run_id FROM canonical.station_features);
  SELECT min(computed_at) INTO built FROM canonical.station_features;
  IF newest IS NULL OR built IS NULL OR built < newest THEN
    RAISE EXCEPTION 'migrate_063: canonical.station_features is stale: built at %, a run it carries written at %', built, newest;
  END IF;

  IF NOT EXISTS (SELECT 1 FROM canonical.correction_log WHERE actor = 'migrate_063' AND target = 'canonical.station_features') THEN
    RAISE EXCEPTION 'migrate_063: canonical.correction_log has no line for migrate_063';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM metadata.table_catalog WHERE schema_name = 'canonical' AND table_name = 'station_features' AND source = 'migrate_063') THEN
    RAISE EXCEPTION 'migrate_063: the catalogue row of canonical.station_features does not name migrate_063';
  END IF;
END $$;
