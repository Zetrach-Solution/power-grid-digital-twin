# 0060. The lakehouse: Iceberg, Polaris and SeaweedFS; PyIceberg writes, DuckDB reads

- Date: 2026-12-06
- Decided by: the project lead, in the Lead session (target architecture agreed 2026-12-06, on the Lead's research of the same day); recorded by an agent job (issue #460)
- Status: Proposed. It becomes Accepted when the smoke test of issue #459 reports on ESI development, and the result is recorded here.
- Amends: 0045 §1 and §2, by extension: 0045's choice of Apache Iceberg stands; this record adds the catalog, the object store, the write path, the read path and the way dbt meets the lake. 0045 does not become superseded.

## Context

Several estimation engines will run on the same inputs, with challengers scored in shadow against the champion. That needs three things:

- inputs pinned as tagged snapshots;
- outputs isolated per challenger on a branch, promoted by fast-forward (write-audit-publish);
- time travel for scenarios and audits.

Plain Parquet plus a manifest does not give these cheaply, so the lake tier is Apache Iceberg from the start. The warehouse stays PostgreSQL with PostGIS, modelled by dbt. Decision 0045 chose Iceberg but left the catalog, the store and the tools open; this record fixes them.

## Decision

| concern | choice | reason |
|---|---|---|
| table format | Apache Iceberg, format version 2, copy-on-write | snapshots, tags, branches, time travel |
| catalog | Apache Polaris 1.9.x (graduated from the Apache Incubator on 2026-02-18), metadata in Postgres | DuckDB 2.0 writes and attaches only through a REST catalog; recognisable; interoperable if members query from their own engines |
| object storage | SeaweedFS 4.x (Apache 2.0), S3 API with STS, bucket versioning with expiry of noncurrent versions | MinIO's community edition was archived on 2026-04-25; Garage has no object versioning yet; Ceph needs root and about 10 GB RAM. Both catalogs vend credentials only through STS |
| write path | PyIceberg 0.12+ makes every Iceberg commit (append, overwrite with a filter, upsert, tags, branches, `fast_forward_branch`), as Airflow tasks | DuckDB 2.0.1 cannot create, read or fast-forward named branches (duckdb-iceberg #1749 and #1789 are open), and it has no partition overwrite |
| read path | DuckDB reads Iceberg through the REST catalog, by snapshot id or timestamp | in process, no cluster |
| dbt | dbt stays on Postgres; a PyIceberg step exports the engine inputs it builds | dbt-duckdb cannot write Iceberg; dbt's own catalog support is in preview and writes only main |

PostgreSQL with PostGIS stays the warehouse and the serving store (0045 §2).

## Alternatives considered and rejected

- **Lakekeeper**: single vendor; free authorisation needs OpenFGA as a second service; its Terraform provider is labelled not production-ready.
- **PyIceberg's SQL catalog**: DuckDB cannot write through it, and other engines cannot attach.
- **DuckLake 1.1**: no branches until 2.0.
- **MinIO, Garage and Ceph RGW**: for the reasons in the table.

## Mainstream equivalent

An Iceberg lakehouse with a REST catalog and S3-compatible storage is the standard open design. Every tool here is the maintained, widely used choice for its role; none is homegrown.

## Consequences

- PyIceberg is pre-1.0 and works in memory, which bounds the size of one upsert or overwrite.
- A fast-forward fails if main has moved since the branch was made; promotion rebases or reruns.
- Polaris principals must also exist in Polaris unless OPA is added. Keycloak authenticates and Polaris authorises.
- The Polaris Terraform provider is the community `baptistegh/polaris`.
- Table maintenance runs as Airflow tasks: expire snapshots, compact files, remove orphan files.
- The two services, Polaris and SeaweedFS, are new on ESI and get backups and monitoring like the rest.
- In `docs/architecture/model.yaml` the targets of `lake_table_format` (Iceberg + Polaris), `object_storage` (SeaweedFS, ring trial) and `lake_compute` (PyIceberg writes, DuckDB reads) follow this record. No lake exists yet, so no canonical entry changes.

## Unconfirmed until the smoke test

Issue #459 runs these on ESI development; this record stays Proposed until it reports:

- Polaris on PostgreSQL 16;
- Polaris with SeaweedFS's STS;
- tag and branch operations in Polaris through PyIceberg.

## Evidence

- The project lead, Lead session, 2026-12-06: the target architecture of the lakehouse, and the Lead's research of the same day on the tools above.
- Issue #460; the smoke test is issue #459.
- Decision 0045 (Iceberg) and decision 0059 (the technology selection and E33).
