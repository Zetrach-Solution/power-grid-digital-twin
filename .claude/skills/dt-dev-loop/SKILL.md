---
name: dt-dev-loop
description: A loop protocol for developing the national distribution-substation demand estimation digital twin autonomously, without the project lead (the user) confirming each step. Start it when the user asks you to proceed autonomously, to run the work as a loop, to decide for yourself and carry on, or to develop like a member of staff, or when a long unattended stretch of development begins. Each turn picks the next task from the BACKLOG → builds → checks itself (checker) → commits → updates memory → moves on. It stops to ask only for decisions at the project lead's level (keep strictly to the boundary below).
---

# Autonomous DT development loop (loop engineering applied)

Not "write a prompt" but "run a loop that generates its own prompts and converges". I build, as the writer (the loop's writer–checker pairing, not the Writer role); the checker (verification and the audit skill) reviews on hard signals; and only **real decisions** go up to the project lead.

## One turn of the loop (run it every iteration)
1. **READ**: read `memory/MEMORY.md`, the open items in `project-national-unification`, and the state of the tasks in progress (STATE). Take the top unfinished task in the BACKLOG.
2. **PLAN**: fix the task's completion condition (Definition of Done) in one sentence. Settle on proceeding from hard evidence (data, equipment names, physics). **Here, small choices take the default and are not asked about.**
3. **BUILD**: implement (SQL migration, script, explorer).
4. **CHECK (evaluator)**: review yourself on hard signals:
   - A change to the estimate is validated on T1/APE (improves, or does not get worse). Confirm that LT_true is not used (no leakage).
   - A structural or database change is checked for consistency (zero drift and the like). After a large change, or every few tasks, call the `dt-integration-audit` skill yourself.
   - An explorer change: the build succeeds and the console shows no errors.
   - **If anything is not green, feed the cause into the next iteration and fix it** (hand the failure log back to the writer).
5. **COMMIT**: commit in meaningful units (three worktrees: main = core and analysis, national = explorer, lab_database = migrations). Pre-commit passes.
6. **RECORD**: update memory (results, findings, open items, one line each). Update the state in the BACKLOG (done; append the next thing found).
7. **LOOP**: move to the next task. Continue until one of the stop conditions below applies.

## ★ The boundary for going to the project lead (decide everything else yourself and carry on)
**Decide yourself (do not ask)**: implementation approach, thresholds, normalisation, which algorithm, validation method, data loading, schema migrations, refactoring, the choice of the next task, and reasonable defaults once told to work autonomously. When unsure, take the choice best grounded in hard evidence and safest, record it in memory, and carry on.

**Go to the project lead (stop)**:
1. **The edge of the leakage rule**: any suspicion that LT_true is used in the estimate (the project's strict rules).
2. **Irreversible or outward-facing actions**: publishing, force-pushing, deleting data, downloading beyond an established pattern, sending anything out.
3. **A fork that changes a research claim**: a choice of direction that changes the paper's core claims (the caliber-consistency rule, the interpretation of accuracy).
4. **The data contradicting the user's premise**: report the contradiction, and while reporting it carry on with whatever can be done (do not stop).
5. **A block with no progress over several iterations (>5)**: raise it with the cause and the alternatives.

**How**: do not ask about small decisions one at a time; **gather them into one review for the project lead**. At a checkpoint (several tasks done, or a major milestone), present what was done, what was decided, the result and what comes next, all at once.

## Definition of Done (common to every task)
- Validation passes (estimate: T1 no worse; structure: consistent). LT_true not used.
- Committed (pre-commit green).
- Memory and BACKLOG updated.
- If the explorer is affected, the build succeeds and has been checked.

## Hard stops (against running away)
- On reaching the project-lead boundary above, stop and raise it.
- More than 5 iterations without progress on the same task → stop.
- A change that makes the estimate worse is not applied (validation decides).

## BACKLOG
The current priority queue is in `memory/project-dt-backlog` (the loop reads and updates it). Consistency checks use the `dt-integration-audit` skill.
