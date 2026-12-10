# 0003. The estimation scientist may read truth for analysis

- Date: 2026-09-11
- Decided by: project lead
- Status: accepted, amended by 0069 (point 2: C17 and the permission table are gone; point 3: the ban on leave-one-out is a research rule)

## Context

Migration 018 (PR [Zetrach-Solution/power-grid-dt-history#9](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/9), IWA-63) gives the estimation scientist its own database role.
As first written, it withheld five tables computed from validation truth. The
platform engineer also asked whether to withhold the examiner statistics and
`lab_data.estimation_run.t2_capture_pct`, a column filled from one. Behind both sat
the role charter, under which the estimation scientist did not read validation truth
at all.

The project lead answered no to all three, for two reasons:

- Exploratory method development needs error analysis against the truth: where the
  estimate misses, by how much, and what in the model explains it.
- Supervised learning needs the truth as its label.

Both are ordinary practice. Neither is a licence to let truth into the estimate.
Keeping it out is what the paper rests on: how far public data alone can reach.

## Decision

1. **Reading.** The estimation scientist may read, for analysis:
   - validation truth;
   - the tables computed from it;
   - the examiner statistics.

   `pgdt_estimation` gets SELECT on `validation`, and nothing in the schemas it reads
   is withheld from it, with two exceptions: `proprietary`, which stays closed, and
   the sealed set (point 4).
2. **Using.** Outside the calibration area (TEPCO), nothing computed from truth
   becomes an input to the estimate. That covers:
   - a coefficient;
   - a residual correction;
   - a trained weight;
   - a list of stations chosen by their error.

   Contract C17 and the permission table in `governance/firewall_scope.py` are
   unchanged, and they stay the enforcement. Reading truth is allowed; routing it
   into the estimate is not.
3. **Supervised learning.** A model trained with truth as its label may be built
   and scored in `exp_estimation`. Training on TEPCO truth and scoring in the other
   areas needs no further ruling.

   Adopting into the estimate a model trained on truth from outside TEPCO needs two
   things:
   - the professor's ruling on the design;
   - accuracy reported on stations that took no part in training or in choosing
     the method.

   Leave-one-out and similar designs stay forbidden nationally, as `CLAUDE.md`
   says. A ruling that permits a held-out design amends `CLAUDE.md` along with it.
4. **The sealed set.** Charter principle 2 changes from "does not hold its test
   set" to "does not hold its final test". Suppose the professor rules for a sealed
   set of truth stations (`docs/ROADMAP.md`, "Waiting on someone else"). Then:
   - the validator owns it;
   - it is withheld from `pgdt_estimation` row by row;
   - it confirms an adoption once and is never used to choose between methods.
5. **Recording.** Every hypothesis ticket says whether it used truth, and how.
   Until the sealed set exists, a result reached by comparing variants against the
   same truth is reported as exactly that.

## Consequences

- PR [Zetrach-Solution/power-grid-dt-history#9](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/9) changes:
  - it drops the withheld set;
  - it grants SELECT on `validation` to `pgdt_estimation`;
  - `governance/check_role_grants.py` asserts the new set. It still refuses
    `proprietary` and still proves the role cannot write outside `exp_estimation`.
- Three charters are amended alongside this record: the project charter §2, the
  estimation scientist's role charter §3 and the validator's §2.
- The forking-paths risk rises: with more truth in view, more variants can be
  compared against it, and the best of them partly reflects noise. That makes the
  sealed-set ruling more pressing. The question of supervised learning joins it on
  the professor's list.
- This rules out using a truth-derived artefact in the estimate outside TEPCO
  without the professor's ruling, however it is packaged.

## Evidence

- PR [Zetrach-Solution/power-grid-dt-history#9](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/9) (`db/migrate_018_agent_roles.sql`) and IWA-63.
- The project lead's answers, 2026-09-11.
- `CLAUDE.md`, "Disciplines that protect the result", point 1.
- Contract C17.
