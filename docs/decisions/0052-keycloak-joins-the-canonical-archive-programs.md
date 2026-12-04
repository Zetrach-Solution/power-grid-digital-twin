# 0052. Keycloak joins the canonical archive programs of the backups concern

- Date: 2026-11-26
- Decided by: the Lead (a reversible internal choice, decision 0027)
- Status: accepted, amended by 0053 (point 6: the members' site backup is nightly and encrypted, and hand backups count in its retention)

## Context

The gateway's Keycloak is a store of its own: the members' accounts, their password hashes and the realm keys. Its backup was a
script kept outside the repository, `PGDT_state/platform/keycloak_backup.py`, which the backups concern of
`docs/architecture/model.yaml` listed under `elsewhere` ("no Keycloak target in the repository"). On 2026-11-25 it failed with
"a docker command failed" when the dry-run stack was retired (issue 1855): it copied `/opt/keycloak/data` out of the Keycloak
container with `docker cp`, which walks into the container's bind mount of the realm file, and that bind's source was gone from
the host. The volume itself was whole.

The concern's canonical programs are the warehouse's and the publication database's backups and their drill. Contract C44
(`governance/concern_registry.py`) admits a new canonical program only with a decision record.

## Decision

1. `db/archive_keycloak.py` is a canonical program of the backups concern, for the gateway Keycloak's store. It replaces the
   state folder's `keycloak_backup.py`, which moves to that folder's `archive/` once this merges.
2. It is built on `db/archive_warehouse.py`: that file's `run()`, `Failure` and `stop()`, a host setting for its folder
   (`DT_KEYCLOAK_BACKUP_DIR`, `dt/paths.py`), and the refusal of a frozen container. `run()` gains binary `stdin` and `stdout`
   for a stream written to a file; nothing else of that file changes.
3. It reads a stack from its committed identity (`conf/gateway/env/<stack>.env`) and the compose file that identity names, and
   finds the containers by their compose labels. It keeps no list of stacks or container names of its own.
4. It never copies from a container that has a bind mount. The file store is read through a read-only mount of the volume in a
   helper container that has no other mount and is never started. The export goes through the admin API by `docker exec`; a
   Postgres store is dumped by `docker exec`.
5. A failure is one line that names the step and carries Docker's own message; a bind source missing on the host is named in a
   warning, in the manifest, and in the failure line of any later failure.
6. It stays a backup taken by hand before a gateway change, owner-only and not encrypted, as before. A scheduled, encrypted
   Keycloak backup is not decided here.

## Mainstream equivalent

Keycloak's documentation backs up the database underneath it (a dump of the Postgres store) and exports realms through the
admin interface; the Docker documentation backs up a named volume by mounting it read-only into a throwaway container. Both are
what this program does. A backup operator such as Velero is for Kubernetes and does not apply to these Compose stacks.

## Consequences

- The `elsewhere` entry of the backups concern shrinks to `keycloak_backup_sa.py`, the service-account version, which waits
  for the gateway administration steps (G2) that the project lead has put on hold.
- The drive rule of the old script (the destination had to be on drive D) gives way to the host setting: the Operator names the
  folder per host, and it must still be absolute and outside every git repository.
- The stacks it knows are the committed identities. The retired dry-run and tailnet stacks are no longer targets, and a new
  identity is a target without a change here.

## Evidence

- Issue 1855, and the Operator's backup of the dry-run stack on 2026-11-25 (decision 0051, slice 3; [Zetrach-Solution/power-grid-dt-history#1854](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/1854)).
- `tests/unit/test_archive_keycloak.py`: the missing-bind-source case, with the subprocess faked.
