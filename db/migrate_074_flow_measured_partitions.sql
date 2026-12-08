-- migrate_074: the partitions of public_data.flow_measured, declared in a migration and not by the flow loader (decision 0061, point 4; step 3 of issue #504)
--
-- Why. dt/ingest/flow_reload.py used to create, at the start of every reload, the utility partition public_data.flow_measured_<utility>, its fiscal-year leaves FY2018 to FY2025
-- and the DEFAULT leaf flow_measured_<utility>_rest (ensure_sql). Partition DDL is declared in migrations, never by a loader at run time (decision 0061), so this migration makes
-- them, once, and the loader now only checks that they exist (require_sql) and needs no CREATE privilege.
--
-- What it does. For each of the ten utility codes of migrate_008's loop, and only where to_regclass finds nothing:
--   * the utility partition public_data.flow_measured_<utility>, FOR VALUES IN (<UTILITY>), PARTITION BY RANGE (fiscal_year);
--   * one leaf public_data.flow_measured_<utility>_fy<year> per year 2018 to 2025 (dt/ingest/flow_reload.py LEAF_YEARS), FROM (year) TO (year + 1);
--   * the DEFAULT leaf public_data.flow_measured_<utility>_rest.
-- Nothing that exists is changed, dropped or detached. Before a year leaf is created under an existing _rest, the migration raises if _rest holds rows of that year (the rows
-- would block the CREATE, and moving them is a decision for a person), with the count.
--
-- Lock. Creating a partition takes a lock on its parent; lock_timeout makes the migration fail, not queue, if a loader holds one. Apply it when no flow load is in progress.
--
-- Needs migrate_002 (public_data.flow_measured, PARTITION BY LIST (utility)). It refuses to run on any server but the warehouse of record, pgdt-db on ESI (system_identifier
-- 7715257019992313899). Applied by the operator on pgdt-db after merge, before the next flow load. Ends with assertions: each expected relation exists, under the right parent,
-- with the right bound.
--
-- No transaction control in this file, so governance/migration_engine_reads.py can rehearse it inside a rolled-back transaction, and db/apply_migrations.py runs it in one
-- transaction with its ledger row (db/migration_txn.py).
-- Reversal: for a relation this migration created and that holds no row, DROP TABLE public_data.flow_measured_<utility>_fy<year> (and _rest, then the utility partition);
--           DELETE FROM metadata.schema_migrations WHERE version = '074';
--           The loader refuses to load while a partition it needs is missing.

-- 0. the refusal: only the warehouse of record
DO $$
DECLARE
  got text;
BEGIN
  SELECT system_identifier::text INTO got FROM pg_control_system();
  IF got IS DISTINCT FROM '7715257019992313899' THEN
    RAISE EXCEPTION 'migrate_074 refuses to run: this server''s system_identifier is % and pgdt-db''s is 7715257019992313899.', got;
  END IF;
END $$;

SET LOCAL lock_timeout = '10s';

-- 1. the precondition: the parent exists and is partitioned by LIST (utility)
DO $$
BEGIN
  IF to_regclass('public_data.flow_measured') IS NULL THEN
    RAISE EXCEPTION 'migrate_074: public_data.flow_measured does not exist (migrate_002 has not been applied)';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_partitioned_table p
                  WHERE p.partrelid = 'public_data.flow_measured'::regclass AND p.partstrat = 'l') THEN
    RAISE EXCEPTION 'migrate_074: public_data.flow_measured is not partitioned by LIST (utility)';
  END IF;
END $$;

-- 2. the partitions, each only where it does not exist
DO $$
DECLARE
  u text;
  y int;
  ul text;
  n bigint;
BEGIN
  FOREACH u IN ARRAY ARRAY['TEPCO','KANSAI','CHUBU','TOHOKU','KYUSHU','CHUGOKU','HOKKAIDO','HOKURIKU','SHIKOKU','OKINAWA']
  LOOP
    ul := lower(u);
    IF to_regclass('public_data.flow_measured_' || ul) IS NULL THEN
      EXECUTE format('CREATE TABLE public_data.flow_measured_%s PARTITION OF public_data.flow_measured FOR VALUES IN (%L) PARTITION BY RANGE (fiscal_year)', ul, u);
    END IF;
    FOR y IN 2018..2025 LOOP
      IF to_regclass(format('public_data.flow_measured_%s_fy%s', ul, y)) IS NULL THEN
        IF to_regclass('public_data.flow_measured_' || ul || '_rest') IS NOT NULL THEN
          EXECUTE format('SELECT count(*) FROM public_data.flow_measured_%s_rest WHERE fiscal_year = %s', ul, y) INTO n;
          IF n > 0 THEN
            RAISE EXCEPTION 'migrate_074: public_data.flow_measured_%_rest holds % rows of fiscal year %, so its leaf cannot be created; move them first', ul, n, y;
          END IF;
        END IF;
        EXECUTE format('CREATE TABLE public_data.flow_measured_%s_fy%s PARTITION OF public_data.flow_measured_%s FOR VALUES FROM (%s) TO (%s)', ul, y, ul, y, y + 1);
      END IF;
    END LOOP;
    IF to_regclass('public_data.flow_measured_' || ul || '_rest') IS NULL THEN
      EXECUTE format('CREATE TABLE public_data.flow_measured_%s_rest PARTITION OF public_data.flow_measured_%s DEFAULT', ul, ul);
    END IF;
  END LOOP;
END $$;

-- 3. the assertions: each expected relation exists, under the right parent, with the right bound
DO $$
DECLARE
  u text;
  y int;
  ul text;
  got text;
BEGIN
  FOREACH u IN ARRAY ARRAY['TEPCO','KANSAI','CHUBU','TOHOKU','KYUSHU','CHUGOKU','HOKKAIDO','HOKURIKU','SHIKOKU','OKINAWA']
  LOOP
    ul := lower(u);
    SELECT pg_get_expr(c.relpartbound, c.oid) INTO got FROM pg_class c
     WHERE c.oid = to_regclass('public_data.flow_measured_' || ul) AND c.relispartition AND c.relkind = 'p'
       AND pg_get_partkeydef(c.oid) = 'RANGE (fiscal_year)'
       AND EXISTS (SELECT 1 FROM pg_inherits i WHERE i.inhrelid = c.oid AND i.inhparent = 'public_data.flow_measured'::regclass);
    IF got IS DISTINCT FROM format('FOR VALUES IN (%L)', u) THEN
      RAISE EXCEPTION 'migrate_074: public_data.flow_measured_% is missing, not under flow_measured, not range-partitioned by fiscal_year, or has the bound % (expected IN (%))', ul, got, u;
    END IF;
    FOR y IN 2018..2025 LOOP
      SELECT pg_get_expr(c.relpartbound, c.oid) INTO got FROM pg_class c
       WHERE c.oid = to_regclass(format('public_data.flow_measured_%s_fy%s', ul, y)) AND c.relispartition
         AND EXISTS (SELECT 1 FROM pg_inherits i WHERE i.inhrelid = c.oid AND i.inhparent = to_regclass('public_data.flow_measured_' || ul));
      IF got IS DISTINCT FROM format('FOR VALUES FROM (%s) TO (%s)', y, y + 1) THEN
        RAISE EXCEPTION 'migrate_074: public_data.flow_measured_%_fy% is missing, not under flow_measured_%, or has the bound % (expected FROM (%) TO (%))', ul, y, ul, got, y, y + 1;
      END IF;
    END LOOP;
    SELECT pg_get_expr(c.relpartbound, c.oid) INTO got FROM pg_class c
     WHERE c.oid = to_regclass('public_data.flow_measured_' || ul || '_rest') AND c.relispartition
       AND EXISTS (SELECT 1 FROM pg_inherits i WHERE i.inhrelid = c.oid AND i.inhparent = to_regclass('public_data.flow_measured_' || ul));
    IF got IS DISTINCT FROM 'DEFAULT' THEN
      RAISE EXCEPTION 'migrate_074: public_data.flow_measured_%_rest is missing, not under flow_measured_%, or is not the DEFAULT partition (bound %)', ul, ul, got;
    END IF;
  END LOOP;
END $$;
