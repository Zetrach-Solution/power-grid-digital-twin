# 0054. Encrypted backup archives go off-site to the project lead's OneDrive

- Date: 2026-12-01
- Decided by: the project lead, in the Lead session (gap S4 of the Linux migration); recorded by the Lead
- Status: accepted; its target changed the same day, from the project lead's Google Drive to their OneDrive (below), amended in place
- Amends: the rule in `CLAUDE.md` that the `proprietary` schema goes to no third party but the AI provider, for encrypted backup
  archives only

## Context

Every backup sat on the host's second disk and nothing left the host: an accepted risk of 2026-11-22. One fire, theft or disk
controller failure would take the database and all its backups together. The warehouse archive holds the whole warehouse database,
the `proprietary` schema (paid smart-meter data under an NDA) included, so an off-site copy of it is a copy of that schema to a third
party, which `CLAUDE.md` forbids.

The project lead's words in the Lead session on 2026-12-01, paraphrased in English:

- "Put the off-site backup on my Google Drive."
- Asked whether the warehouse archive, which holds the `proprietary` schema, may go there, the project lead picked the option
  "Full archive, encrypted" over "everything except the NDA schema" (the Lead's recommendation) and "hold". The question stated
  the condition that the NDA contract must allow encrypted cloud storage.
- Later the same day: "The NDA contract is fine with it."
- Later still, after the copy for Google Drive had merged ([Zetrach-Solution/power-grid-dt-history#2040](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/2040)): "Use my Hotmail OneDrive instead; it has almost 1 TB for keeping
  backups." The Google Drive's 15 GB, shared with mail, held less than the copies kept and the one being uploaded (about 15 GB at
  the peak with three of each kind).

The rulings are kept in the Lead's state.

## Decision

1. The newest archive of each nightly backup (the warehouse, `pgdt_pub`, the Airflow database, the members' site Keycloak) is copied
   once a night to the project lead's OneDrive (personal) by `db/archive_warehouse.py offsite` (`db/archive_offsite.py`, [Zetrach-Solution/power-grid-dt-history#2040](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/2040)).
   The Google Drive receives nothing.
2. Only archives already encrypted with the backups' key go: the copy proves from each 7z header, without the key, that the archive
   is AES-encrypted with its file names, and refuses any other file. No plain file, extract or dump leaves the host, and no other
   service receives anything under this decision.
3. The backups' key, `BACKUP_ENCRYPT_PASSWORD`, never goes to the OneDrive. A copy of it is kept off the host by the project lead, so
   the off-site archives can be opened after the host is lost.
4. The Microsoft sign-in is the project lead's, with the scopes `Files.Read Files.ReadWrite offline_access`: their own files, none
   shared with them, no SharePoint site. OneDrive has no scope that rclone can use to limit the copy to the files it wrote, as
   Google's `drive.file` did, so the token reaches the whole of the project lead's own OneDrive. The token file is the service
   account's alone and is never printed.
5. Each copy is verified by its size and by the hash the remote offers (QuickXorHash on OneDrive, which offers no MD5); a remote that
   offers no hash is refused, never verified by size alone. Older copies are deleted only after the newest verifies, permanently,
   past the recycle bin, which counts against the quota.
6. Nothing is copied until the project lead has done the one-time setup in the RUNBOOK ("Off-site copy (OneDrive)"): the rclone
   sign-in, the host settings, and a copy of the key kept off the host. That key copy is the one way to open every off-site
   archive, so it is kept where losing the host does not lose it.

## Mainstream equivalent

An encrypted off-site copy of nightly backups (the 3-2-1 rule: three copies, two media, one off-site) is the ordinary practice; rclone
is the standard tool for copying to cloud storage. Client-side encryption before upload, with the key held apart from the copy, is
what makes a consumer cloud store acceptable for confidential data.

## Consequences

- The accepted risk of 2026-11-22 (no copy off the host) ends once the setup is done.
- `CLAUDE.md` states the exception next to the rule it amends.
- rclone comes from its own release, pinned by version and checksum (1.67 or later: Ubuntu 24.04's 1.60.1 has no permanent delete
  on OneDrive).
- The number of copies kept follows the OneDrive's free space (`PGDT_OFFSITE_KEEP`, 3 by default: about 12.3 GB of about 1 TB); a
  night without room is refused and pages, and never fills the OneDrive.
