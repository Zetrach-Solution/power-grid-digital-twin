# 0055. Deletion under a committed retention rule is the agents' work

- Date: 2026-12-01
- Decided by: the project lead, in the Lead session (gap R1 of the Linux migration); recorded by the Lead
- Status: accepted when this pull request merges
- Amends: hard stop 2 of the charter (§8, "delete data"), for copies deleted under a retention rule in this repository

## Context

Every backup folder on this host had a retention rule except the sealed copy (`D:\pgdt_sealed\lab_database`): 127 GB in 62 archives
on 2026-12-01, growing by about 2.4 GB a night with nothing ever removed. Asked how often the backups are kept, the project lead said
that no store may only grow and fill a disk wherever it runs. Hard stop 2 made every deletion an escalation, so each retention run
would have waited for a person.

The project lead's words in the Lead session on 2026-12-01, paraphrased in English:

- "I want deletion handed to the agents too; otherwise there is no real AI-run operations."
- No store of copies may grow without bound.

The ruling is kept in the Lead's state as `rulings/deletion_by_agents_2026-12-01.md`.

## Decision

1. A deletion that a retention rule in this repository selects is not the "delete data" of hard stop 2. It runs automatically, on
   its schedule, with no per-run approval. This covers every store of copies: the backup folders, the sealed copy, the off-site copy,
   retired folders and the quarantine.
2. The rule is code under review: it changes only through a merged pull request, and the executor deletes only what the rule selects.
3. The safety is in the mechanism: the newest copies of a kind are never deleted; a run's deletions are bounded by a breaker; a store
   that allows it deletes through a quarantine first; and the off-site copy is made by a job that cannot delete the local copies.
4. Every new store of copies ships with its retention rule in the same change.
5. The first run of a new rule may prune a backlog that the rule selects, without a separate approval. For the sealed copy this is
   about 55 of 64 archives: the dailies older than a week, while one archive of each of the last 12 months stays.
6. Unchanged: deleting data of record that has no other copy (a database table or schema), credentials, publishing and money stay
   one-way doors. For data of record, a copy is made first (for example Parquet); only then is the deletion an ordinary step.

## Mainstream equivalent

Retention policies executed by the backup tool itself (pgBackRest's `repo-retention-full`, restic's `forget --keep-daily
--keep-monthly`, object-store lifecycle rules) are the ordinary practice: the policy is reviewed once and the tool applies it every
night.

Why the sealed copy does not use one of them today:

- pgBackRest and restic apply retention to their own repositories. The sealed copy is a folder of plain encrypted 7z archives made by
  the existing backup job, not a pgBackRest or restic repository, so neither tool can prune it. Moving the backups to pgBackRest is
  the later step of gap S4 (WAL archiving); when it lands, its `repo-retention-*` settings replace this rule and the seal job retires.
- `retention.py` in `pgdt-ops` (CLAUDE.md, discipline 7) runs as the agents' account, and the sealed folder exists so that this account
  cannot change it. Giving `retention.py` that right would undo the seal. So the seal task, which already runs as SYSTEM and already
  writes the folder, applies the rule itself.
- The rule stays single: the seal task applies `db/archive_warehouse.py`'s `to_drop` (`KEEP_DAILY`, `KEEP_MONTHS`), the rule of its
  source folder, pinned by tests to those constants. There are two executors because there are two privilege levels, not two rules;
  `retention.py` remains the one executor for everything the agents' account may delete.
- The in-house part is the PowerShell that applies an existing rule in a folder only SYSTEM may write; it is approved with this record.

## Consequences

- The sealed copy keeps 7 daily and 12 monthly archives, the rule of its source folder (`db/archive_warehouse.py`, `to_drop`); after
  the first run it holds about 9 archives, and its size stays bounded.
- A change to a retention rule is reviewed like any other code; a deletion outside a rule still escalates under hard stop 2.
