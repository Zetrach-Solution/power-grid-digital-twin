# 0017. The platform comes first, and the estimation workflow is re-orchestrated on it later

- Date: 2026-09-15
- Decided by: project lead
- Status: accepted

## Context

On 2026-09-15 the project lead set a new order of work.

- **The estimation method in the repository is outdated.** Newer methods and ideas
  exist. The v6.5 demand estimation for distribution substations may be replaced by
  another version, and the intermediate pipeline steps may change with it.
- **The PV estimation workflow is to be persisted.** It is the method another
  researcher owns, which the platform integrates under decision 0013.
- **The goal is a platform on which agents, or the project lead directly, can
  orchestrate and modify workflows.** Once it exists, the project lead may build the
  new estimation workflow on it personally.
- **Quota.** The team spent most of its quota on context re-read in long sessions.
  Part of the queue refined a method that is about to be replaced.

Until now, the foundation milestone (IWA-119) asked for v6.5 to be reproducible from
the repository alone. Most of what remains of it is estimation work: the p7
hourshape freeze, porting two lost producers, a rebuild check. Estimation refined
only for the sake of this milestone would be work on the outgoing method.

## Decision

1. **The platform comes first.** Here, the platform means the pieces that any
   estimation workflow will run on:
   - merges through the gate, and the audit of main (decision 0015);
   - CI throughput;
   - agent identity;
   - workflow orchestration (Airflow, decision 0009);
   - lineage and the run registry;
   - database migrations, including the validation-side scores table (decision 0016);
   - provenance.

   Where a platform task could be done either generally or specifically for v6.5,
   it is done generally.
2. **Estimation-method work stops until the new workflow is designed.** Nothing new
   is opened on the rebuild segment, the p7 hourshape freeze, the two producer ports,
   or the `pv_regional_gen` provenance change. Their designs are recorded on IWA-119,
   and their branches are parked, not merged:
   - `claude/estimation-p7-check-mode`;
   - `claude/estimation-iwa-125-metrics-backup`, already set aside by decision 0016.
3. **v6.5 is kept as a frozen reference, not rebuilt.**
   - The frozen database, `artifacts/golden/` and `docs/key_numbers.json` already
     hold it, and it stays the baseline that a new method is compared against.
   - IWA-119 narrows to what has landed. Its remaining estimation-dependent rows close
     as "not pursued under 0017", not as done.
   - Paper A is unaffected. Its workspace is separate and frozen.
4. **The PV estimation workflow is persisted as a platform workflow.** It must be
   reproducible, orchestrated and recorded in the run registry. Decision 0013 still
   governs it: it is reproduced faithfully with its own calibration, and it comes under
   the firewall the moment its output becomes a required input of PGDT's engine.
5. **Standing roles.**
   - The platform engineer is the standing role.
   - The estimation scientist and the validator have stopped. Each wrote a state note
     on its tickets, and each restarts from those notes when the new workflow needs it.
   - The validator's scoring code stays on main and keeps passing its contracts.
6. **Nothing that protects the result changes.** These all stay as they are, and no
   published figure moves:
   - the validation firewall (C17);
   - published figures only from `docs/key_numbers.json`;
   - the station-count ladder;
   - the NDA rule;
   - the frozen database.

## Consequences

- The platform queue leads the board. Estimation tickets that remain open are
  labelled as waiting on the new workflow, not as blocked.
- A new estimation method enters through a decision record of its own. It is compared
  against the frozen v6.5 reference with the scoring protocol (decision 0004), and
  `engine_equivalence.py` shows where it departs from v6.5.
- The quota spent after this decision is measured with `governance/framework_metrics.py`
  against the 2026-09-08 → 2026-09-15 baseline, as decision 0015 asks of every
  framework change.
