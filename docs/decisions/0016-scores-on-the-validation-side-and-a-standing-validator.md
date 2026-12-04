# 0016. Scores live on the validation side, three open questions are settled, and the validator becomes a standing role

- Date: 2026-09-15
- Decided by: project lead
- Status: accepted

## Context

Four questions were open on 2026-09-15.

- **IWA-125.** A published re-persist wraps the monthly validation scores that the
  validator wrote into the estimate's run record (`lab_data.estimation_run.metrics`)
  under `superseded`. Three symptoms follow:
  - the scorer cannot re-attach them;
  - a second re-persist nests them;
  - the map embeds the superseded values.

  A patch was built. It backs the scores up to a file and then clears them. That file
  would be validation output written by an estimating-side program, so it would also
  need a new directory declared in the firewall's scope. Every symptom, and that
  firewall question, comes from one place: validation scores are stored in a row the
  estimating side writes, against charter principle 2.
- **IWA-140.** `artifacts/out/MANIFEST.md` had no owner, so two small corrections to it
  could not be made.
- **IWA-103.** Where two stations share a covariate key, the engine keeps one station's
  PV and sums the other's households. Which station survives follows the order of the
  rows. [Zetrach-Solution/power-grid-dt-history#47](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/47) made that order deterministic without moving a value, but no rule says
  which station should win. Every alternative rule moves stored values, and the method
  is frozen during the foundation phase.
- **The validator** has had no window of its own. It runs only as a subagent of the
  lead assistant, so the project lead cannot see its state beside the other roles. Its
  queue now holds four items:
  - the regeneration that decision 0014 asks for;
  - IWA-139;
  - the new scores table;
  - scoring the reviewer's evaluation under 0015.

## Decision

1. **Validation scores live on the validation side.**
   - The monthly scores move to a validation-side table, keyed by `run_id` and written
     only by the validator.
   - The estimate's run record stops holding them, and the map reads them from that
     table by `run_id`.
   - A re-persist then can neither lose nor nest a score, and needs no backup file and
     no new firewall declaration.
   - The hold on published re-persists stays until this lands.
   - The patch branch (`claude/estimation-iwa-125-metrics-backup`) is parked, not merged.
2. **`artifacts/out/MANIFEST.md` belongs to the estimation scientist**, which writes
   most of the files it describes. Charter §5 says so.
3. **For the method freeze, a covariate key collision keeps today's row, written down
   as the rule:** the first station name in codepoint order, then the lowest
   `station_id` within that name.
   - The ticket's option 3 described today's behaviour as "the lowest `station_id`".
     That holds for 16 of the 17 shared keys, but not for Chugoku's `大和`, where the <!-- cjk-ok: data -->
     name order decides. The rule follows today's behaviour, because the ruling's
     intent was that no value moves during the freeze.
   - The rule is stated in code, with a unit test that pins it, including the `大和` case. <!-- cjk-ok: data -->
   - No value moves. The proof is `engine_equivalence.py`, SAME and exact.
   - After the freeze, a station-identity piece of work replaces name keys with unique
     station ids. That dissolves the engine's key collisions and the register's merged
     rows at once. Its effect on counts and joins is tabulated before any change, and
     the validator scores it.
4. **The validator becomes a standing role**, with its own session and worktree.
   - It is started and directed only by the project lead or the lead assistant, never
     by the estimation scientist, as before: whoever builds the estimate does not direct
     its scoring.
   - It works from tickets labelled `validator`.
   - It escalates to the lead assistant and never through a blocking prompt to the
     project lead (0015).
   - Scoring still runs as code, and the agent still writes up verdicts only from
     numbers the code produced.

## Consequences

- **Platform:** the migration and grants for the scores table. The validator writes it;
  the estimating roles are given no write. The map reads the scores by `run_id`. This is
  queued after the framework upgrade (0015), and what the map shows is tabulated before
  and after, so that no published figure moves.
- **The validator** writes scores to that table. The estimation scientist removes the
  metrics handling from persist. The re-attach for `{}` ([Zetrach-Solution/power-grid-dt-history#78](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/78)) can then be removed.
- **The estimation scientist** makes the two waiting edits to `artifacts/out/MANIFEST.md`,
  and implements rule 3 with its proof.
- **The validator's session** follows the launch prompt in its role charter (§8). Until
  Stage 0 gives it its own database role, it writes only through the scorer's gated
  paths, and the rule that one standing agent writes to the development database at a
  time applies to it too.
- **The charter changes in three places:** §4 (the validator's kind, and who starts it),
  §5 (the owner of `artifacts/out/MANIFEST.md`) and §13.

## Evidence

- The project lead agreed to all three of the lead assistant's recommendations, for
  IWA-125, IWA-140 and IWA-103 (project lead, 2026-09-15, Lead session).
- On the validator, the project lead asked whether its conversation could be opened as a
  window of its own, as platform's and estimation's are, so that the sidebar would show
  the state of every worker (project lead, 2026-09-15, Lead session).
- IWA-125: the scoping and the checkpoint of 2026-09-15. IWA-140. IWA-103: its effect
  table covering every area, 2026-09-12.
