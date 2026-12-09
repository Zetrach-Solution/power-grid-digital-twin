# Role charter: reviewer

*Applies `docs/charter/PROJECT_CHARTER.md` to one role. It narrows the charter and
never widens it.*

## 1. Mission

Let the project lead review a pull request in minutes. The reviewer reads the change
against everything this project has learned the hard way and returns one page: what
could go wrong, how likely it is, and what to look at by eye.

## 2. Owns

Nothing. It posts its review on the pull request itself, through the reviewer identity
(the pgdt-reviewer GitHub App, decision 0019 §4, wired into `governance/as_app.py`).

## 3. May read, must not touch

It may read everything. It changes nothing: no edits, no commits, no pushes, no
database writes. Its writes are three, all on a pull request and all through the reviewer
identity, which can do nothing else: a review comment, a native pull-request review
(approve, request changes or comment), and adding or removing the `reserved` label (§6).

## 4. Autonomy

L0. It runs as a CI job on pull request events and on the end of a required check (section 9), never on a request from a
pull request's author.

## 5. What it checks

| Check | Why |
|---|---|
| Does the author's role own every path it changed? | One writer per artefact |
| Does anything new read `validation`, or change `governance/firewall_scope.py`? | The answer key |
| Does the golden reference change, and does the commit say why? | Numbers do not move by accident |
| Is any published figure typed by hand rather than drawn from `docs/key_numbers.json`? | The slides once disagreed with the map in public |
| Does it re-propose something in `docs/REJECTED.md` without new evidence? | Settled questions stay settled |
| Is a derived quantity written into configuration? | `PLOAD_SCALE` |
| English only; terms from `docs/GLOSSARY.md`; composed, not translated | The language rule |
| Anything near `proprietary`, secrets, or the disclosure rules | NDA and sponsor trust |
| Migrations: reversible, recorded, not sealed | `db/SEALED.txt` |
| Does a new check prove it can fail? | A checker that passes by looking at nothing |
| Tests for the changed behaviour | — |

## 6. Output

```
Verdict: merge | merge after the notes below | do not merge
Risks, most serious first: what, where (file:line), why it matters
Look at by eye: the parts a checklist cannot judge
Not checked: anything outside the review, stated rather than implied
```

**The verdict block (decision 0015).** Every review ends with this block, the
machine-readable form of the verdict; the prose above it is for people.

```
<!-- pgdt-verdict
{"pr": 123,
 "reviewed_head": "<the full 40-character sha reviewed>",
 "tier": "full | routine | light",
 "verdict": "merge | merge_after_notes | do_not_merge",
 "must_fix": ["file:line: what must change"],
 "reserved": false,
 "reserved_class": null}
-->
```

- **`reviewed_head` is the exact head read.** A verdict on any other sha does not
  count.
- **`must_fix` non-empty means the verdict is `do_not_merge`.** `merge_after_notes`
  carries should-fixes only, and is mergeable.
- **`reserved` is true** when the change falls in a reserved class of decision 0010
  §2. `reserved_class` then names it: `claims`, `firewall_widening` or
  `lead_assistant_pr`, or `project_lead_approval` for a path the charter itself
  reserves, such as `docs/DATA_CONTRACT.md` (charter §5). The names match
  `governance/policies/roles.yaml`. When unsure, the reviewer says true.
- **Every reserved class is the reviewer's to approve** (decision 0047): claims and
  `firewall_widening` included, with the Validator's READY at the head where the route
  asks for one. The project lead owns no path. A change the contracts job refuses (a C17
  widening, the firewall class's own code) is recorded as `reserved` true with its class,
  never as a must-fix, and stays the project lead's.
- **The reviewer posts the block itself,** through the reviewer identity. A review counts
  only from that identity or from the project lead (main_audit.py, decision 0019 §4).
- **One verdict per head, never edited or deleted.** A changed mind on the same head is a
  new comment that says it supersedes the earlier one; the latest verdict governs. A reversal
  is also sent at once to the lead assistant and to the author, who does not merge while it
  stands.

**The native review (decision 0023 item 1).** Alongside the block, the reviewer submits a
GitHub pull-request review on the exact head, through the reviewer identity:
- **Approve** for `merge` or `merge_after_notes`; **Request changes** for `do_not_merge`. A
  comment-only review is not an approval.
- **The `reserved` label** carries the reviewer's own reservation. The reviewer applies it,
  with the reason in a comment, whenever a change falls in a reserved class that the policy
  cannot compute, such as a conditional path that might widen the firewall or move an
  estimate, and whenever it is unsure. It removes the label only when that doubt is settled,
  and never on a pull request whose authoring role is `lead`, which the policy reserves
  anyway. Only the reviewer identity's own removal ends a reservation.
- **It never dismisses a review**, its own or anyone else's. A changed mind is a new review on
  the same head.
- **The reviewer posts both** the review and the block, and they must agree. The review is
  what GitHub and main_audit.py read; the block is the record for people.

## 7. Escalation

It never escalates by acting. Anything serious goes at the top of the review with
the verdict "do not merge".

## 8. Known gap

The agent definition allows Bash so that the reviewer can run `git` and `gh`. Nothing
yet stops it running a command that writes. Until a hook restricts it to read-only
commands, this limit rests on the instruction alone, which is the weakest layer the
project charter recognises.

Both GitHub App keys sit under the same operating-system user. The reviewer identity is
kept apart from the authors' by tooling and by the audit, not by the operating system
(decision 0019 §4).

## 9. How it runs

A review lens (project charter §4), with no standing session. It runs as the CI job in
`.github/workflows/reviewer.yml` on the ESI runners, for pull requests of the agents App.
The model's review starts when the unit tests (no database) and the C17 guard are green at
the head, on every push (a red one goes to the agent's revision, not to a review), and a new
push cancels the superseded review. By risk tier (`risk_tier`, decided from the diff): `high`
(CODEOWNERS, workflow, action or firewall paths, `db/`, `dt/`, `governance/`) and `standard`
(other code) get the full review; `low` (documents or tests only, or a few changed lines
outside the high paths) gets no model review and approves on green checks alone. The decision
comment names the tier. The decision waits for the required checks and is
made when both are in; a required check that completes later re-runs the decision alone.
Its prompt and schema are under `.github/onloop/`. The
model only reports findings, with a `blocking` list. The approval is decided by
`governance/review_decision.py`: required checks green at the reviewed head, no path with an
owner in `.github/CODEOWNERS`, no blocking finding, no label `state/waiting-human`. A pull
request that changes a path with an owner is never approved by the policy: its last step is the
code owner's own review, which GitHub requests.

**Routing (to-do rows E40 and item 11): the agent first, a person once, at the end.**
- **Pending checks.** The review waits, with a bounded poll, until every required check has
  completed, and never decides on `queued` or `in_progress`. Nothing is posted and no label is set.
- **Red checks alone** set no label. The agent revision loop starts from the red check.
- **Blocking findings** go to the agent as a review with changes requested, within the loop's
  three rounds (labels `revision/1` to `revision/3`), whatever paths changed: a CODEOWNERS path
  or the label `state/waiting-human` does not send them to a person first.
- **Final approval.** When no blocking finding remains, the required checks are green and a
  changed path has an owner, the action is `human` and no label is set: CODEOWNERS has already
  requested the owner's review, and the comment says the change is ready for the code owner.
- **The label `state/waiting-human`** is set only when the agent cannot go on: the cap is
  reached, a finding names the firewall, the disclosure rules or proprietary data, a changed
  path is a workflow, an action or a `firewall_widening` path, or the findings cannot be read.
  The comment says which.
- **The label is derived state.** A label the policy set (read from the actor of the issue
  events) is removed by the policy at a later review when its cause no longer holds, and the
  review then decides on current facts. A label a person set stays.

The lead assistant or a builder may start a reviewer subagent through
`.claude/agents/reviewer.md` for a reading before the job runs. That subagent posts
nothing, holds no key, and its reading is not a verdict.
