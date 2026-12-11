# 0070. Two schedulers: Airflow on ESI for data jobs, systemd timers on ESI for host upkeep

- Date: 2026-12-11
- Decided by: the project lead, in the Lead session (the ruling of 2026-12-10 on the data-platform plan, phase P1 "one Airflow": the whole system on ESI); recorded by an agent job (issue #485)
- Status: accepted when the pull request that carries it merges
- Amends: decision 0063, points 3 and 4. Its other points stand: data jobs are Airflow DAGs (point 1), host upkeep is a systemd unit declared in `conf/deploy/host_tasks.yaml` (point 2), 0009 stays superseded (point 5), and the table of ESI units is unchanged.

## Context

The scan of 2026-12-10 for the data-platform plan counted seven schedulers: the Windows Task Scheduler, the WSL systemd timers, Airflow in WSL, Airflow on ESI, the ESI user timers of three accounts, the GitHub Actions `schedule:` trigger, and the `pgdt-ops` heartbeat. The plan's target is two.

Two Airflows loaded the same DAG folder, `orchestration/dags/`: the WSL copy, started at logon by the Windows task `PGDT_StartOrchestration`, and the ESI copy, the `pgdt-svc` user service `pgdt-airflow`. Since the cut-over only the ESI copy may write the warehouse of record, and every DAG the WSL copy ran has an ESI copy. The ESI DAGs `pgdt_verify` and `pgdt_check_results` ping their own Healthchecks checks.

Decision 0063 kept the Windows tasks and the WSL timers as legacy, unchanged (point 4), and code checks on GitHub Actions schedules (point 3). Since 2026-12-10 the whole system runs on ESI and Windows keeps only the Lead's session (#744), so both points are out of date.

## Decision

1. **The scheduler set is two: Airflow on ESI for data jobs, and systemd timers on ESI for host upkeep.** Nothing else schedules PGDT work.
2. **Point 3 of 0063 is replaced: code checks run on GitHub events** (pull request, merge queue, push). A `schedule:` trigger is not used.
3. **Point 4 of 0063 is replaced: the Windows tasks and the WSL timers retire with the Windows exit (#744).** Until then nothing new is added to them.
4. **The WSL Airflow and its MLflow stop.** The task `PGDT_StartOrchestration` and the WSL system units `pgdt-airflow.service` and `pgdt-mlflow.service` leave `conf/deploy/host_tasks.yaml`, with the scripts that only they ran.
5. **The `pgdt-ops` heartbeat moves to one of the two schedulers, or retires.**

## Mainstream equivalent

One workflow scheduler for data jobs (Airflow) and the init system's timers for host upkeep (systemd), on one host. CI runs on repository events. A standby copy of a workflow scheduler on the same DAG folder runs every DAG twice, which is what this record removes.

## Consequences

- Schedulers go from 7 to 6 once the Lead's host steps of #485 are applied (the WSL Airflow stopped, `PGDT_StartOrchestration` unregistered). The later slices of #485 and #744 bring the count to 2: the `schedule:` trigger of the full suite, the `pgdt-ops` heartbeat, the Windows tasks and the WSL timers.
- `orchestration/wsl/start_airflow.sh`, `start_mlflow.sh` and the other scripts of `orchestration/wsl/` stay: the ESI units run them.
- In `docs/architecture/model.yaml`, concern `scheduling`, the `replaces` comment cites this record beside 0063.

## Evidence

- The project lead, Lead session, 2026-12-10: the data-platform plan, phase P1 "one Airflow"; the whole system on ESI.
- Issue #485; decisions 0049 and 0063; `conf/deploy/host_tasks.yaml` on main.
