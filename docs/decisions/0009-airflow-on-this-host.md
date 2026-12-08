# 0009. Airflow runs on this host now, Linux-native in WSL2, in parallel with Windows

- Date: 2026-09-13
- Decided by: project lead
- Status: accepted; superseded by 0063
- Amends: 0007 §1 and its Consequences, for Airflow only: the timing, and the IWA-87
  condition

## Context

Decision 0007 placed Airflow "when the lab's Linux server is available", and its
Consequences said no adoption phase starts before the stabilisation sprint (IWA-87)
passes its exit check.

In the week of 2026-09-08 the professor set the next phase: solidifying the
foundation. On 2026-09-13 the project lead ruled three things:
- reproducibility comes first;
- the estimation method is frozen;
- standard frameworks are preferred to hand-built ones.

The project lead follows the work through the map rather than through documents and
code, so the process needs to be visible. The frameworks exist to reinforce the
foundation, not for their own sake.

The lab's Linux server is not available yet. The same day, the project lead installed
WSL2 Ubuntu-24.04 on this host.

## Decision

1. **Airflow runs on this host now, in WSL2 Ubuntu-24.04, Linux-native.**
   - A clone of the repository and a Linux virtual environment live in the Linux
     user's home.
   - Tasks run in Ubuntu and never call Windows programs through interop, the
     Windows Python included.
   - Ubuntu is a rehearsal for the lab server.
2. **In parallel, not a switch.** The Windows route, where the scripts run directly on
   Windows as they do today, keeps working unchanged. More DAGs move only after the
   first gives the same verdicts on Windows and in Ubuntu. Two things count as the same
   verdict:
   - the same exit code from every task of `pgdt_verify`;
   - an explicit "not applicable" on the side where a check cannot run.
3. **Local only.** Every Airflow listener binds to loopback. That includes the API server
   and any log or health server. A start-up check inside Ubuntu fails if one does not.
   Nothing is exposed beyond this host without the project lead's decision.
4. **Started and stopped by hand.** Autostart, whether a systemd unit or a scheduled
   task, is a later decision for the project lead.
5. **Each DAG serves the foundation.** Every DAG names, in its docstring and tags, the
   milestone criterion it serves (IWA-119). The first, `pgdt_verify`, is read-only. The
   next is the one-command rebuild into a scratch target.
6. **For Airflow only, this ruling takes precedence over 0007's condition** that no
   phase starts before IWA-87's exit check. The condition still holds for every other
   framework in 0007.
7. **The rest of 0007 stands.** That includes:
   - §1's placement of Airflow on the lab server once it is available;
   - §4: a runbook, an architecture note, and the project lead's review of the adoption
     pull request;
   - §5: framework work never takes the estimation scientist's time.

## Consequences

- The WSL2 virtual machine is shared with Docker Desktop, and so with both databases.
  Nothing runs `wsl --shutdown` or `wsl --update`, creates or edits `.wslconfig`, or
  touches the `docker-desktop` distribution.
- Enabling Docker Desktop's WSL integration for Ubuntu is a host setting for the
  project lead. It is timed for when nothing is running against the databases, because
  it may restart Docker Desktop.
- A check that depends on the host must give the same verdict on Windows and in Ubuntu,
  or report "not applicable" explicitly on the side where it cannot run. A silent skip
  is never allowed. Two cases are known:
  - `governance/golden.py` hashes files as they sit on disk (IWA-136). IWA-136 fixes it
    so that both sides agree.
  - `governance/check_exposure.py` reads only the Windows firewall and Windows
    listeners. It is not applicable in Ubuntu, and it cannot see a listener inside the
    virtual machine. So its "not applicable" does not mean exposure is covered in
    Ubuntu. Point 3's start-up check is the only guard there.
- `docs/ROADMAP.md` still ties Airflow to the lab server move. Its owner, the platform
  engineer, updates it to cite this record.

## Evidence

- The project lead's rulings in conversation, 2026-09-13: Linux-native; started by hand,
  autostart later; the frameworks reinforce the foundation.
- IWA-119 (the foundation milestone), IWA-120 (Airflow), IWA-136 (host-dependent hashes).
- PR [Zetrach-Solution/power-grid-dt-history#61](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/61), the adoption pull request. Its review found Airflow's log servers bound to
  every address inside the virtual machine.
