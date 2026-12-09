# 0066. anthropics/claude-code-action for the agent pipeline: adopt in part, behind a proof of concept

- Date: 2026-12-09
- Decided by: the project lead decides; this record is the Lead's draft for that decision (issue #632, written by an agent job)
- Status: proposed
- Amends: none. It would change the placement of the agent dispatch and review runner described in RUNBOOK.md, "Agent jobs on ESI"; nothing moves with this record.

## Context

The standing order of 2026-12-08 is build or buy, always buy first. On that day the label state machine that dispatches and revises agent work (`agent:work`, `agent:revise`, `revision/1..3`, `state/waiting-human`) made the project lead a manual router: they added `agent:revise` by hand to seven pull requests. The official path for Claude in GitHub is `anthropics/claude-code-action@v1`. This record maps our homegrown parts against it and recommends. It is a decision, not the migration; no workflow changes with it.

**How far the evidence reaches (read this first).** The agent job that wrote this record could not fetch `action.yml`, `docs/usage.md`, `docs/security.md` or the docs page (code.claude.com/docs/en/github-actions): its tools read this checkout only. Every statement about the action below is therefore the drafter's recollection of the public interface, marked **recalled**, or **not confirmed** where the drafter does not know. None is a quotation. The statements about our own parts are read from this checkout. Step 0 of the migration (below) is to check every **recalled** line against the action's `action.yml` at a pinned commit and fill in the citation; the project lead should not rely on a **recalled** line until that is done. Statements marked **ours** are facts of this repository and need no check.

## Component map

Sizes are the issue's, on main as of 2026-12-09. "Replaces" is judged against what the action does by design (recalled), not shown.

| Part | Size | Verdict | Evidence |
|---|---|---|---|
| `.github/workflows/agent_job_trigger.yml` | 192 | **Replaces in part.** The action starts on `issues` (assigned, labeled), `issue_comment`, `pull_request_review` and `pull_request_review_comment` itself (recalled). Not replaced: the `release` job (GitHub issue dependencies), the conflict sweep on push to main, the red-check dispatch with the failure taxonomy, the fork and trust conditions | ours: the file; action triggers recalled |
| `.github/workflows/agent_job.yml` | 334 | **Replaces in part.** The `work` step that runs `claude -p` could be the action. The `wait` queue, the `work`/`publish` split, the artifact bundle, the database role proof and the App-key environment do not go. The cap can be a `concurrency` group instead of the poll loop only if one group can hold three runs, which GitHub does not do (see Concurrency) | ours: the file |
| `orchestration/agent_job/worker.py` | 1,451 | **Does not replace, mostly.** Its work is admission, the revision brief (failed logs, trusted reviews), the round counter, and `publish` (bundle checks, protected paths, secret scan, author check, push as the App). The action has no equivalent of these checks (not confirmed). Only argument and prompt assembly (`claude-args`, `prompt`) could move | ours: the module docstring |
| `.github/workflows/reviewer.yml` | 301 | **Replaces in part.** The `review` job (a read-only model that writes findings JSON) can run as the action in automation mode with `prompt`, read-only tools and a JSON schema (recalled). The `decide` job does not go | ours: the file |
| `governance/review_decision.py` | 334 | **Does not replace.** Policy as code: four conditions, the sha named in the approval, routing to a person. The action has no approval policy (recalled) | ours: the docstring |
| `orchestration/agent_job/failure_class.py` | 89 | **Does not replace.** Classifies a red check as infra, drift or code before a revision is spent. The action reacts to events; it has no such taxonomy (not confirmed) | ours: the docstring |
| `.github/onloop/agent_job.prompt.md` | 61 | **Stays.** It becomes the action's `prompt` or a file it reads. No reason to lose it | ours |
| Labels | 6 of ours that drive the machine | See target design | ours: worker.py constants |
| `tests/unit/test_agent_job.py` | not in the issue's list | Shrinks with the code that goes; the tests of what stays stay | ours |

## Answers

Each: the answer, then its status.

**Triggers.** Issue assignment: yes, input `assignee_trigger` names the user (recalled). A label: yes, input `label_trigger` (recalled). `@claude` in an issue or comment: input `trigger_phrase`, default `@claude` (recalled). A PR review: the action runs on `pull_request_review` and `pull_request_review_comment` events (recalled). Automation mode: when `prompt` is given, the action runs without a mention on any event, `workflow_run` and `schedule` included (recalled). The inputs the drafter remembers: `prompt`, `claude_args`, `settings`, `github_token`, `anthropic_api_key`, `claude_code_oauth_token`, `trigger_phrase`, `assignee_trigger`, `label_trigger`, `base_branch`, `branch_prefix`. **Recalled; the exact names and which events an input accepts are not confirmed.**

**Issue runs.** Does the run create the branch and open the pull request itself? Recalled: it creates a branch (prefix `claude/` by default) and posts a link that opens a pull request; whether it opens the pull request itself in v1 is **not confirmed**. Does a review-comment run push fixes to the PR's branch? Recalled: yes, to the branch of the pull request it runs on, for a same-repository pull request. **Not confirmed**, including whether it is a fast-forward and never a force push; we require that.

**The model's permissions.** `--disallowedTools`, `--allowedTools` and `--permission-mode` pass through the `claude_args` input to the CLI (recalled), and `settings` takes a settings JSON or a path (recalled). If `settings` is the CLI's own settings file then our Stop hook (#617) and our deny rules (#621) are honoured, since the CLI runs them. **Not confirmed**: that the action does not overwrite `settings` with its own, and that hooks run in the action's SDK mode. This is the first thing the proof of concept must test.

**The write credential.** Recalled: the action obtains a token (by the Claude GitHub App through an OIDC exchange, or the `github_token` input you pass) and uses it for its own comment and branch calls; the model's Bash tool runs in the same job, so the token is reachable by the model unless the token is withheld (recalled, not confirmed). Can it run with no push? **Not confirmed.** If the action's write permission can be turned off (job `permissions: contents: read` and a `github_token` that reads) and the model's commits stay local, our `publish` job keeps the rule that the model never holds a write credential. If the action needs a write token to start, it breaks that rule (the docstring of `worker.py`), and the issue-run part cannot be adopted. This decides the whole record; step 0 answers it.

**Self-hosted runners.** Recalled: the docs say the action runs on self-hosted runners and needs Bun and the CLI installed there (the action installs them). The ESI pool is ephemeral, egress-restricted containers (ours: agent_job.yml): the allowlist must admit what the action downloads (not confirmed). The read-only database role of `agent_job db-env` is a step before the model and an environment for its shell; the action would inherit the job environment, so it should work if the action does not scrub the environment (**not confirmed**).

**Workflow files.** Recalled: the Claude GitHub App has no `workflows` permission, so it cannot change `.github/workflows/*`. **Not confirmed.** Either way our `lead.patch` path stays: our rule is that a workflow change is the Lead's to apply, whatever the tool can do.

**Our subscription token.** Recalled: `claude_code_oauth_token` is an input and uses a Claude subscription. The docs recommend an API key (`anthropic_api_key`) for shared or team use; why is **not confirmed**. For spend: today every run draws on the one subscription the desktop sessions share, capped by `AGENT_JOB_MAX_RUNNING`. An API key is billed per token with no shared ceiling, so the cap of runs becomes the only brake and the monthly figure is not known in advance. The project lead decides money (CLAUDE.md, discipline 8); this record asks for no switch. Using the action with the OAuth token keeps today's spend model.

**Outputs.** Recalled: `execution_file` (the path to the CLI's output), `branch_name`, `github_token`, `session_id`, and `structured_output` when a JSON schema is passed. A pull request number is **not confirmed**. We need the head sha and the commits, which our own `pack` step makes from git anyway.

**Concurrency and a cap.** `concurrency` limits one group to one running run (plus one pending); it does not allow N. Our cap of three is a poll loop in the job `wait` over the runs of one workflow (ours: agent_job.yml). Kept as is, or as a counter in a pre-job in front of the action. The action brings no cap (recalled). One group per issue or pull request is a GitHub `concurrency` group, as now.

## Target design

**What stays.** `publish` and its checks (protected paths, secrets in the diff, author, merge commits, fast-forward); `review_decision.py`; `failure_class.py` and its `cause/*` labels; the dependency gate (`wait`, `release`); the round counter; the admission checks; the database proof; `lead.patch`.

**What goes, on the best case (the action can be held to read-only):**

- `agent_job_trigger.yml`: the issue-labelled dispatch and the review-requested dispatch (about 60 of its 192 lines). Estimate.
- `agent_job.yml`: the `claude -p` step and its setup (about 40 of 334 lines). Estimate.
- `worker.py`: `prompt` and `claude-args` assembly (about 150 of 1,451 lines). Estimate.
- `reviewer.yml`: the `review` job's model step (about 60 of 301 lines). Estimate.
- Together about 310 lines of about 2,660 in the listed files, 12 per cent. **This is an estimate and a small one, since what carries the weight of the machine (admission, publish checks, revision brief, taxonomy, policy) has no replacement.**

**Labels.** The label `agent:work` can become the action's `label_trigger` (no label removed, one input). `agent:revise` and `revision/1..3` exist because the relay counts rounds; if the action's review-comment run replaces the revision dispatch, these four go. Estimate: 4 of the 6 machine labels at most, and only if the round limit moves to a counter in `publish` or is dropped by the project lead. `state/waiting-human` stays (`review_decision.py` reads it).

**Why the manual routing happened.** The seven manual `agent:revise` additions on 2026-12-08 are a defect of our relay's conditions, not a gap the action fills. The action does not carry our trust rules (trusted reviewers, round cap, red-check classification). Fix the relay by its own tests whatever this record decides.

**Order of the migration**, one pull request per step, each reversible by reverting it:

0. **Check the sources.** Read `action.yml` and the three doc pages at a pinned commit; replace each **recalled** with a quotation and a path. No code. Stop here if the write-credential answer is "the action needs a write token".
1. **Proof of concept, not production.** A workflow on a scratch branch (proposed to the Lead under `$OUT/proposed`, since workflows are protected) that runs the action on one issue with `permissions: contents: read`, the OAuth token, `settings` carrying the Stop hook and the deny rules, on the `esi-db` pool. It passes if: the hook blocks a stop, a denied tool is refused, the model's process has no write token, the commits stay local and the existing `pack` and `publish` take them. A pass opens step 2; a fail ends the migration and this record is superseded.
2. **The `work` step** of `agent_job.yml` runs the action in place of `claude -p`. `publish` unchanged. Revert is one file.
3. **The `review` job** of `reviewer.yml` runs the action read-only. `decide` unchanged.
4. **The issue-labelled dispatch** moves to `label_trigger`; the `dispatch` job of the relay is deleted.
5. **The revision dispatch** is judged on the evidence of steps 2 to 4; only then are `agent:revise` and `revision/1..3` considered. It may be rejected.

## Risks and the security delta

- **The write credential (the largest).** Today `work` holds a read-only job token and the App key never reaches it. If the action cannot run read-only, adopting the issue-run part weakens this and is refused. The Claude GitHub App's own write access, if used, is a second identity with write access outside our App's push guard (`as_app.py`).
- **Protected paths.** Today `publish` refuses a commit that touches them. If the action pushed itself, the check would be skipped. So the action never pushes in our design; `publish` still does.
- **Secrets in the diff.** `publish` refuses a diff that holds the OAuth token. Kept. The action's own comment output is a new place a secret can reach; not confirmed whether it redacts.
- **The bot identity.** Our commits are `pgdt-agents[bot]`, which `main_audit.py` expects, and the App's push starts the required checks (a `GITHUB_TOKEN` push starts none; ours: agent_job.yml). A commit by the Claude GitHub App has another identity and would break the audit and, with a job token, the checks. Not adoptable on the push side for that reason alone.
- **The validation firewall.** Discipline 1 binds the model whatever runs it. The action adds no data path. The proof of concept must show that the database environment of `db-env` reaches the model and nothing else does. The action's trigger by comment widens who can start a run (any commenter with write access, recalled); our admission restricts it to the project lead's label. Any adoption keeps our admission as a gate.
- **A third-party dependency.** The action is pinned by commit like our other actions; its updates are a reviewed change. It runs code with the model's job.
- **Spend.** See the token answer; unchanged under the OAuth token.

## Recommendation

**Adopt in part, and only after step 0 and the proof of concept pass.** Buy the model step (the `claude -p` invocation and the read-only review step) and, if the proof shows the action can be held read-only, the issue label trigger. Keep everything that carries our trust and policy: `publish`, admission, `review_decision.py`, `failure_class.py`, the dependency gate, `lead.patch`.

The reason: the action is a good replacement for how the model is started and fed, and a bad one for who may start it, what may leave the job and what counts as approval. Those are the parts that took the work, and they are the parts a purchase does not carry. The saving is small, an estimate of 12 per cent of the lines. The gain is mostly fewer homegrown parts that start the model, and the interactive `@claude` for the project lead. Do not adopt if the action must hold a write credential, or if hooks and deny rules in `settings` are not honoured (#617 and #621 would be lost).

Not recommended: replacing the revision loop wholesale. The manual routing of 2026-12-08 is a relay defect and gets its own fix.

## Mainstream equivalent

This record is the equivalent: the official Claude action is the mainstream tool for Claude in GitHub (the architecture model already lists it as `assess`, decision 0059). The part we keep is policy as code on an untrusted model's output, for which no mainstream tool is known to the drafter.

## Consequences

- Nothing changes with this record: no workflow, label or code.
- If accepted, step 0 is the first pull request and its record of sources replaces every **recalled** here, by a new record that amends this one (the rule of this folder).
- Rejected ideas: `docs/REJECTED.md` records none on this subject.

## Evidence

- Issue #632; the project lead's standing order of 2026-12-08 (build or buy, buy first); decision 0059.
- `.github/workflows/agent_job_trigger.yml`, `.github/workflows/agent_job.yml`, `.github/workflows/reviewer.yml`, `orchestration/agent_job/worker.py`, `orchestration/agent_job/failure_class.py`, `governance/review_decision.py` on main.
- The action's `action.yml` and docs pages: **not read in this run.**
