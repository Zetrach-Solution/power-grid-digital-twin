Record of the 10-19 window (2026-10), run on the Windows warehouse; completed, kept as history. The standing rules are in `docs/runbook/db_write_window.md`; do not follow the commands below.

# The 10-19 window: run sheet (D4b): the grid grants, the input coverage view, the dbt run

Status: **draft for the Reviewer's verdict by Thu 10-15. Nothing in it has been run on the live database.** It is a sibling of
`docs/runbook/archive/db_write_window_2026_10.md` (the D4 sheet): that sheet's rules held here too, and its Window 2 section is the reference for
migrations 030 to 033. Every figure marked "rehearsed" was measured on the throwaway copy `pgdt_grid` (rolled-back transactions, one
whole statement list each); the live database was not touched.

## What this window does, and what it does not

It adds **two small migrations and one run**, all additive:

| What | PR | Effect |
|---|---|---|
| migrate_034: what `dbt_runner` may read of the grid | [Zetrach-Solution/power-grid-dt-history#239](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/239) | USAGE on `grid`, SELECT on exactly nine grid tables (`dbt/grants.yml`, key "034") |
| migrate_035: `public_data.input_coverage` | [Zetrach-Solution/power-grid-dt-history#237](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/237) | one aggregate view over `flow_estimation_input`; the freshness page's "loaded" side |
| the `dbt_runner` password (the project lead's step) | none | lets the role log in from the Linux side |
| the `pgdt_dbt` run and the docs re-run | [Zetrach-Solution/power-grid-dt-history#242](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/242) (the DAG) | builds `dbt_dev.substation_pv`, proves it identical, shows the grid sources with columns |

It changes **no estimate and no published figure**, writes no row of any existing table, and touches no `proprietary` object. The dbt
run writes only the schema `dbt_dev`. The frozen baseline is never involved.

## Which case you are in

- **Case A (expected): Window 2 has run.** Migrations 030 to 033 are applied and checked (`SELECT version FROM metadata.schema_migrations
  ORDER BY 1` shows 030, 031, 032, 033). Start at "Before this window".
- **Case B: Window 2 was held back.** Run Window 2 first, from the D4 sheet's "Window 2" section (W2-0 to W2-4), and go on only after its
  after-checks. [Zetrach-Solution/power-grid-dt-history#175](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/175), [Zetrach-Solution/power-grid-dt-history#189](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/189), [Zetrach-Solution/power-grid-dt-history#193](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/193) and [Zetrach-Solution/power-grid-dt-history#198](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/198) must be merged (in that order, by hand) before W2-1, as that sheet says.
  `apply_migrations --apply` applies everything unapplied on `main` in version order, so **[Zetrach-Solution/power-grid-dt-history#239](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/239) and [Zetrach-Solution/power-grid-dt-history#237](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/237) must NOT be on `main` yet** when
  W2-1 runs (their steps below come after it). **If [Zetrach-Solution/power-grid-dt-history#239](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/239) or [Zetrach-Solution/power-grid-dt-history#237](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/237) is already on `main` when W2-1 would run, STOP and re-plan:**
  a single `--apply` would then apply 034 and 035 inside Window 2, without their own steps, hand merges or after-checks. Tell the Lead and
  the Operator; either revert the merge by a new PR, or write a combined plan that the Reviewer has read.

## Rules that hold for every step (the D4 sheet's, in short)

- Never `docker compose down -v`. One session at a time on the database; each writer takes the lock (`python -m dt.db.lock --status`).
- Every step that writes sets `ALLOW_DB_WRITE=1` and `DT_DB_SUPERUSER=1` (decision 0023); `DT_DB_CONTAINER=pgdt-db`; `PGDT_STATE_DIR`
  set; `PYTHONUTF8=1`. `psql` below means `docker exec -i "$PGDT_DB" psql -U postgres -d lab_database -v ON_ERROR_STOP=1`
  (`postgres` is the administrative role and `lab_database` the database: `dt/db/client.py`).
- The Operator pauses the merge gate for the whole window and says "go" for each step that writes. Nothing else runs on the host.
- Hand merges are the project lead's, with **Create a merge commit** (never squash). **[Zetrach-Solution/power-grid-dt-history#239](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/239) and [Zetrach-Solution/power-grid-dt-history#237](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/237) are marked ready and merged only at
  their own step**, not before.

## Before this window (go / no-go)

| # | check | how |
|---|---|---|
| 1 | Migrations 030 to 033 are applied and `--verify` says no tampering. | `python db/apply_migrations.py --verify`; the four versions are in `metadata.schema_migrations` |
| 2 | The Reviewer's verdicts are in on the final heads of [Zetrach-Solution/power-grid-dt-history#239](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/239) (034) and [Zetrach-Solution/power-grid-dt-history#237](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/237) (035); the heads below are still the ones reviewed. | `gh pr view 239 --json headRefOid`, same for 237; compare with the verdict's head |
| 3 | [Zetrach-Solution/power-grid-dt-history#239](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/239) and [Zetrach-Solution/power-grid-dt-history#237](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/237) have been retargeted to `main` (their bases were [Zetrach-Solution/power-grid-dt-history#198](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/198)'s branch). Their own diffs are then: [Zetrach-Solution/power-grid-dt-history#239](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/239) = `db/generate_migrate_034.py`, `db/migrate_034_dbt_grid_grants.sql`, `tests/unit/test_migrate_034.py` and `tests/unit/test_migrate_030.py` (the three Reviewer notes); [Zetrach-Solution/power-grid-dt-history#237](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/237) = `db/migrate_035_input_coverage.sql` and `tests/unit/test_migrate_035.py`. | `git diff --name-only origin/main...<head>` |
| 4 | [Zetrach-Solution/power-grid-dt-history#242](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/242) (the DAG reads the password from a file) is merged, and the Linux clone is synced to `main` (`sync_clone.sh`, refuses on a dirty clone). | Control Plane confirms; `status_airflow.sh` green |
| 5 | The newest backup is fresh and encrypted; disk at least 40 GB free; nobody holds the lock; no gate, CI job or test run is going. | `python governance/check_backup_fresh.py`; `python -m dt.db.lock --status` exits 0; `Get-PSDrive C,D` |
| 6 | The project lead has the password step (below) ready, or the dbt step moves to the next window. | the project lead says so |
| 7 | The baseline is captured: the three after-check queries of steps 2 and 3 are run once now, so "before" is on record (034: `usage_ok` is `f` and the readable count is 0; 035: the view does not exist). | psql, read only |

## The steps

"Stop if" means: do not go on to the next step; tell the Operator and the project lead; undo only as the last column says.

| # | step | command | measured | worked when | stop if | undo |
|---|---|---|---|---|---|---|
| 1 | **Merge [Zetrach-Solution/power-grid-dt-history#239](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/239)** (034). Platform marks it ready right now (not before); the project lead hand-merges after the Reviewer's verdict. Pull `main` in the base checkout. | `gh pr ready 239`; the project lead merges; `git -C <base> pull --ff-only` | 2 min | `main` holds `db/migrate_034_dbt_grid_grants.sql`; `python db/generate_migrate_034.py --check` prints "matches dbt/grants.yml" | the merge shows a conflict or red checks: stop, nothing has changed | revert the merge by a new PR; nothing is applied yet |
| 2 | **Apply 034** (the unmodified committed file) | `ALLOW_DB_WRITE=1 DT_DB_SUPERUSER=1 DT_DB_CONTAINER=pgdt-db python db/apply_migrations.py --apply` (it applies 034 only, as 035 is not on `main`), then `--verify` | **rehearsed: about 1 s** for the whole transaction with its assertions, on `pgdt_grid` with a one-literal copy (the identity pin: the committed file refuses on any server but `pgdt-db`, and refused there as expected); live not measured | prints 034 applied; `--verify` says no tampering; **after-check 034** (below) gives `t`, 9 and the eight | the file refuses ("system_identifier"): the server is not `pgdt-db`: stop; a precondition says a table or the role is missing: 030, 031 or 033 is not applied: stop and go to Case B | `REVOKE SELECT ON ALL TABLES IN SCHEMA grid FROM dbt_runner; REVOKE USAGE ON SCHEMA grid FROM dbt_runner; DELETE FROM metadata.schema_migrations WHERE version = '034';` (the file's header; revokes every grid table: fine today, as no other migration grants any) |
| 3 | **Merge [Zetrach-Solution/power-grid-dt-history#237](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/237)** (035), same pattern as step 1; then **apply 035** | `gh pr ready 237`; the project lead merges; pull; the same `apply_migrations --apply`, then `--verify` | **rehearsed: under 1 s** (create view, catalog row, assertions); the scan cost is **unmeasured**: the copy holds 0 flow rows | prints 035 applied; **after-check 035** (below) gives the seven columns and no writer; the first read of the view is timed | the closing assertion stops it (wrong columns): nothing is left; the first read runs longer than 10 minutes: cancel it (read only), tell the Control Plane: the freshness page says "not measured yet" until it is fixed | `DROP VIEW public_data.input_coverage; DELETE FROM metadata.table_catalog WHERE source = 'migrate_035'; DELETE FROM metadata.schema_migrations WHERE version = '035';` |
| 4 | **The `dbt_runner` password** (the project lead only; no agent sees the value) | `PGDT_state/control_plane/pgdt_dbt_1019_lead_step.md`: four PowerShell lines (generate; write the Secrets file; `SET log_statement = 'none'; ALTER ROLE dbt_runner PASSWORD` through psql standard input; forget it). **The version followed is the one at the top of that file, "2026-10-12, revision 2" or later: write it into the run record.** | about 2 min | psql prints `SET` then `ALTER ROLE`; the check prints `t` (`rolpassword like 'SCRAM-SHA-256$%'`) and the file exists | the ALTER errors: **treat the password as exposed** (the failed statement may still be logged through `log_min_error_statement`) and run all four lines again with a new one; stop if it fails twice; nothing else depends on it but step 5 | run the same four lines again (rotation); the role stays without a password until then |
| 5 | **The `pgdt_dbt` run** (the Control Plane, in its slot; writes `dbt_dev` only) | `PGDT_state/control_plane/pgdt_dbt_monday_steps.md`, steps 1 to 4, **after its three diff checks (below)** | the Control Plane's estimate: 10 to 15 min | all three tasks green (`firewall_check`, `dbt_build`, `strangler_proof`), read from the Airflow run; `dbt_dev.substation_pv` present | any task red: no retry; the Control Plane reports the task log to the Lead and the Operator | Platform drops `dbt_dev` (the Control Plane never does): `DROP SCHEMA dbt_dev CASCADE;` |
| 6 | **The docs re-run**, so the grid sources show columns | `dbt docs generate` from `dbt/` with the same environment; copy `index.html`, `manifest.json`, `catalog.json` to the gateway's demo folder (`pgdt_dbt_monday_steps.md`, step 5); then read `/dbt/` in the browser | about 2 min | `catalog.json` is no longer the 326-byte stub; the nine `grid` sources and `public_data.input_coverage`'s columns appear; no `validation`, `proprietary`, `raw_data` or `lab_data` name on the page | the gateway's own scan refuses the file: do not weaken the scan | delete the three files; the gateway serves the old page |
| 7 | **After-checks of the window** | `python governance/check_contracts.py`; `python governance/golden.py --check`; `python dt/publish/gen_key_numbers.py --check`; `python governance/verify.py`; the role probes of the D4 sheet's step 9 (the two agent roles still cannot read `proprietary`; `dbt_runner` reads the nine grid tables and the four declared canonical and public_data sources and nothing of `validation`, `proprietary`, `raw_data`, `lab_data`) | contracts about 4 min, verify about 1 min, golden about 1.5 min, key numbers under 1 min (D4 sheet, rehearsed) | all green; the figures in `docs/key_numbers.json` unchanged | any red: stop; undo only the step that caused it | the per-step undos above |

### The three diff checks before step 5 (the Control Plane's, `pgdt_dbt_monday_steps.md`, A.1)

Run on the Windows repository, `M` being [Zetrach-Solution/power-grid-dt-history#242](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/242)'s merge commit:
1. `git fetch origin && git diff --stat 0e1f004 origin/main -- dbt db/migrate_030_dbt_dev_schema_and_role.sql` lists exactly [Zetrach-Solution/power-grid-dt-history#242](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/242)'s three files
   under `dbt/` (`dbt/README.md`, `dbt/grants.yml`, `dbt/profiles.yml`) and **no line for the migration file**.
2. `git diff --stat M origin/main -- dbt db/migrate_030_dbt_dev_schema_and_role.sql` prints nothing.
3. `git diff --stat M^ M -- dbt` lists exactly those three files.
Any other file, or the migration in any output: stop and tell the Lead.

## After-check queries (read only; `psql` as above)

**034 (step 2).** Expected: `t`; `9`; and the eight names.

```sql
SELECT has_schema_privilege('dbt_runner', 'grid', 'USAGE') AS usage_ok;
SELECT count(*) AS readable_grid_relations
  FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
 WHERE n.nspname = 'grid' AND c.relkind IN ('r', 'p', 'v', 'm', 'f') AND has_table_privilege('dbt_runner', c.oid, 'SELECT');
SELECT c.relname AS not_readable
  FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
 WHERE n.nspname = 'grid' AND c.relkind IN ('r', 'p', 'v', 'm', 'f') AND NOT has_table_privilege('dbt_runner', c.oid, 'SELECT')
 ORDER BY 1;     -- feature_census_500m, feature_climate_500m, feature_dwelling_500m, feature_landuse_500m, feature_report,
                 -- pv_station_weight, pv_weight_report, v_pv_generation_station
```

**035 (step 3).** Expected: the seven columns in this order; no row from the writer query; then the timed read.

```sql
SELECT string_agg(attname, ',' ORDER BY attnum) AS columns
  FROM pg_attribute WHERE attrelid = 'public_data.input_coverage'::regclass AND attnum > 0 AND NOT attisdropped;
     -- utility,fiscal_year,n_rows,n_devices,min_ts,max_ts,loaded_at
SELECT a.grantee::regrole::text AS writer, a.privilege_type
  FROM pg_class c, aclexplode(c.relacl) a
 WHERE c.oid = 'public_data.input_coverage'::regclass AND a.grantee <> c.relowner
   AND a.privilege_type IN ('INSERT', 'UPDATE', 'DELETE', 'TRUNCATE');          -- no rows
\timing on
SELECT utility, fiscal_year, n_rows, n_devices, min_ts, max_ts, loaded_at
  FROM public_data.input_coverage ORDER BY 1, 2;
     -- the time of this first read is the missing measurement: write it into the run record and tell the Control Plane
```

The password check (step 4): `docker exec "$PGDT_DB" psql -U postgres -d lab_database -tAc "select rolpassword like 'SCRAM-SHA-256$%' from pg_authid where rolname='dbt_runner'"` prints `t`.

## What this window asks of each role

- **Project lead:** the two hand merges ([Zetrach-Solution/power-grid-dt-history#239](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/239), [Zetrach-Solution/power-grid-dt-history#237](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/237)), the password step, and the go for each writing step.
- **Operator:** the gate paused for the window, "go" per writing step, the host quiet, the lock; the slot for the Control Plane's run.
- **Platform:** the ready flips, the applies and their after-checks, the undo if one is needed.
- **Control Plane:** the three diff checks, the `pgdt_dbt` run, the docs re-run.
- **Reviewer:** the verdicts on [Zetrach-Solution/power-grid-dt-history#239](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/239) and [Zetrach-Solution/power-grid-dt-history#237](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/237) by Thu 10-15, and on this sheet.

## Time

Rehearsed or estimated (one set of figures): the go/no-go checks 10 min, step 1 and step 3's merges 4 min, the two applies under 1 min, the password
step 2 min, the dbt run 10 to 15 min (the Control Plane), the docs re-run 2 min, the after-checks of step 7 about 8 min. **About 40 minutes
expected; plan one hour.** Case B adds the D4 sheet's Window 2 (about 41 minutes) before step 1.

## Not measured yet

- The cost of the first read of `public_data.input_coverage` on the live database (the rehearsal copy holds 0 flow rows): step 3 measures it.
- The apply times of 034 and 035 on the live database (the DDL itself ran in about a second on the copy).
