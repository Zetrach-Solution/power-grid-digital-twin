# Build roadmap — from research system to operated service

Companion to `docs/BACKLOG.md`. The two split by kind, not by priority:

- **BACKLOG** — debts and decisions inside the numbers: DAO migration, missing DDL,
  the two `norm2`, whether to regenerate v5R. Work that makes the existing result
  more trustworthy.
- **ROADMAP** (this file) — the service half that does not exist yet: CI, API,
  identity, orchestration, frontend v2, the agentic layer. Work that turns a
  result into something companies log into.

Written 2026-09-07 after the requirements interview. Target: **first real company
login, April 2027**.

## How to read a checkbox here

Every item carries a **done-check**: a command or an observation that answers
"is this actually finished" without trusting anyone's memory. An item is ticked
only when its done-check passes. This is the same rule the contracts follow — a
claim nobody can verify is not a status.

---

## What to do first (revised 2026-09-08)

The phases below are ordered by dependency, not by priority, and working through
them in order would be a mistake. Two facts reorder them.

**The critical path to April 2027 is Phase 1 alone.** A company logging in needs
a publication database, an API, an identity provider and the disclosure gate. It
does not need an orchestrator, a rewritten frontend or an agent. **The phases are
lanes, not a sequence** (decision 0034). A lane waits only on another lane's
output, never on a stated order, and a blocked lane is routed around rather than
waited on.

**The estimation engine is the only part of this system nobody else could
rebuild.** A competent team builds the API, the identity layer and the frontend
in a quarter. How far hourly demand for 5,968 substations can be pushed from
public data alone is the part that took two years and carries the paper. So the
service half is not a competitor for the engine's time. The digital twin is
modernised around the champion model (estimate-0.6.5 today), and a new method
arrives as a challenger beside it, so accuracy work and the twin no longer wait on
each other (decision 0034).

Read as three tiers rather than five phases.

### Tier 1 — now, because it shortens the accuracy loop

- **The first two batches of the DAO migration** (`docs/BACKLOG.md` item 1).
  The 44 modules that once hardcoded the container name did not read
  `DT_DB_CONTAINER`: pointed at the frozen database, they opened
  the development one anyway. None is left, and a unit test keeps it so. Accuracy work is a candidate compared against a
  fixed baseline, dozens of times. That comparison needs an isolated database,
  and today the isolation is absent rather than weak.
- **The migration-completeness contract** (BACKLOG item 3). `canonical.hosting_capacity`
  and `public_data.grid_capacity_norm` have no DDL anywhere in this repository, so
  a database cannot be rebuilt from what is checked in — and a rebuildable
  database is what an experiment environment is.
- **The publication split and the storage layer under it** (Phase 1, first three
  items). The same work appears again at the end of this file as the portability
  rehearsal; they were always one task written down twice.
- **Record which vintage of each source a run consumed** (found 2026-09-08).
  `golden.py` proves the database still reproduces the published numbers, and C21
  proves the code that made them is in this repository. Between the two sits a
  gap: nothing records the *data* a run consumed. `canonical.source_catalog` holds
  each source's `doc_date` but not when the file was fetched, its checksum, or
  which fetch a run used. The utilities revise their published CSVs — Chubu and
  Hokuriku republish on their own schedule — so a re-run can silently consume
  different inputs, the earlier run stops being reproducible, and **nothing
  reports it**. This is the same failure mode as `PLOAD_SCALE`: a fact the result
  depends on, living nowhere that anybody checks.
  *Done-check:* a run records a content hash per source; re-fetching a changed
  source and re-running is refused, or reported, rather than silently accepted.
  *Progress 2026-09-11 (IWA-75):* built and rehearsed; not applied.
  `db/migrate_019` adds an append-only registration log. `dt.registry.runs`
  records exact digests of the engine's required files and input tables, plus a
  coarse digest for the 94-million-row flow view. It refuses a run whose inputs
  moved unless a reason is given. In a throwaway database, one added census row
  was refused and named. Live once the migration is applied and persist calls it
  (IWA-79).

### Tier 2 — now, because it costs conversation rather than engineering

The five questions under *Waiting on someone else*, plus two more added on
2026-09-08: whether the non-NDA half may be released as open source, and whether
staging may live on commercial cloud. Their latency is not ours to control, so
asking them late puts somebody else's response time on our critical path.

One of them is an accuracy question and should be asked first: **calibrating
prediction intervals without learning from the evaluation data**. It decides whether an
estimate can carry an interval, and an interval is the step from a number to
something a company can make a decision against.

### Tier 3 — deferred, with the reason recorded

| | when | why not now |
|---|---|---|
| Phase 1, remainder (API, identity, tenancy) | **now (decision 0033, 2026-10-22)**; was from 2027-01 | the deferral's reasons lapsed: the method is frozen at estimate-0.6.5, and the grid front end in `web/` is the API's first consumer |
| Phase 2 (orchestration) | Airflow now, on this host in WSL2 Ubuntu, in parallel with Windows (decision 0009); the rest with the move to the on-prem Linux server (decision 0007) | the pipeline runs about once a year, so orchestration alone would be pushed, not pulled. What pulled Airflow forward is visibility: the project lead sees only the map, so the process has to show what ran and whether it passed (0009). The server move brings the rest of the felt cost: backups, health checks, data refreshes and the map build become one dependency graph. **Airflow**, chosen by the project lead |
| Phase 3 (frontend v2) | **now: grid-0.6.0 on the 0033 API (decision 0034)**; was 2027 H1 | the static explorer reached its ceiling: no navigation, no linked views, no room for further analyses (project lead, 2026-10-22) |
| Phase 4 (agentic) | the report pipeline over the API once its endpoints exist; free-form questions last | its credibility is the product of every layer below it. An agent that is fluent about wrong numbers is worse than no agent |
| Phase 5 (products, scenarios) | unblocked except prediction intervals (decision 0034) | scenarios are a forward problem on the champion model; only an interval on an estimate waits on the ruling above |

**Identity is the one place to spend less than planned.** Keycloak is right the
day a sponsor asks for enterprise SSO and overbuilt before that. Start with the
simplest thing that authenticates invited accounts and keep the seam.

### Technology adoption (decision 0007, added 2026-09-12)

Frameworks enter PGDT where PGDT needs them, in the order the need arrives. What
PGDT does not need goes to a separate public showcase repository. Agents build at
full speed, and each adopted framework ships with a runbook and an architecture note
that a person can follow.
Nothing here starts before the stabilisation sprint (IWA-87) passes its exit check.
Tracked on IWA-99.

| phase | trigger | frameworks | the need they meet |
|---|---|---|---|
| 1 | after the sprint, on this host | MLflow · dbt · Parquet/Delta Lake | comparing experiments against a champion; the canonical and publication layers as tested models with lineage; content-hashed snapshots of run inputs, and the web product's analytics layer |
| 2 | the on-prem Linux server is available | databases off Docker Desktop · Airflow, moving there from WSL2 · Prometheus/Grafana alerting | a runtime that survives reboots and app updates (IWA-88, IWA-96); an hourly series of 52 million points per scenario; one dependency graph for refreshes, backups, health checks and the map. Airflow is the exception to the trigger: it runs on this host now, in WSL2 Ubuntu, and is not held to the sprint's exit check (decision 0009) |
| 3 | cloud hosting is purchased, before company logins | Terraform · S3 lakehouse (publication tier only) · ECS/EKS | hosting the web product; NDA data stays on-premises (C28) |
| showcase | alongside, about a fifth of the effort | Kafka/Redpanda · Flink or Spark Structured Streaming | a live-grid pilot on public real-time feeds. PGDT has no streaming source today |

New capability is chosen in favour of directions that genuinely need these tools:
national weather grids at full resolution (Spark or Ray), scenario ensembles (Ray),
and the natural-language layer of Phase 4. Each is justified on its own ticket.

---

## Stage 0 of the agent team (added 2026-09-11)

`docs/charter/PROJECT_CHARTER.md` organises the work into standing and on-demand
roles. Two standing agents against one development database, one CI runner and
one reviewer is safe only once these are in place. The first item is Tier 1
already; it appears again because this is a second reason it matters.

- [ ] **The database target is actually selectable** — the first two batches of
      the DAO migration (Tier 1). Today 44 modules ignore `DT_DB_CONTAINER`, so
      there is no way to give one agent a different target from another.
      *Done-check:* with the environment pointed elsewhere, no migrated module
      opens the development database.
      *Progress 2026-09-11 (IWA-62):* the platform batch is done: `dt/ingest`
      and `dt/publish`, 23 modules, now off both ledgers. PR [Zetrach-Solution/power-grid-dt-history#10](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/10) (estimation) then
      moved `dt/calib` and `dt/foundation`. The last
      hardcoded container names, the validator's (`dt/validate`), have since gone.
- [ ] **A database role per standing agent, and an experiment schema for
      estimation.** Grants follow `governance/policies/layering.yaml`; where two
      roles write one schema, the split is pinned table by table.
      *Done-check:* connected as the estimation role, a read of `proprietary` is
      refused, a read of `validation` succeeds (decision 0003), a write outside its
      experiment schema is refused, and a write to its experiment schema succeeds.
      *Progress 2026-09-11 (IWA-63):* `db/migrate_018_agent_roles.sql` is written
      and rehearsed, but **not applied**. The rehearsal ran in a throwaway container
      holding the development schema without data: idempotent, reversal clean,
      `governance/check_role_grants.py` green. Decision 0003 settled what
      estimation reads: `validation` and everything computed from it, with nothing
      withheld. It waits on the project lead to apply it and set the two passwords.
- [ ] **`docs/ACCURACY.md`.** The accuracy record and its recorded next steps
      move from agent memory into the repository, each item checked against the
      current code first — at least one queued item is already done.
      *Done-check:* every open accuracy thread has a line with its evidence, or
      is marked as not yet verified.
- [ ] **Ownership is machine-checked.** `governance/policies/roles.yaml`, and a
      contract that every tracked path has exactly one owner.
      *Done-check:* the contract fails on a deliberately unowned path and passes
      once it is assigned.
- [ ] **Merges into `main` are gated.** CI runs on pull requests and on demand,
      and `main` requires the database gates to pass. This is the item deferred
      on 2026-09-08; two writers make it necessary.
      *Done-check:* a pull request with a failing gate cannot be merged.
      *Progress 2026-09-11 (IWA-71):* the first half is done. The gates run on
      pull requests and on demand, and no longer on push, which had doubled every
      pull request's runs on the one runner. Requiring them before a merge,
      branch protection, is still open.
- [ ] **A backup that never ran gets noticed.** The nightly backup runs only
      while its user is signed in, and after the unattended restart of
      2026-09-10 it silently did not run for two nights. A failing backup is
      loud now; a backup that never starts has no chance to fail. The check has
      to ask how old the last success is, not whether the last run erred.
      *Done-check:* with the backup task disabled for a day, the check reports it.
- [ ] **The autonomous loop keeps its state in the repository.**
      `.claude/skills/dt-dev-loop` still reads and writes its queue in agent
      memory and names worktrees from the pre-migration workspace.
      *Done-check:* its READ and RECORD steps name only tracked files.
- [ ] **Every run records its code and its data.** Of the twenty unpublished runs in `lab_data.estimation_run`, one records a git commit, and
      the last experiment it holds is dated before experiments the accuracy notes
      describe: experiments have been happening outside the registry. A ratchet
      contract: runs registered after it lands must carry a git commit and a
      content hash per source.
      *Done-check:* registering a run without them fails the contract.
      *Progress 2026-09-11 (IWA-75):* the registry exists (`db/migrate_019`,
      `dt/registry/runs.py`, `python -m dt trail`), not yet applied. The ratchet
      contract is proposed, not added: a new contract changes the count C27 checks
      in `CLAUDE.md` and `README.md`.
- [ ] **Role charters for the Stage 1 roles**, each with a launch prompt, and
      loaders under `.claude/agents/`.
      *Done-check:* a fresh session started from the platform launch prompt
      states its owned paths and its hard stops without being told.

---

## Phase 0 — Workspace and defences (before anything else)

Nothing here changes the numbers. All of it removes ways to lose work.

### 0.1 Disk

Measured 2026-09-07: `C:` (NVMe SSD, 931 GB) had 103 GB free — 89% full;
`D:` (SATA HDD, 3.7 TB) 7% used. The database belongs on the SSD; cold data
belongs on the spinning disk.

- [x] **Compact the Docker disk image.** Done 2026-09-08:
      **332.47 GB to 137.86 GB, 194.6 GB reclaimed**, and C: free went from
      363.9 GB to 558.4 GB.
      Order that mattered: stop the containers with a timeout so PostgreSQL
      checkpoints and logs `database system is shut down` rather than being cut
      off with the VM; `fstrim` inside the guest (870.5 GiB marked free) so the
      host knows which blocks are dead; then `Optimize-VHD -Mode Full`. Skipping
      the trim would have reclaimed almost nothing, because the VHDX is not
      sparse and holds every block it has ever touched.
      Two things worth knowing for next time. `Optimize-VHD` **needs an elevated
      shell** — the session running this work is not elevated, so the command was
      handed to the user to run. And WSL's own shrink path is closed:
      `wsl --manage --set-sparse true` refuses with *"Sparse VHD support is
      currently disabled due to potential data corruption"*, offering
      `--allow-unsafe` to force it. That was declined: the disk holds the 82 GB
      working database and the 55 GB frozen Paper A baseline.
      *Done-check:* met. 54,925,200 rows, frozen baseline 51 GB, golden
      numerically identical, 31/31 contracts, handover 16 PASS / 0 FAIL.
- [x] **Move cold data to `D:`** — done 2026-09-07, with two corrections found
      by checking the folders before touching them:
      - `Smart meter\raw data` (97.4 GB) was **deleted, not moved**. It is a
        strict subset of `<smart-meter store>\bronze` by path and size (0 files unique
        to C:), and that folder's `bronze_manifest.json` names this exact path as
        the source of its SHA256-verified snapshot of 2026-07-22. Before deleting,
        all nine files of the surviving copy were re-hashed against its
        `CHECKSUMS.sha256`: 9 ok, 0 mismatch, 0 missing. What has to be proven
        intact before a delete is the copy you keep, not the one you drop.
      - `_dbdump` was **left in place**: `RUNBOOK.md:42` documents `../_dbdump/`
        as where pre-rerun dumps go, and it is only 0.9 GB.
      Moved to `D:\archive\`: `_legacy`, `PV estimation`, `_archive`,
      `202606_TEPCO_LT` — 50,490 files / 91,273,225,907 bytes, equal to the
      pre-move baseline. Backups moved to `D:\backup\lab_database`: 48 files /
      73,501,040,279 bytes, likewise exact. C: free went 111.1 GB to 357.2 GB.
      *Done-check:* partially met. Documents (10/10), Python environment and
      `.env` pass; the database items cannot run while the Docker engine is
      down, so 15 PASS / 0 FAIL is still owed.
- [x] **Give the backup task a retention policy.** Done 2026-09-07.
      `backup.ps1` now takes its destination from `BACKUP_DIR` (default
      `D:\backup\lab_database`) and prunes to `BACKUP_KEEP_DAILY` (7) most recent
      plus one per month for `BACKUP_KEEP_MONTHS` (12). The original is kept as
      `backup.ps1.orig-20260907`.
      *Done-check:* met. Against a stub of 30 dated files it kept 11 (the newest
      seven plus one per month), deleted 19, and a second pass deleted nothing.

### 0.1b Deployment discipline (added 2026-09-08)

Two copies of the database stack repository (`lab_database`) exist and had drifted:
`Workspace\lab_database` is under git; `C:\srv\lab_database` is not, yet it is what
the running containers bind to and what the auto-start task calls. The first
reading here was that this is duplication to collapse. That was wrong. It is the
source/runtime split — a git repository and the thing deployed from it — and on a
machine that is meant to grow into a staging role, the split is what should be
kept and repaired.

What is actually broken is the direction. `docs/manual.pdf` and `manual.tex`
exist only in the runtime copy, which means someone edited it in place. A staging
environment predicts production only because it is reached the same way
production is reached. Hand-edit it once and it predicts nothing.

- [x] **Pull the runtime copy's unique files back into git.** Done 2026-09-08.
      Four files existed only in the deployment: `docs/manual.pdf`,
      `docs/manual.tex`, `init/demo_data.sql`, and `scripts/start_services.ps1` —
      the script the auto-start task runs to bring the database up. They were
      captured as they were rather than tidied on the way in; changing them is a
      separate act from recording them. `docker-compose.tools.yml` was also brought
      into step, the runtime holding the newer of the two.
      Compared by content hash rather than timestamp, because a copy has a
      different mtime and identical bytes, and mtime would have buried the four
      real differences under 160 false ones.
      *Done-check:* met. `deploy.ps1` reports nothing present in the runtime and
      absent from git.
- [x] **`deploy.ps1`: one-way sync from git to `C:\srv`.** Done 2026-09-08.
      Dry run by default; `-Apply` to act. Excludes what belongs to the environment
      rather than the repository — `.env`, backups, logs, the data directory — and
      names any file present in the runtime but absent from git, so an edit made in
      the wrong place is reported before the next deploy buries it.
      *Done-check:* met in both directions. A file created in git appeared in
      `C:\srv` after deploying; a file altered directly in `C:\srv` was overwritten
      by the next deploy. Afterwards the compose file still validates, the
      auto-start task is still Ready, all five containers run, and `.env` was
      untouched. The deployment went from 65 files to 141 — it had been that far
      behind.
- [x] **Reconcile the three `.env` files.** Done 2026-09-08, and the worry
      dissolved on measurement: **no key holds a conflicting value anywhere.** The
      git copy has 12 keys, the runtime 15, and the archived `202606_TEPCO_LT` one
      just the database password. The ten keys they share agree exactly, so there
      was never any ambiguity about which credentials are live. The differences are
      each side carrying its own concerns — Grafana and Metabase settings in the
      runtime, backup retention in git.
      `deploy.ps1` excludes `.env` for that reason: it is environment state, not
      repository content, and a deploy that overwrote it would break the tools.
      *Done-check:* met. See 0.3c for the separate matter of the password itself.
- [ ] **Give the main database container a compose file that belongs to it.** It
      was created from `202606_TEPCO_LT\docker-compose.yml`, a pre-migration
      workspace archived to `D:` on 2026-09-07. The running container is
      unaffected — a container does not read its compose file after creation, and
      the bind mount it uses (`C:/srv/lab_database/init`) still resolves — but its
      lifecycle file should not live in an archive.
      **The database belongs to `lab_database`, not to this project.** It is shared
      infrastructure with several consumers; PGDT is one of them.
      Putting its compose inside this repository would make shared infrastructure
      a child of one of its consumers. What PGDT should own is a compose for its
      *own* services — API, identity, frontend — which arrives in Phase 1.
      *Done-check:* `docker compose ps` from the lab_database runtime lists
      `pgdt-db`, and the row count is still 54,925,200.
- [x] **Backups are encrypted at rest.** Done 2026-09-08. The dumps contain the
      `proprietary` schema, and 51 of them sat in clear text because the script
      looked for 7-Zip with `Get-Command 7z` — winget installs it without touching
      PATH, so the lookup failed and encryption was skipped behind a warning
      nobody reads. The script now resolves 7-Zip by full path. It also used to
      delete the plaintext without checking whether the archive was created;
      it now verifies the archive opens first.
      *Done-check:* met by a real run — see below.

### 0.1c The Docker socket defect (open, 2026-09-08)

Docker Desktop was dead from 2026-08-13 to 2026-09-08 — twenty-six days in which
every nightly backup hung on `docker exec` instead of failing, so nothing
reported it. The engine could not start because it could not **remove** its own
Unix socket files:

    remove ...\Docker\run\dockerInference: The file cannot be accessed by the system.

They are zero-byte reparse points. `File.Delete`, `Remove-Item` and
`fsutil reparsepoint delete` all fail with error 1920. It is self-poisoning:
each start creates a socket the next start cannot remove, so fixing one directory
just moved the failure to the next service in line.

The workaround is to move both directories aside **before** starting, so Docker
recreates them from scratch:

    Get-Process | Where-Object { $_.Name -match '^(Docker Desktop|com\.docker)' } | Stop-Process -Force
    Rename-Item "$env:LOCALAPPDATA\Docker\run" "run.old-$(Get-Date -f HHmmss)"
    Rename-Item "$env:LOCALAPPDATA\docker-secrets-engine" "docker-secrets-engine.old-$(Get-Date -f HHmmss)"
    Start-Process "C:\Program Files\Docker\Docker\Docker Desktop.exe"

- [ ] **Find why Windows cannot delete these reparse points.** Until then every
      Docker restart needs the dance above. Likely candidates: real-time
      anti-virus holding the handles, or filesystem damage on C: (`chkdsk`).
      *Done-check:* delete a freshly created socket file with `Remove-Item` and
      have it succeed.
      Recovery steps, measurements and what has been ruled out are in
      `docs/runbook/docker_socket_recovery.md`. **A reboot is the untried first
      move**: the driver was replaced on 2026-08-12 and the machine has not
      started clean since.
- [x] **Make the backup script fail instead of hanging.** Done 2026-09-08.
      Every Docker call now runs through a helper with a hard timeout, and a
      preflight refuses to start when the daemon is unreachable.
      *Done-check:* met, against a deliberately broken engine reproducing the
      2026-08-13 condition. **61 seconds, exit code 1**, where the old script hung
      for sixteen hours. A normal run still produces an encrypted, verified dump.

### 0.2 Continuous integration

Done 2026-09-08. Workflow in `.github/workflows/gates.yml`.

- [x] **Self-hosted runner on this machine.** The first runner of the logged-on session, labels
      `self-hosted,Windows,X64,dt-db`, installed under
      `<profile>\actions-runner` — outside the repository, and outside
      `C:\srv` so it cannot be confused with the deployed runtime. A logon task
      (`GitHubActionsRunner_PGDT`) restarts it after a reboot; without that, CI
      would sit queued and silent, which is the failure mode this whole phase
      exists to remove. Installing it as a Windows service needs elevation and
      would be sturdier — worth doing when an elevated session is available.
      *Done-check:* met. The runner reports `online` and has completed runs.
- [x] **Gates on every push** (since 2026-09-11, on every pull request and on
      demand instead: IWA-71). Two jobs, split by whether they need the database,
      so a database outage cannot hide a code regression behind an infrastructure
      failure. Both build their environment from `requirements_lock.txt`, which
      also keeps proving the lock file is sufficient. The database job fails fast
      with one clear message when the daemon is down, rather than letting four
      later steps fail in four different ways.
      *Done-check:* met, and the interesting half is the negative test. A branch
      that hand-edited `docs/key_numbers.json` to say 9,999 substations was pushed
      on purpose; **C15 caught it and CI went red**, naming the field and printing
      both values. A green pipeline proves nothing until you have watched it bite.
- [x] **Generated artefacts may not go stale.** Covered by
      `gen_key_numbers.py --check`, which compares the figures against the
      database. A separate step that regenerated the file and demanded no git diff
      was written, failed, and was removed: the file records its own generation
      time, so regenerating always changes a line. It was comparing the wrong
      thing. When the OpenAPI client arrives it will need a real diff check,
      because it has no `--check` of its own.
      *Done-check:* met by the same red run above.

Three things this cost, all worth writing down because they will recur on any
Windows self-hosted runner:

| symptom | cause |
|---|---|
| `pwsh: command not found` | only Windows PowerShell 5.1 here; PowerShell 7 is not installed |
| step scripts refused to run | every execution-policy scope reads Undefined; the shell is now declared once with `-ExecutionPolicy Bypass`, keeping the workaround in the workflow rather than loosening the machine |
| C21 failed only in CI | `actions/checkout` clones one commit deep by default, and C21 asks `git cat-file` about historical commits. Fixed with `fetch-depth: 0` — a check that passes locally and fails in CI usually means the environment differs, and the honest response is to give CI what the check needs |

### 0.3 Least privilege

The starting assumption here was wrong and worth recording: the plan said
"everything runs as the postgres superuser, so read-only roles need designing".
They were already designed. `student_ro`, `researcher_rw`, `proprietary_ro`,
`pi_admin` and the mcp roles exist, with grants that hold up under inspection —
`student_ro` reads 180 tables and **cannot see `proprietary`**, and `validation`,
`canonical`, `release` and `staging` carry no ACL at all, so only the owner
reaches them. The gap was never the design. It is that nothing uses it: the only
connection to the database is `postgres`.

- [x] **A read-only role for the service layer.** `db/migrate_016_service_read_role.sql`
      creates `pgdt_service_ro`: SELECT on `canonical` and `release`, nothing else.
      Default privileges are set so tables added later inherit the grant, because a
      role that silently goes stale gets "fixed" by handing out a wider one.
      NOLOGIN and no password — the service's login role is minted when there is a
      service to hold it. A credential created before anything can use it is only
      something to leak.
      *Done-check:* met, by assuming the role rather than reading the grants.
      `canonical.demand` 1,001,952 rows and `release.v63_run_meta` 20 rows read;
      `validation`, `proprietary`, `lab_data` and `public_data` refused; `INSERT`
      refused.
- [x] **Tighten `C:\srv`.** The real finding was not that `.env` was readable.
      It was that `NT AUTHORITY\Authenticated Users` held **Modify** on the whole
      tree — any local account could rewrite the database's init scripts and its
      compose file. That is inherited from `C:\`, which is the trap in creating a
      directory at the drive root: a folder under a user profile would not have it.
      `C:\srv` now grants only SYSTEM, Administrators, `<user>` and `lab-db`
      (`lab-db` is the database service account — the AutoStart task runs as it, and
      it logged on at boot).
      *Done-check:* partially met. See below.
- [x] **Propagate the tightening to `C:\srv\lab_database` and below.** Done
      2026-09-08 by the user from an elevated shell: 9,378 objects processed,
      0 failed. The agent session could reach only `C:\srv` itself —
      `lab_database` is owned by the `lab-db` service account and `<user>` holds
      Modify without the right to change permissions.
      *Done-check:* met. Neither `BUILTIN\Users` nor `Authenticated Users`
      appears on `C:\srv`, `lab_database`, `.env`, `init` or the compose file;
      SYSTEM, Administrators, `<user>` and `lab-db` are all still there; the file
      still reads and the AutoStart task is still Ready.

- [x] **Secrets: deliberately not escalated.** The roadmap asked for secrets out of
      `.env` files and injected at container start. Downgraded on 2026-09-08 with
      the user's agreement, because the honest options on a single machine are
      thin: Windows Credential Manager binds to one user and Compose cannot read
      it, Docker secrets want swarm, and a real vault belongs with a server. What
      is true today is that the `.env` files are all in `.gitignore` and **git
      tracks none of them**, and the exposure that mattered was the filesystem ACL
      above rather than the file's existence. A secrets manager arrives with the
      service in Phase 1.
      *Done-check:* met. A search of the repository finds no passwords outside
      `.env.example`.

### 0.3b Work that needs an elevated shell

These sessions are not elevated and UAC cannot be satisfied from a script, so
the remaining administrator tasks are collected in `governance/elevated_tasks.ps1`
to be run in one sitting. Diagnostics first and read-only; the single change at
the end asks before acting.

- [ ] **Find why Windows refuses to delete the Docker socket reparse points.**
      Three further candidates were tested and eliminated on 2026-09-08 from an
      elevated shell: filter drivers (all stock Windows), filesystem damage (the
      volume is clean), and the privileged helper `com.docker.service` — which was
      genuinely misconfigured, Stopped and Manual where Docker Desktop wants
      Automatic, and whose repair changed nothing. Convincing theories that turn
      out to be wrong are worth recording; the next person would certainly try
      that one. Detail in `docs/runbook/docker_socket_recovery.md`.
      Next: create a plain AF_UNIX socket outside Docker and try to delete it.
      That is the experiment separating "these particular files are special" from
      "this machine cannot manage AF_UNIX socket files at all", and nothing tested
      so far distinguishes the two. It needs .NET 6+ or a small C program; neither
      is installed.
      *Done-check:* a freshly created socket file deletes with `Remove-Item`.

Deliberately not done, and why: the `postgres` superuser was left alone — not
renamed, not demoted, password unchanged. Locking yourself out of the database is
the fastest way to turn a tidying exercise into an outage. No existing grant was
revoked either; revocation waits until each consumer has been shown to no longer
need it, which is a separate piece of work from adding a role.

### 0.3c Rotate the database password (owner: user, 2026-09-08)

- [ ] **Rotate `POSTGRES_PASSWORD`.** The agent printed it to a session transcript
      while comparing the three `.env` files. The comparison script claimed it
      would not show values; the expression meant to return a boolean returned the
      list of values instead, and nothing checked the output before real data went
      through it. The same shape as several defects this project has already found:
      a safety property asserted rather than demonstrated.
      Exposure is bounded — the database listens on localhost only — but the value
      now sits in `.claude` session logs on this machine.
      Consumers to update: the three `.env` files (git copy, `C:\srv`, and the
      archived `202606_TEPCO_LT` one on `D:`), and any TCP client — pgadmin,
      metabase, grafana, `DT_DSN`. `docker exec` uses the local socket and is
      unaffected.
      *Done-check:* the old value no longer authenticates, and the tool containers
      still connect.

### 0.4 Vocabulary

- [x] **`docs/GLOSSARY.md`** — done 2026-09-08, and its standing changed the same
      day. English is now the project's official language for everything, not just
      for code, so every Japanese source term gets rendered at least once — and a
      term rendered twice by two people is a term with two names. Unifying the
      language raised this table's importance rather than lowering it.
      Forty-five rows, harvested from the terms the repository actually uses
      (ranked by frequency across tracked code and documents) rather than invented.
      Grid assets, registers and areas, estimation and validation vocabulary,
      operations, plus rendering rules for fiscal years, units and station counts.
      **Metric names are deliberately absent.** All twenty-seven already live in
      `canonical.metric_catalog` in both languages, which the map and the API read
      from. Copying them here would create a second source for the same fact, and
      this project has already paid for that once.
      *Done-check:* met. The map's English wording and the table agree on the terms
      that matter — distribution substation, hosting capacity, register, flow,
      gross — and contracts still pass 31/31.

---

## Phase 1 — API and identity

The first consumer of the API is our own frontend. Building endpoints for an
imagined customer produces contracts nobody uses and everybody maintains.

- [x] **Declare what may leave, before writing anything that dumps it.** Done
      2026-09-08 (`db/migrate_017`, contract C28). The publication face is 30 base
      tables in `canonical` and `release`; `metadata.table_catalog` knew about none
      of them, so the boundary would have been set by whoever typed the dump
      command. Now 27 are registered `public` and three `lab`, and C28 fails on any
      unclassified table. One of the three — `canonical.audit_scorecard`, our own
      dimension-by-dimension self-assessment, currently carrying a C — would have
      shipped to the sponsor companies under any dump driven by schema name.
      *Done-check:* met. C28 was shown to fail before the migration and pass after.
- [ ] **Split the database in two.** Development (76 GB, NDA inside, never leaves
      the machine) and publication (the registered `public` tables — 1.04 GB
      measured 2026-09-08, seventy-three times smaller). Only the publication
      database travels to staging, and the dump is driven by the registration
      rather than by a list of schema names, so C28 governs it.
      *Done-check:* restore the publication database onto a second port and get
      the same figures as `docs/key_numbers.json`.
- [ ] **Raw and intermediate data become Parquet; PostgreSQL keeps the serving
      layer.** Today ~97 GB of source data sits on `D:` as opaque files and every
      question about it has to go through the database. As Parquet it is readable
      in place by DuckDB or Polars, which is what an accuracy experiment actually
      wants: open one region, one year, without touching the operational database.
      **Deliberately not Spark.** At this size on one machine a columnar file plus
      an in-process engine is faster and has no cluster to operate; Spark would be
      a cost paid for a scale this project does not have.
      *Done-check:* an experiment reads a region-year from Parquet without a
      database connection, and the figures match the same query through `dt/db`.
- [ ] **`canonical` is built by dbt models rather than by hand-written scripts.**
      The layer is already a set of SQL projections, so this is a change of
      mechanism rather than of meaning, and it removes a whole class of defect
      structurally: BACKLOG item 3 exists because two tables in daily use have no
      DDL anywhere in this repository. Under dbt a table that no model produces
      does not exist. Lineage and documentation are generated instead of
      maintained, and dbt tests take the shape the contracts already have.
      The cost is honest: one more tool, and some overlap with checks we own.
      *Done-check:* `canonical` rebuilds from an empty schema with one command,
      golden still matches bit for bit, and BACKLOG item 3 closes.
- [ ] **Read-only API, five to eight endpoints**, shaped by the interview's core
      action — look up the substations in an area I care about: area to stations,
      station to 8,760-hour series, station to hosting capacity, version and
      provenance, metric catalogue.
      *Done-check:* an OpenAPI document renders and the endpoints answer.
- [ ] **Keycloak, invitation-only accounts.** Self-hosted, free, and it speaks
      enterprise SSO on the day a sponsor asks for it.
      *Done-check:* log in as an invited test account; log in as nobody and fail.
- [ ] **The disclosure gate runs per request**, not at build time. Today
      `dt/disclosure` can only act when an artefact is generated; once the file is
      sent, the rule no longer applies to it. In a service it applies every time.
      *Done-check:* request a fine-grained slice as a low-privilege audience and be
      refused, with the refusal recorded in `metadata.access_log`.
- [ ] **The semantic layer wraps `canonical.metric_catalog`.** Metric definitions
      already live in the database in two languages; the API serves those, so the
      map, the reports and later the agent all quote the same definition.
      *Done-check:* change a definition in the database and see the API's answer
      change without a deployment.
- [ ] **Tenancy seam in place, tenant features closed.** Schemas, row-level
      security and per-tenant audit exist from the first day even while empty.
      Retrofitting an isolation boundary is a rewrite; declaring one costs a file.
      *Done-check:* contract C23 covers the tenant schemas.

---

## Phase 2 — Operations

**Airflow is the orchestrator now** (decision 0009, which overtook the earlier
"defer until it hurts"). What follows is the shape the rest takes as it arrives.

**Airflow only; dbt defines every dataset** (decision 0049). Airflow 3 is the only orchestrator, with
assets and asset-aware scheduling; its tasks call the existing scripts and dbt. dbt is the single dataset
definition: models with enforced contracts, and sources for the tables scripts build. The target is a contract
that fails CI on a table that dbt does not declare, so an agent cannot add an undeclared table; it is not built
yet and will fail CI once slice 0 lands. Dagster was weighed twice and is not
used: the two orchestrators overlap, and one orchestrator is the mainstream pattern.

- [ ] **Wrap the pipelines as orchestrated DAGs** (Airflow). Wrap, do not
      rewrite: the scripts stay, the orchestrator learns their dependencies.
      *Done-check:* a full national run executes from the orchestrator and golden
      still matches bit for bit.
- [ ] **A failing contract stops the run**, rather than printing and letting the
      downstream tasks proceed on a result nobody vouched for.
- [ ] **Freshness, not uptime.** Updates follow the fiscal-year calendar, so the
      thing worth alerting on is that the published version is older than promised.
      *Done-check:* the dashboard shows version age per region.

---

## Phase 3 — Frontend v2

- [ ] **React + MapLibre GL + vector tiles**, served from the API.
      *Done-check:* the map opens in under three seconds on a normal connection.
- [ ] **Runtime configuration, never build-time.** One image, every environment.
      A neighbouring project baked its API URL into the client bundle and can no
      longer share an image between development and production — build once,
      deploy anywhere stops being true the moment you do that.
      *Done-check:* the same image digest runs locally and on staging.
- [ ] **The static explorer retires to a report artefact** — a dated national
      snapshot, good for archives and for people without accounts. It stops being
      the product and becomes a deliverable.

---

## Phase 4 — Agentic layer

Two stages, in this order: canned reports first, questions inside the report
afterwards. The credibility of this layer is the product of every layer below it,
which is why it ships last.

- [ ] **Report pipeline**: template plus narrative, where every number is a tool
      return value rather than something the model recalled.
      *Done-check:* every figure in a generated report traces to an endpoint.
- [ ] **MCP tools over the semantic layer.** The model never writes SQL — the
      failure mode this avoids is an answer that is fluent, plausible and wrong.
- [ ] **Every question and answer lands in the audit log.**
- [ ] Model choice — local or hosted — stays behind an interface until there is
      something to compare on real Japanese report text.

---

## Phase 5 — Products and scenarios

Blocked on decisions recorded in `docs/BACKLOG.md`, and on the phases above.

- [ ] `dt/simulate` — a separate package from `estimate`, because inferring the
      present from observation and projecting a consequence from an assumption are
      different kinds of claim with different confidence stories.
- [ ] Prediction intervals — **needs a methodology ruling first**: calibrating with
      out-of-area validation residuals touches the research rule on evaluation data (decision 0069).
- [ ] EV siting, DER opportunity map, congestion and curtailment risk. The first
      and third are blocked on `canonical.hosting_capacity` and
      `public_data.pv_curtailment_fy2024`, neither of which has a generator or DDL
      in this repository (BACKLOG item 3).

---

## Waiting on someone else

Not blocked work — work that cannot start until an answer arrives.

| Question | Who answers | Blocks |
|---|---|---|
| What is the private data companies would upload — scenario parameters, or their own metering? | the sponsor companies | isolation strength; Phase 1 tenancy design |
| May published data be hosted on commercial cloud? | the professor / ESI | where staging lives. The hybrid design retreats either way, so this does not block Phase 0–2 |
| May the non-NDA half be released as open source? | the professor / ESI | nothing today, but the answer shapes how the repository is written from here — a repository that will be public is written differently from one that will not, and retrofitting that is expensive |
| Regenerate the ten published v5R runs? | the professor | provenance debt |
| Unify the two `norm2` implementations? | the professor | a caliber change |
| Prediction-interval calibration versus the evaluation data | the professor | Phase 5 |
| Keep a sealed set of truth stations that is never used to choose between methods, and confirm each adoption on it once? | the professor | the experiment protocol (`docs/charter/roles/estimation-scientist.md` §6). Without it, repeated experiments against the same truth partly select noise. More pressing since decision 0003 put truth in the estimation scientist's view |
| May a model trained with truth as its label be adopted outside the calibration area, and on what held-out design? | the professor | adopting any such model outside TEPCO (decision 0003). Training on TEPCO truth and scoring elsewhere is not blocked |

---

## Rehearse the move before needing it

Portability is not a document. It either worked last Tuesday or it was never
tried. `PORTABILITY.md` describes the move; the freeze bundle (`L1_code` /
`L2_data` / `L3_golden` / `runtime` + `reproduce.sh`) is already the packaging
mechanism, built for reproducing the paper and equally suited to shipping a
release.

- [ ] **Restore the publication database to a second port on this machine and let
      `reproduce.sh` verify it.** A move that succeeds locally is a move that can
      be attempted elsewhere.
      *Done-check:* the reproduced figures equal `docs/key_numbers.json`.
