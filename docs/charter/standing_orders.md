# Standing orders

Rulings by the project lead that a role acts on more than once (charter §8, *Standing
orders*). The Lead writes each one from the project lead's own turn in the Lead session and
names its date. This file is the Lead's path (`governance/policies/roles.yaml`); a change to
it merges on the reviewer's approving verdict like any other pull request (SO-11), and the
Lead lists each such merge in its hourly report. A role acts on an order here only after the
check in charter §9, *Standing authority*.

Each order names the role or roles it binds, its date, and its conditions. An order is
withdrawn by deleting it, on the project lead's word like any other change.

**What stays with the project lead** (project lead, 2026-11-22, in the Lead session;
charter §3, decisions 0024 §2 and 0047). Only these:

- a database write that deletes data, overwrites an estimate value or widens access to
  ground truth (SO-11);
- a change the contracts job refuses by machine: a widened C17 reachable set, or a change
  to the code of class `firewall_widening` (SO-7 C). The required check stays red, so only
  the project lead's merge, a bypass of the ruleset, lands it;
- the approver logins in `governance/policies/merge_gate.yaml` (`reviewer_login`,
  `project_lead_login`, `approval_0024`) and the repository rulesets;
- the one-way doors of SO-7 D.

The reviewer approves everything else: claims (a published figure, `docs/key_numbers.json`,
the golden baseline), the hold-out contract and every other `firewall_widening` document,
decision records, class `authority`, the charter and this file. `.github/CODEOWNERS` names
the project lead only for the files listed as `code_owner_review` in `governance/policies/roles.yaml` (the list `.github/CODEOWNERS` is generated from) (decision 0048); the charter and this file get a post-merge alert instead.

## SO-1 · Data engineer · collecting public files

Project lead, 2026-10-27 and 2026-11-02; paraphrased.

Any public file that the project lead could download by hand, the data engineer may
download automatically, without asking first, whatever its source. The conditions:

- the source's catalogue row, with its terms recorded, comes before the download;
- a rate limit, a user agent that identifies the project, and one request at a time
  against any one site, never in parallel;
- `robots.txt` is obeyed; a path it disallows is not collected under this order.

The order never covers creating an account, signing in to a portal, entering personal
data, or running a downloaded executable.

## SO-3 · every role · hourly heartbeat around the clock

Project lead, 2026-10-30, in the Lead session; paraphrased: agree to hourly heartbeats
around the clock (option A) while the event dispatcher is built.

Each role session may keep one recurring heartbeat that fires once an hour, at any
minute, at any time of day. The conditions:

- on each wake it reads its own queue first (GitHub items that name the role, its inbox
  files, the locks) and, if the queue is empty, ends in one line;
- the heartbeat only resumes work the role already owns or was handed; it grants no
  new authority, and a DB slot still needs the Operator;
- it is re-armed when it expires, and it stops when the project lead says so or when
  the dispatcher replaces it.

## SO-5 · every role · using public data: one rule for every source and every year

Project lead, 2026-10-30 and 2026-11-02; paraphrased.

Any public file collected under SO-1 may be loaded, shown, served and redistributed. One
rule covers every utility and every year; no area or year is a special case on the
platform, in the front end, in the API or in any document. A difference in coverage is
shown as data, such as dates and counts, never as a rule. Each source's terms stay
recorded in its catalogue row, and licences stay the project lead's (decision 0027).
Nobody contacts a utility.

Loading goes through the usual path: the source's declaration and manifest pin, the
Validator's declaration for each (utility, fiscal year), a dry run, and the Operator's
write slot on the Lead's GO by hash.

What an engine reads is decided at the engine's input, not on the platform:

- the platform keeps every loaded year readable. The `held` kind in
  `validation.flow_truth_year` restricts only what an engine's input and the answer key
  admit;
- class R engines: outside the calibration area, measured flows and examiner statistics
  never enter (CLAUDE.md discipline 1, contract C17);
- classes S, F and W: the registered, frozen hold-out of decision 0036, through
  `docs/HOLDOUT_CONTRACT.md` and its checks, in addition to C17 and SO-7 part D. Until the
  contract's section 7 checks are built and green, no engine learns from measured flows or
  examiner statistics (decision 0036 point 5);
- one non-held `flow_truth_year` row admits a year to both the answer key and
  `public_data.flow_estimation_input`, so it needs the project lead's yes (SO-7 part D).
  Once a migration that separates the two merges by the project lead's own merge, that
  yes covers admission to an engine's input only. The Validator then chooses the answer
  key for each evaluation of a class R engine. For classes S, F and W, the answer key
  stays the registered, frozen hold-out.

## SO-7 · every role · the team merges its own framework; the project lead keeps a short list

Project lead, 2026-11-01, in the Lead session (typed turn at 20:16 JST, 11:16:25Z); paraphrased: every
agent may post to GitHub; merge for me whatever can be merged; draft an order that
lowers my load as far as possible, so that I do not become the bottleneck when the
project scales up.

### A. GitHub identity for every role

Project lead, 2026-11-19, in the Lead session; paraphrased: every role pushes its own
branches and opens its own pull requests, so that work no longer waits on the Lead to
relay it.

Every PGDT role session writes to GitHub itself through `governance/as_app.py` with the
`agents` identity: it pushes its own branches, opens and edits its own pull requests, and
posts its own verdicts and comments. It passes the key's path in `PGDT_APP_KEY`, read
from the one-line pointer file `PGDT_state/secrets/agents_app_key_path.txt`. It never
opens, reads, prints or copies the key, and it never writes the key's path into a note,
a memory file, a pull request, a comment or a message; it names the pointer file instead.
A role new to as_app runs `--whoami` first.

- A role pushes only its own branches. It never pushes to another role's branch, or to a
  pull request that carries a READY verdict, unless that pull request's author asks it
  to. The repository ruleset refuses any direct push to `main`.
- Plain `gh` and `git push` writes stay forbidden in every session: from this machine
  they go out under the project lead's own login.
- The `reviewer` identity stays with the Reviewer.

### C. Reserved `firewall_widening` documents

This part covers documents only: Markdown files under `docs/`. Code of the class, which
means `governance/firewall_scope.py`, its self-test and any other file that is not such a
document, stays with the project lead: the contracts job refuses it, so only their merge
lands it. The reason is that a checker cannot judge a change to itself: at the head it
would compute the head's own listing.

A `firewall_widening` document, `docs/HOLDOUT_CONTRACT.md` included, merges without the
project lead, as SO-11 says, on the reviewer's approving verdict with the Validator's READY
at its head (decision 0047), when the contracts job proves the following by machine
(`governance/guard_diff.py`, the
`guard diff against the base` step). It runs the **base branch's** checker on the base tree
and on the merged tree, and the job summary carries the result. For every engine class,
registered or planned:

- the reachable closure is equal;
- `ALLOW` and `ALLOW_FILES` are equal;
- the engine list and each engine's class are equal;
- the required inputs are equal;
- `FORBIDDEN` and `FORBIDDEN_FILES` are each no smaller.

A red step leaves the pull request to the project lead. The Lead lists each merge of such a
document in its hourly report, one line each, and the project lead may revert any of them
without a reason.

The following stay with the project lead:

- any change to a reachable set;
- anything that lets any engine learn from measured flows (decision 0036 point 5);
- any choice the project lead reserved by name.

### D. What stays with the project lead

Only these:

- what the top of this file keeps with the project lead: the database writes it names,
  the changes the contracts job refuses, the approver logins and the repository rulesets
  (R2 included);
- widening the validation or NDA firewall. On the code side that means a reachable set
  and the class's code, which the contracts job refuses (part C). On the database
  side it means `public_data.flow_estimation_input`, any kind or rule in
  `validation.flow_truth_year` or `validation.flow_truth_rule` that lets a year reach the
  estimating side, and any grant under `db/`. In the schema, one `flow_truth_year` row of
  any kind other than `held` both admits the year's answer-key members for scoring and
  lets the year's other devices into `flow_estimation_input`, so the two cannot be told
  apart. A `held` declaration under SO-5 therefore stays the Validator's; a declaration of
  any other kind is still written by the Validator, but only after the project lead's yes
  in the Lead session, because it changes what an engine reads;
- destructive or irreversible database operations (decision 0027 class 4) beyond what
  slots already permit;
- credentials, money, accounts, and host security settings (class 5);
- anything that leaves the project (class 6);
- a choice the project lead has reserved by name.

### E. Asks with a default lapse to the default

An ask outside part D that the Lead puts to the project lead in the Lead session, with
one stated default and its consequence, takes that default 72 hours after its line in
the Lead's go queue if the project lead has not answered. The default must be
reversible. The Lead records the lapse in the go queue and tells the project
lead in one line, and the project lead may reverse it. An ask inside part D never lapses.

### F. Scale

A role added later inherits parts A, C, D and E without a new order. A new reserved class
is the project lead's until `governance/policies/roles.yaml` names its approver.

## SO-8 · every role · merge on machine evidence; the Lead keeps a veto

Project lead, 2026-11-02, in the Lead session; paraphrased: draft an order that replaces
the Lead's approval of each pull request with the machine's readiness check, so that a
two-way door merges on evidence alone.

A pull request is ready to merge when GitHub allows its merge at its full head: the
ruleset's three required checks are green (`unit tests (no database)`, `contracts, golden,
imports (needs the database)` and the guard of the result, `guard diff`), and CODEOWNERS asks for no
code-owner review other than the project lead's on the files listed as `code_owner_review` in
`governance/policies/roles.yaml` (decision 0048). No role adds a per-pull-request approval on top of these. The one-way doors
are unchanged: the top of this file, SO-7 part D, and write slots on a GO by hash for
database writes.

The Lead keeps a veto. A `lead-hold` label on the pull request, or a line
`[lead] HOLD at head <full sha>` at its full head, means its author does not merge it. Only
the Lead removes it, with one line that says why: it takes the label off, or posts
`[lead] HOLD lifted at head <sha>` and the reason. A hold line binds the head it names, so
a new push ends it; the label stays until removed. The Lead holds a pull request when its
merge would cut across a direction, a priority or another role's work in flight. A hold is
not a review, and a pull request is never held to wait for the Lead's attention.

The Lead reports the week's merges to the project lead as part of the weekly mechanism
audit, together with the number of holds and their reasons.

## SO-10 · every role · lighter delivery

Project lead, 2026-11-22, in the Lead session; paraphrased: development is too heavy, because
a small feature waits too long between being asked for and being deployed; agree to A to D
as the Lead put them, and delegate workflow files to the agents. The target is a small
feature on 18443 within half a day of being asked for, and on 8443 the same day.

- **A. Staging deploys itself.** Every merge to `main` that changes the web build builds and
  deploys 18443 with no GO. The previous build is kept, and one command puts it back.
- **B. The Lead promotes to the member site.** The Lead promotes a build to 8443 after
  walking it on 18443, with one command and a rollback ready; a deploy of the image already
  walked on 18443 needs no GO. A GO by hash stays only for one-way doors: database writes,
  deletion, accounts and credentials, and publishing outside the project. The project lead
  walks whenever convenient, and what they find becomes a new issue.
- **C. One feature, one pull request.** The spec, copy, code and tests of a feature go in one
  pull request by its builder. The route the CI Reviewer reads gives each changed path's owner
  from `governance/policies/roles.yaml`; the author declares nothing, and no role's OK is
  waited for. The Validator lens runs where numbers or data paths change, as a practice on
  claims-class pull requests, recorded by its READY comment. Roles are not GitHub accounts,
  and CODEOWNERS names the project lead only for the files listed as `code_owner_review` (decision 0048).
- **D. A tool that only reads needs no GO.** A walk proxy or a status page is started by its
  role without one.
- **E. Workflow files belong to the agents.** `.github/workflows/` is owned by the Control
  Plane, has no reserved class, and the agents' App may push it. The project lead no longer
  reviews it. No order and no class of decision 0024 §2 covers workflow files.

Rules A, B and D bind from this order's merge. Rule C is a practice, not a check.

## SO-11 · every role · the author merges its own pull request

Project lead, 2026-11-22, in the Lead session; paraphrased: the agents approve and merge
their own pull requests, and the project lead takes no part.

The role that authored a pull request merges it itself, through `governance/as_app.py`
with the `agents` identity, when all four of the following hold at its full head:

1. the three required checks of the repository ruleset are green at that head:
   `unit tests (no database)`, `contracts, golden, imports (needs the database)` and
   `guard of the result (C17 diff against the base)`;
2. every code-owner review GitHub requires is present at that head. CODEOWNERS names the
   project lead only for the files listed as `code_owner_review` in `governance/policies/roles.yaml`
   (decision 0048);
3. it writes no database: it adds or changes no migration, grant or write path, and
   nothing it carries needs a write slot to take effect;
4. it changes no estimate value and no published figure.

A pull request that fails condition 3 only, with an additive or reversible write, merges
once the Lead has read the write and given a GO by hash for it; its author merges it, and
the write runs in a write slot. A write that deletes data, overwrites an estimate value or
widens access to ground truth stays the project lead's: they merge it, or approve it at its
full head for its author to merge.

A pull request that fails condition 4, or changes the golden baseline or the hold-out
contract, no longer needs the project lead. It merges on the reviewer's approving verdict at
its full head, with the Validator's READY at that head where the route asks for one (project
lead, 2026-11-22, in the Lead session; decision 0047). The Lead lists every merge that
touches `.github/CODEOWNERS`, `docs/key_numbers.json`, `artifacts/golden/`,
`docs/HOLDOUT_CONTRACT.md` or this file in its hourly report.
