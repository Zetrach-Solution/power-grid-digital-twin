# 0067. Tiered gates: a pull request keeps the fast checks, the heavy ones run in the merge queue

- Date: 2026-12-08
- Decided by: the project lead (approval of 2026-12-08, issue #610); recorded by an agent job
- Status: accepted

## Context

Every push to a pull request ran the database job (every database contract, the golden reference, the imports check), the whole suite in shards and, when the front end changed, the end-to-end specs. Pull requests are small and often stacked, so the same heavy checks ran again on each push, on a pool whose database runners are two. The merge queue (#546, decision of 2026-12-06) is live and required for `main`, so a heavy check can move there and still block every merge.

## Decision

1. **Three tiers.** T1 is the pull request gate: the path filter, the front end's checks when `web/` changed, the unit tests (the imports check, the contracts that read no database, the suite) and the guard of the result. T2 is the merge queue: T1's jobs on the merge group's commit, the database job (every contract, the validation firewall C17 among them, the golden reference, the imports check). T3 is after the merge and nightly: the push run of the database job, the full suite, the main audit, the images and the staging deploy, the scans.
2. **No change reaches `main` without passing T2.** The firewall and disclosure contracts keep blocking the merge, in the queue.
3. **The check names stay.** The ruleset requires the same names on a pull request and in the queue. The database job is skipped on a pull request, and a skipped required check counts as passed. The ruleset's required checks do not grow; the end-to-end check leaves them (item 7).
4. **The same contract runner and contracts** run in every tier; the count of contracts does not change.
5. **A failure in the queue starts a revision.** It removes the pull request from the queue; the relay reads the pull request's number from the merge group's branch and dispatches a revision, and the worker matches that branch to the pull request's current head.
6. **Open.** The unit tests a change reaches (#547) are not chosen by path yet, so T1 still runs the whole suite.
7. **The end-to-end specs are in no tier.** The project lead ruled on 2026-12-08 that they leave CI: the product is not live yet, and front-end changes are checked by hand in the UI inner loop. `e2e.yml` answers `workflow_dispatch` only, so they run on request, and no ruleset check names them.

8. **Database checks by scope everywhere (2026-12-09, the project lead, issue #646).** The database job in the queue and on a push runs only when `contract_scope.db_job_needed` says the change reaches the data layer: nothing a non-data-layer change does can alter the published figures or the contracts. The same rule decides on every event, no second one. The full database job runs nightly at 18:00 UTC (and on request), and a red nightly run opens or updates one `cause/drift` issue. C17's code-side guard stays in the unit job on every pull request.

## Mainstream equivalent

A fast pull request gate with the heavy checks in the merge queue, as GitHub's own guidance for merge queues describes it. The project's departure is that the required names are shared by both events, so no ruleset has to tell a pull request's checks from the queue's.

## Consequences

- A pull request that breaks a database contract is green until it is queued; the queue stops it and the agent revises it. The author learns later, once per merge instead of on every push.
- The main audit reads the checks of the pull request's head; the database job there is a skip, not a pass of the contracts. The queue's run on the merge group's commit is where the contracts are judged.
- The ruleset change (the end-to-end check removed) is applied by the Operator after the workflows are on `main`, and `e2e.yml`, disabled on GitHub today, is enabled again then (RUNBOOK, "The ruleset of main (Terraform)").

## Evidence

Issue #610; RUNBOOK, "Tiered gates".
