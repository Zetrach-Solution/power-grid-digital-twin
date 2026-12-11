# The database write window: the standing rules

A write window is one planned session that changes the warehouse of record, `pgdt-db` of `pgdt-svc` on ESI (RUNBOOK, "The data platform on ESI"). These are the rules that hold for every window. The two completed windows of 2026-10 (Window 1: the h3 image, migrations 025 to 029 and the reloads; Window 2: migrations 030 to 033, the 500 m grid loader and the land-use rebuild) and the 10-19 sheet are kept as records in `docs/runbook/archive/`; they were run on the Windows warehouse and their commands are not to be followed.

Everything below is bash, run as `pgdt-svc` (`sudo -iu pgdt-svc`, then `export XDG_RUNTIME_DIR=/run/user/$(id -u)` and `export DOCKER_HOST=unix://$XDG_RUNTIME_DIR/docker.sock`), from the repository root `~/pgdt/repo`, with `DT_DB_CONTAINER=pgdt-db` set and `DT_DSN` not. `psql` below means `docker exec -i pgdt-db psql -U postgres -d <the warehouse database, as dt/db names it> -v ON_ERROR_STOP=1`.

## Rules that hold for every window

- **One session at a time on the database.** Nobody routes a merge gate, a CI job or a test run to the database from before the first step to the end of the last. Each writer takes the database lock itself (`python -m dt.db.lock --status` says who holds it; exit 0 means nobody). A lock left by a killed process reads as `STALE`, is never taken over silently, and is cleared on purpose with `python -m dt.db.lock --break-stale <pid>`.
- **Every step that writes sets `DT_DB_SUPERUSER=1` next to `ALLOW_DB_WRITE=1`** (decision 0023, the least-privilege default of `dt/db`):

  ```bash
  ALLOW_DB_WRITE=1 DT_DB_SUPERUSER=1 DT_DB_CONTAINER=pgdt-db python <the step's script> <its arguments>
  ```

  A migration is not such a step: Flyway applies it as `pgdt_migrator` in the release step (RUNBOOK, "Migrations through Flyway").

  Without the opt-in a session that reaches the database by `docker exec` is `pgdt_platform`, which cannot run a migration, create a table or touch the reload tables beyond its pinned grants, and the first write step fails with a permission error that names this variable. The opt-in is **logged**: one line per process in `$PGDT_STATE_DIR/logs/db_superuser.jsonl`, written before the first statement; if the line cannot be written the process stops instead of running unlogged. Reads need no opt-in. Check before the window that the opt-in can be logged: `DT_DB_SUPERUSER=1 python -c "from dt import db; print(db.text('SELECT current_user'))"` prints `postgres` and the log has a new line; stop if it exits non-zero or prints another role (`PGDT_STATE_DIR` unset or not writable).
- **Stopping the record.** `CHECKPOINT;` through `psql`, then `systemctl --user stop pgdt-db.service` (it allows 900 s; never shorten it), and the container's log (`docker logs pgdt-db --tail 20`) must say "database system is shut down" before anything else touches the volume. If the line does not appear within the 900 s, do not remove the container and do not kill it: read the log and ask. **Never `docker compose down -v`**: the data volume holds 73 GB and is slow to restore.
- **A reload or a loader runs from a clean checkout of `main`** at the commit to be recorded (the loaders refuse a dirty tree). Untracked data that `data/MANIFEST.yaml` pins changes only together with the merge of the pull request that re-pins it, never before.
- **Never write to the frozen Windows warehouse.**

## Go / no-go, before the first step

All must hold; any "no" stops the window.

| # | check | how |
|---|---|---|
| 1 | `main` is clean and at the commit to be recorded. | `git status --short` empty; `git rev-parse --short HEAD` |
| 2 | The checkout agrees with the manifest. | `python governance/data_manifest.py --check` prints `PASS` |
| 3 | Contracts and verify are green on the record now. | `DT_DB_CONTAINER=pgdt-db python governance/verify.py` |
| 4 | Nobody holds the lock and no gate, CI job or test run is going. | `python -m dt.db.lock --status` exits 0; `ps -eo pid,user,args \| grep -E 'Runner.Worker\|merge_gate\|check_contracts\|pytest' \| grep -v grep` lists no job |
| 5 | **Disk:** at least 40 GB free where Docker keeps its data. | `df -h "$(docker info --format '{{.DockerRootDir}}')"` (the same root `pgdt-disk-budget` counts) |
| 6 | **The newest warehouse archive in `DT_BACKUP_DIR` is under 26 hours old** and whole. | `ls -lt --time-style=long-iso "$DT_BACKUP_DIR"/*.7z \| head -n 5`: the newest `<database>_<stamp>.7z` of the warehouse (not Airflow's) is inside the last 26 hours; `tail -n 3 ~/pgdt/logs/archive_warehouse.log` ends in an `ok:` line. If it is older, run `systemctl --user start pgdt-warehouse-backup.service` and wait for it to end |
| 7 | The opt-in can be logged (rule above). | the check in the rule |
| 8 | Baseline captured: row counts and checksums of every table the window may touch, saved with the run record. | the SQL the window's own sheet names |

The archive is the undo for every later step: a restore into a fresh container (`archive_warehouse.py record restore`, RUNBOOK, "The data platform on ESI") and a swap onto it, never an in-place `pg_restore --clean`, which leaves the objects of later migrations in place while it rolls the ledger back.

## After the window

- Run `DT_DB_CONTAINER=pgdt-db python governance/verify.py` again and let the gate route work to the database.
- A migration is undone only by its rollback in `db/rollback/`, which refuses every server but the record, under the Lead's own GO.

## Appendix: releasing a hold (`public_data.flow_input_hold`)

A hold is a decision not yet made, not a verdict. It ends by a project-lead ruling, in a migration that does both halves together:

1. **Decide the class** of each released device from the evidence (the substation master's node type and capacity, its flows, the truth side). Record the evidence in the pull request.
2. **In the same migration, move the device into its decided class and delete its hold row**: a device decided *not distribution* is not an answer key and stays out of the estimation input by a rule, not by a hold (a documented `kikan` backbone exclusion); a device decided *distribution with an answer key* becomes a member of `validation.flow_truth_membership` (a content change to the answer key, which needs the project lead's explicit approval and a new rule version); a device decided *distribution without an answer key* simply leaves the hold and enters the input. Deleting the hold alone puts the device in the input, so it is never done on its own.
3. C34 must pass afterwards (no hold matches nothing; none is a member; none reaches the input), and C33 must pass if membership changed. The input view's row count moves by exactly the released devices' rows; say the number in the pull request.
