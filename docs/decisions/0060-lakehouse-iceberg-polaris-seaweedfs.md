# 0060. Lakehouse: Apache Iceberg, Apache Polaris, SeaweedFS, PyIceberg writes, DuckDB reads

- Date: 2026-12-06
- Decided by: the project lead (issue #459); drafted by the platform agent for the Lead to confirm
- Status: accepted when the smoke test `orchestration/lake/smoke.py` prints `failures: 0` on ESI development and the Lead records its output
- Amends: decision 0045 (it chose Iceberg; this record names the services that hold it)

## Context

Decision 0045 chose Apache Iceberg for versioned analytical data. It left open which catalog, which object store, and which engines write and read. The lake services need a record before their compose file joins the registry of canonical mechanisms (concern `stack_definitions`).

## Decision

1. The table format is Apache Iceberg, in the Iceberg REST catalog of Apache Polaris 1.9.x, whose metadata is in its own database `polaris` on the development Postgres.
2. The object store is SeaweedFS 4.x with its S3 API and STS, one volume, in the bucket `pgdt-lake` (versioned; noncurrent versions expire after 7 days).
3. Pipelines write with PyIceberg; DuckDB reads, through the catalog and by snapshot id.
4. The services run under the Compose project `pgdt-lake` (`conf/lake/compose.yaml`), rootless, on ESI development, with every port on 127.0.0.1 and images pinned by digest. Secrets live in an env file outside the repository.
5. The smoke test decides acceptance: table create, append and filtered overwrite; a tag read back; a branch fast-forwarded; DuckDB reading a snapshot id; a refused conditional PUT; the noncurrent-version rule; and temporary STS credentials.

## Mainstream equivalent

The open-source lakehouse stack: Iceberg tables over S3-compatible storage behind a REST catalog. Polaris is the Apache project for that catalog; SeaweedFS is a self-hosted S3-compatible store with STS.

## Consequences

- Nothing in the lake serves the API; PostgreSQL stays the serving store (0045 point 2).
- If the smoke test fails, this record is superseded rather than edited.

## Evidence

- Issue #459 and its pull request; the smoke test's output, recorded by the Lead after the merge.
