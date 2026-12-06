# 0061. Partitioning: PostgreSQL native declarative partitioning with pg_partman, no TimescaleDB

- Date: 2026-12-06
- Decided by: the project lead, in the Lead session (confirmed 2026-12-06, on the Lead's build-vs-adopt review of the same day); recorded by an agent job (issue #504)
- Status: accepted when this pull request merges
- Amends: 0007 §1 (TimescaleDB for the hourly series is dropped) and 0019 §1 (the same, in the serving store). Decision 0060 stands: long history goes to Iceberg.

## Context

Partition for lifecycle, index for lookup: retention by dropping a partition, swapping a batch in or out by attach and detach, pruning on time predicates, maintenance per partition. Small tables are not partitioned. Long append-only history goes to the lake; Postgres keeps the hot serving data.

The review of `main` (2c80f5a0 and later) found:

1. `public_data.flow_measured` and `lab_data.estimated_demand` are partitioned in two levels: LIST (utility), then RANGE (fiscal_year), with a DEFAULT partition. The design is sound and serves reload by utility and year. It stays.
2. Two homegrown mechanisms create the partitions for one concern: a `DO` loop in `db/migrate_008_year_agnostic_demand.sql` (fixed years 2023 to 2026) and `ensure_sql()` in `dt/ingest/flow_reload.py`, which issues partition DDL from the loader at run time. A new fiscal year needs a new migration for one table and a code change for the other.
3. `estimated_demand_fy2024` was kept as a view for an expand-contract change (migrate_008). The contract step never happened, and 31 files still read the old name.
4. Decisions 0007 and 0019 name TimescaleDB for the hourly series. It was never built; the lines in `db/init/01_extensions.sql` and `db/init/06_tables_lab_data.sql` were comments. The lakehouse (0060) puts long history and compression in Iceberg and Parquet, so those records conflict with the current direction.
5. The database has no time-based retention: no DELETE by age and no partition drop. Nothing homegrown is there to retire, and nothing is in place either.

## Decision

1. **No TimescaleDB** (ring `hold`). Its core features are under the Timescale License, and its value, compression of long history, overlaps with Iceberg.
2. **PostgreSQL native declarative partitioning stays** (ring `adopt`). Only a table above about 100 M rows or 50 GB that has a time-based lifecycle is partitioned.
3. **pg_partman is adopted** (ring `adopt`). It creates future partitions ahead of time and drops expired ones by a retention setting. Its maintenance, `partman.run_maintenance_proc()`, runs as an Airflow task, not as `pg_partman_bgw` and not as cron.
4. **Partition DDL is declared in migrations** (the migrations concern, Flyway as the target) **or by pg_partman's own configuration, never by a loader at run time.**
5. **History tables in the lake use Iceberg partition specs**, for example identity on utility and month of `ts` (decision 0060).

## Work that follows

Separate pull requests, in this order, each after the one before has merged:

1. This record, with the amendments to 0007 and 0019, the `partitioning` concern in `docs/architecture/model.yaml`, and the removal of the TimescaleDB lines from `docs/ROADMAP.md`, `db/init/01_extensions.sql` and `db/init/06_tables_lab_data.sql`.
2. The contract step of migrate_008: move the 31 readers of `estimated_demand_fy2024` to `lab_data.estimated_demand` with a `fiscal_year` filter, then drop the view.
3. Move the partition DDL out of `dt/ingest/flow_reload.py` into a migration. The loader then needs no CREATE privilege at all.

Adopting pg_partman for a table, and giving any table a retention, is a migration under decision 0008 §2 and its own record or ticket. This record does not apply one.

## Mainstream equivalent

Native declarative partitioning with pg_partman is the standard PostgreSQL answer for time-based partition lifecycle; Iceberg hidden partitioning is the standard for the lake. The two homegrown mechanisms of finding 2 are what this record retires.

## Consequences

- In `docs/architecture/model.yaml` the new concern `partitioning` has the target native partitioning with pg_partman, ring `adopt`. Its canonical files are the two homegrown mechanisms, until step 3 and a later pg_partman migration replace them.
- TimescaleDB leaves the roadmap and the init comments. A hypertable is not an option for the hourly series; a table that outgrows the threshold of point 2 is partitioned natively.
- No retention exists in the database today; none is introduced by this record.

## Evidence

- The project lead, Lead session, 2026-12-06: the decision above, confirmed.
- Issue #504 (the review's findings); decisions 0007, 0019, 0059 and 0060.
