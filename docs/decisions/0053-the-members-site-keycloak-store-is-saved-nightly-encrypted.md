# 0053. The members' site Keycloak backup is nightly and encrypted

- Date: 2026-11-27
- Decided by: the Lead, on the review of [Zetrach-Solution/power-grid-dt-history#1933](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/1933) (a reversible internal choice, decision 0027)
- Status: accepted when this pull request merges
- Amends: 0052 §6, which kept the Keycloak backup a hand step, owner-only and not encrypted, and left a scheduled, encrypted
  backup undecided

## Context

The gateway Keycloak of the members' site holds the members' accounts, their password hashes and the realm keys, and it had no
scheduled backup: `db/archive_keycloak.py` (decision 0052) ran only by hand before a gateway change, and wrote a plain folder whose
only protection was its permissions. The other backups of the backups concern, the warehouse's and `pgdt_pub`'s, are nightly,
encrypted with one key, verified, kept by a rule, watched by a Healthchecks check and judged by `governance/check_backup_fresh.py`.

## Decision

1. The members' site Keycloak (the committed identity `lan`) is backed up every night at 01:30 by the task `PGDT_KeycloakBackup`
   of `conf/deploy/host_tasks.yaml`, which runs `db/archive_keycloak.py lan` and pings the check `pgdt-keycloak-backup` itself.
2. Every run of `db/archive_keycloak.py`, nightly or by hand, writes one encrypted archive, `<stack>-<UTC stamp>.7z`, through the
   warehouse backup's encrypt step (`archive_warehouse.encrypt`: 7-Zip AES with encrypted file names), with the backups' key,
   `BACKUP_ENCRYPT_PASSWORD` from the `.env` that `PGDT_BACKUP_ENV_FILE` names. The archive is opened with the key before it is
   renamed into place, and the plain working copy is removed after that. There is no unencrypted fallback.
3. The retention is the warehouse backup's rule (`archive_warehouse.to_drop`) over a stack's archives: the newest 7, and the newest
   of each of the last 12 months. Backups taken by hand count in that retention; a pre-change copy that must outlive the week is
   copied elsewhere.
4. `governance/check_backup_fresh.py` judges the members' site archive by the rules of the `pgdt_pub` archive: only encrypted
   archives count, under 26 hours old, not under 80% of the one before, and a task that last succeeded.

## Mainstream equivalent

A nightly, encrypted, verified dump with a grandfather-father-son retention and a dead-man alert is the ordinary practice for a
small identity store (Keycloak's documentation backs up the store underneath it). Tools such as restic or Borg do the same with a
repository of their own; they are not used, because the project already has one encrypt step, one key and one retention rule for
its backups, and this backup joins them.

## Consequences

- One key and one encrypt step for every scheduled backup; the Keycloak archive opens with the same key as the others.
- A hand backup before a gateway change can roll off within a week; keeping it longer is a copy made on purpose.
- The plain folders that hand backups left before this decision are not counted or removed by the script.
- Staging and the release stacks are not scheduled; they are backed up by hand before a change, encrypted the same way.

## Evidence

- [Zetrach-Solution/power-grid-dt-history#1933](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/1933) and its review.
- `tests/unit/test_archive_keycloak.py`, `tests/unit/test_check_backup_fresh.py`, `tests/unit/test_host_tasks.py`.
