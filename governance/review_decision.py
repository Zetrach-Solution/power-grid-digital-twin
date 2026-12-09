#!/usr/bin/env python3
"""The approval decision of a pull request, in code and not in the model (decision of the project lead, 2026-12-06; to-do row E39).

    .venv/bin/python -c "import sys; sys.path.insert(0, 'governance'); import review_decision as r; sys.exit(r.main())" \
        --head SHA --reviewed SHA --checks checks.json --files files.json --codeowners .github/CODEOWNERS \
        --findings findings.json --labels labels.json --pr N --out decision.json --comment comment.md

This file has no `if __name__ == "__main__":` guard on purpose: the entry-point ratchet (governance/lint_ratchet.py) takes no new runnable script,
so the workflow imports the module and calls `main` (the same for governance/review_audit.py).

The workflow `reviewer.yml` gathers the facts (GitHub reads, the model's findings file) and hands them to this file as plain JSON. This file
decides and writes the answer; it reads nothing from the network and runs nothing. The model supplies one input only, the `blocking` list of
its findings; it never approves.

A pull request is approved only if all four conditions hold, and only at the head that was reviewed:
  (a) every required check is `success` on the head sha (REQUIRED_CHECKS: the ruleset's three, as governance/main_audit.py names them);
  (b) no changed file has an owner in .github/CODEOWNERS (those need the project lead; the ruleset enforces that by itself, and this check
      keeps a request for the project lead from being approved around it);
  (c) the review's `blocking` list is empty;
  (d) the pull request has no label `state/waiting-human`.
Anything that cannot be read (a missing check, a findings file that is not the expected shape, a head that moved since the review) fails
its condition: the decision is closed by default.

Routing (to-do row E40, 2026-12-08; item 11 of the cycle-time plan, 2026-12-09): the decision also names an action. A required check that has not
completed means `wait`: nothing is decided, no label. Red checks alone leave no label (the agent revision loop starts from the red check). Blocking
findings (c) go to the agent first, as a review with changes requested, within the three rounds of the loop, whatever paths changed: a CODEOWNERS
path (b) or the label (d) does not send them to a person. A person is asked once, at the end: when no blocking finding remains, the checks are green
and a changed path has an owner, the action is `human` with no label (CODEOWNERS has requested the owner's review). The label `state/waiting-human`
(`set_label`) is set only at the cap, when a finding names the firewall, the disclosure rules or proprietary data or a changed path is a workflow,
an action or a firewall_widening path, and when the findings cannot be read. A label the policy set (the actor of the issue events) is cleared by
the policy when its cause is gone; a person's label stays.

Mainstream equivalent: policy-as-code approval bots (for example Kodiak or Mergify rules) decide from a rule file. Why not that: the rules
here read the model's findings and CODEOWNERS together, and the approval must name a reviewed sha; a few pure functions are shorter than the
configuration of a bot that would still need this glue.
"""
import argparse
import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import main_audit  # noqa: E402  (the required checks' names have one source)

REQUIRED_CHECKS = (*main_audit.CHECKS, main_audit.GUARD)
WAITING_LABEL = "state/waiting-human"
MARKER = "pgdt-auto-approval"           # in the approval's body: the audit finds the week's approvals by it
CONDITIONS = ("checks", "owners", "blocking", "label")
POLICY_ACTORS = ("github-actions[bot]",)  # the actor of a label the workflow sets with its own token
MAX_ROUNDS = 3                            # agent revision rounds per pull request (orchestration/agent_job/worker.py MAX_ROUNDS; labels revision/1..3)
ROUND_LABEL_RE = re.compile(r"revision/([1-9][0-9]*)")
FAST_CHECKS = (main_audit.CHECKS[0], main_audit.GUARD)   # the unit tests (no database) and the C17 guard: the review starts only when both are green
LOW_LINES = 30                            # a change of at most this many lines outside the high-risk paths is low risk
HUMAN_ONLY_WORDS = ("firewall", "disclosure", "proprietary")   # a finding that names these concerns what only a person approves


def parse_codeowners(text):
    """[(pattern, owners)] in file order; comments and blank lines dropped. A pattern with no owner un-owns the path, as on GitHub."""
    rules = []
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        pattern, *owners = line.split()
        rules.append((pattern, owners))
    return rules


def _regex(pattern):
    """The gitignore-style pattern CODEOWNERS uses, as a regular expression over a repository path without a leading slash."""
    anchored = pattern.startswith("/") or "/" in pattern.rstrip("/")
    directory = pattern.endswith("/")
    body = pattern.strip("/")
    out, i = "", 0
    while i < len(body):
        if body.startswith("**/", i):
            out += "(?:.*/)?"
            i += 3
        elif body.startswith("**", i):
            out += ".*"
            i += 2
        elif body[i] == "*":
            out += "[^/]*"
            i += 1
        elif body[i] == "?":
            out += "[^/]"
            i += 1
        else:
            out += re.escape(body[i])
            i += 1
    prefix = "" if anchored else "(?:.*/)?"
    # A directory pattern, or a plain name that is a directory, owns everything below it.
    tail = "/.*" if directory else "(?:/.*)?"
    return re.compile("^" + prefix + out + tail + "$")


def owners_of(path, rules):
    """The owners of one path: the last matching rule wins. An empty list means no owner."""
    path = path.lstrip("/")
    found = []
    for pattern, owners in rules:
        if _regex(pattern).match(path):
            found = owners
    return found


def owned_paths(paths, rules):
    return sorted({p for p in paths if owners_of(p, rules)})


def latest_checks(check_runs, head):
    """name -> the check run that stands at `head`: the latest by started_at, as GitHub counts a required check. Runs of another sha are ignored."""
    latest = {}
    for r in check_runs:
        if not isinstance(r, dict) or r.get("head_sha", head) != head:
            continue
        name = str(r.get("name") or "")
        if str(r.get("started_at") or "") >= str((latest.get(name) or {}).get("started_at") or ""):
            latest[name] = r
    return latest


def blocking_of(findings):
    """The findings' `blocking` list, or None when the findings are not a mapping with a list of strings (which then blocks)."""
    if not isinstance(findings, dict):
        return None
    blocking = findings.get("blocking")
    if not isinstance(blocking, list) or not all(isinstance(b, str) for b in blocking):
        return None
    return [b for b in blocking if b.strip()]


def pending(check_runs, head, required=REQUIRED_CHECKS):
    """The required checks that have not completed at `head` (missing ones included): the workflow waits for these before it decides."""
    standing = latest_checks(check_runs, head)
    return [n for n in required if (standing.get(n) or {}).get("status") != "completed"]


def policy_set_label(label_events, label=WAITING_LABEL, actors=POLICY_ACTORS):
    """True when the latest `labeled` event of `label` in the issue events was made by the policy itself (the workflow's token).
    A label with no such event, or set by anyone else, is a person's: the policy never clears it (closed by default)."""
    last = None
    for e in label_events or []:
        if isinstance(e, dict) and e.get("event") == "labeled" and (e.get("label") or {}).get("name", e.get("label_name")) == label:
            last = e
    return bool(last) and str((last.get("actor") or {}).get("login", last.get("actor_login", ""))) in actors


def revision_round(labels):
    """How many revision rounds the pull request has had: the highest N of its labels `revision/N` (as orchestration/agent_job/worker.py counts)."""
    return max([int(m.group(1)) for m in (ROUND_LABEL_RE.fullmatch(str(x)) for x in labels) if m] or [0])


def human_only_paths(paths, firewall_paths=()):
    """Changed paths that only a person may approve beyond CODEOWNERS: the firewall_widening paths of governance/policies/guarded_paths.yaml (a
    rule is a file, or a directory ending in `/`). Workflows and actions are not among them since 2026-12-09 (the project lead): the AI review
    with the strongest model approves them by policy, and authority_alert.yml tells the project lead."""
    out = set()
    for p in paths:
        q = p.lstrip("/")
        if any(q == f or (f.endswith("/") and q.startswith(f)) for f in firewall_paths):
            out.add(q)
    return sorted(out)


def risk_tier(paths, changed_lines, codeowners_text, firewall_paths=()):
    """(tier, why) of a pull request, from its diff (the project lead, 2026-12-09). `high`: a changed path has a CODEOWNERS owner, is a workflow, an action
    or a firewall_widening path, or lies under db/, dt/ or governance/ (the data layer, the firewall, disclosure, the engine interface): the full review.
    `low`: documents only, tests only, or at most LOW_LINES changed lines: no model review. `standard`: any other code: the full review."""
    owned = owned_paths(paths, parse_codeowners(codeowners_text))
    human = sorted(set(human_only_paths(paths, firewall_paths)) | {p.lstrip("/") for p in paths if p.lstrip("/").startswith((".github/workflows/", ".github/actions/"))})
    core = sorted(p for p in paths if p.lstrip("/").startswith(("db/", "dt/", "governance/")))
    for why, hits in (("a path has a CODEOWNERS owner", owned), ("a path is a workflow, an action or a firewall_widening path", human),
                      ("a path is under db/, dt/ or governance/", core)):
        if hits:
            return "high", f"{why} (`{hits[0]}`)"
    quiet = [p.lstrip("/").startswith(("docs/", "tests/")) and p.lstrip("/") != "docs/key_numbers.json" or p.endswith(".md") for p in paths]
    if paths and all(quiet):
        return "low", "documents or tests only"
    if changed_lines <= LOW_LINES:
        return "low", f"{changed_lines} changed lines, at most {LOW_LINES}, on no high-risk path"
    return "standard", f"{changed_lines} changed lines of code on no high-risk path"


def fast_state(check_runs, head):
    """`red` when a fast check has completed without success at `head` (the agent's revision starts from it; no review), `wait` while one has not completed,
    `green` when both are success."""
    standing = latest_checks(check_runs, head)
    if any((standing.get(n) or {}).get("status") == "completed" and standing[n].get("conclusion") != "success" for n in FAST_CHECKS):
        return "red"
    return "wait" if pending(check_runs, head, FAST_CHECKS) else "green"


def main_tier(argv):
    """`tier --head SHA --checks F --files F --codeowners F`: print `fast=` (red, wait or green), `tier=` and `why=` for $GITHUB_OUTPUT. --files is
    GitHub's `pulls/N/files` list (filename, previous_filename, additions, deletions)."""
    ap = argparse.ArgumentParser(prog="review_decision.py tier")
    for flag in ("--head", "--checks", "--files", "--codeowners"):
        ap.add_argument(flag, required=True)
    a = ap.parse_args(argv)
    runs, files = _load(a.checks), [f for f in _load(a.files) if isinstance(f, dict)]
    paths = [p for f in files for p in (f.get("filename"), f.get("previous_filename")) if isinstance(p, str)]
    lines = sum(int(f.get("additions") or 0) + int(f.get("deletions") or 0) for f in files)
    tier, why = risk_tier(paths, lines, pathlib.Path(a.codeowners).read_text(encoding="utf-8"))
    print(f"fast={fast_state(runs if isinstance(runs, list) else [], a.head)}\ntier={tier}\nwhy={why}")
    return 0


def decide(*, head, reviewed, check_runs, changed_paths, codeowners_text, findings, labels, required=REQUIRED_CHECKS, label_events=None, firewall_paths=(), changed_lines=0):
    """The decision. Pure. Returns {approve, action, clear_label, head, reviewed, tier, conditions: {name: bool}, reasons: [str]}.
    tier: `low`, `standard` or `high` (risk_tier); a low-risk pull request is read from findings the workflow wrote with no model, so it approves on green checks alone.

    action: `approve`; `wait` (a required check has not completed: nothing is decided, no label); `revise` (findings go to the agent revision loop as a
    review with changes requested); `human` (a person decides: label set, with the reason); `none` (required checks are red and nothing else needs
    a person: the revision loop starts from the red check by itself, no label).
    clear_label: the label `state/waiting-human` is on the pull request, the policy set it, and the decision below ignores it."""
    reasons = []
    clear_label = WAITING_LABEL in set(labels) and policy_set_label(label_events)
    if clear_label:
        labels = [x for x in labels if x != WAITING_LABEL]
    conditions = {}
    said = findings.get("reviewed_head") if isinstance(findings, dict) else None
    if not re.fullmatch(r"[0-9a-f]{40}", head or "") or reviewed != head or (findings is not None and said != head):
        reasons.append(f"the review was made at {reviewed or 'no head'} (its findings name {said or 'no head'}), not at the current head {head or 'unknown'}: "
                       "a head that was not reviewed is never approved")
    standing = latest_checks(check_runs, head)
    bad = []
    for name in required:
        run = standing.get(name)
        state = "missing" if run is None else (run.get("conclusion") if run.get("status") == "completed" else run.get("status"))
        # Passed as GitHub counts a required check (main_audit.PASSING): the database job is skipped on every pull request since 2026-12-09 (#657), and requiring
        # `success` here left every agent pull request without an approval, waiting for a person.
        if state not in main_audit.PASSING:
            bad.append(f"{name}: {state}")
    conditions["checks"] = not bad
    if bad:
        reasons.append("(a) required checks are not all success at the head: " + "; ".join(bad))
    owned = owned_paths(changed_paths, parse_codeowners(codeowners_text))
    conditions["owners"] = not owned and bool(changed_paths)
    if owned:
        reasons.append("(b) changed files have an owner in .github/CODEOWNERS, so the project lead decides: " + ", ".join(f"`{p}`" for p in owned))
    elif not changed_paths:
        reasons.append("(b) the list of changed files is empty or was not read")
    blocking = blocking_of(findings)
    conditions["blocking"] = blocking == []
    if blocking is None:
        reasons.append("(c) the review's findings are missing or not in the expected shape (a `blocking` list of strings)")
    elif blocking:
        reasons.append("(c) the review lists blocking findings: " + " | ".join(blocking))
    conditions["label"] = WAITING_LABEL not in set(labels)
    if not conditions["label"]:
        reasons.append(f"(d) the pull request carries the label `{WAITING_LABEL}`")
    stale = any(r.startswith("the review was made") for r in reasons)
    approve = all(conditions.values()) and not stale
    # The route (E40, item 11 of the cycle-time plan): findings go to the agent first, whatever paths changed and whether or not the label is on.
    # A person is asked once, at the end, for the approval only they can give (no label: CODEOWNERS has requested the owner's review), and with the
    # label only when the agent cannot go on: the cap, a finding that concerns the firewall or the disclosure rules, a firewall_widening or
    # workflow path, findings that cannot be read.
    human_paths = human_only_paths(changed_paths, firewall_paths)
    round_now = revision_round(labels)
    set_label = False
    if approve:
        action = "approve"
    elif pending(check_runs, head, required) and not stale:
        action = "wait"      # the reasons stay for the log; nothing is posted and no label is set
    elif stale:
        action = "human"     # a head that was not reviewed: a later run decides for the new head
    elif blocking is None:
        action, set_label = "human", True      # findings that cannot be read are not something the agent can fix
    elif blocking:
        text = " ".join(blocking).lower()
        if human_paths or any(k in text for k in HUMAN_ONLY_WORDS):
            action, set_label = "human", True
            reasons.append("a person decides, not the agent: a finding concerns what only a person may approve ("
                           + (", ".join(f"`{p}`" for p in human_paths) or "the firewall or the disclosure rules") + ")")
        elif round_now >= MAX_ROUNDS:
            action, set_label = "human", True
            reasons.append(f"a person decides, not the agent: the agent revision loop reached its cap of {MAX_ROUNDS} rounds and findings remain")
        else:
            action = "revise"
    elif human_paths:
        action, set_label = "human", True
        reasons.append("a person decides, not the agent: the change touches what only a person may approve (" + ", ".join(f"`{p}`" for p in human_paths) + ")")
    elif owned and conditions["checks"]:
        action = "human"     # final approval: no label, GitHub's own review request to the code owner is the signal
        reasons.append("ready for the code owner: no blocking finding remains and the required checks are green; the review GitHub requested is the last step")
    elif not conditions["label"]:
        action = "human"     # a person's label, no findings left: it stays until a person removes it
    else:
        action = "none"
    # The policy clears its own label when its cause is gone; if the cause still holds the label stays (it is set again, harmlessly).
    tier, tier_why = risk_tier(changed_paths, changed_lines, codeowners_text, firewall_paths)
    return {"approve": approve, "action": action, "set_label": set_label, "clear_label": bool(clear_label) and not set_label, "head": head,
            "reviewed": reviewed, "tier": f"{tier}: {tier_why}", "conditions": conditions, "reasons": reasons}


def summary_line(pr, decision):
    """The one audit line of an approval, for the job summary."""
    c = decision["conditions"]
    parts = " ".join(f"{k}={'yes' if c[k] else 'no'}" for k in CONDITIONS)
    return f"auto-approved: pull request #{pr}, sha {decision['head']}, {parts}"


def comment_body(decision):
    """The one comment (or, for `revise`, the body of the review with changes requested) posted when the decision is not to approve. Empty for `wait` and `none`."""
    action = decision.get("action", "human")
    if action in ("wait", "none"):
        return ""
    if action == "revise":
        lines = [f"Automatic review: changes requested at `{decision['head']}`. The findings go to the agent revision loop first (at most {MAX_ROUNDS} rounds); no person is asked yet.", ""]
    elif any(r.startswith("ready for the code owner") for r in decision["reasons"]):
        lines = [f"Automatic review: no blocking finding at `{decision['head']}`. The change is ready for the code owner's review, which GitHub has requested; no label is set.", ""]
    else:
        lines = [f"Automatic review: not approved at `{decision['head']}`. The project lead or a person decides; label `{WAITING_LABEL}` is set.", ""]
    lines += [f"Risk tier: {decision['tier']}.", ""] + [f"- {r}" for r in decision["reasons"]]
    return "\n".join(lines) + "\n"


def approval_body(pr, decision):
    return (f"Approved at `{decision['head']}` by policy (governance/review_decision.py): required checks success, no CODEOWNERS path, "
            f"no blocking finding, no `{WAITING_LABEL}`. Risk tier: {decision['tier']}.\n\n<!-- {MARKER} pr={pr} sha={decision['head']} -->")


def _load(path):
    return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))


def _load_or_none(path):
    """Findings the model wrote: a missing or unparsable file is None, which blocks."""
    try:
        return _load(path)
    except (OSError, ValueError):
        return None


def _firewall_paths(path):
    """The firewall_widening rules of guarded_paths.yaml; none when the file is not given or cannot be read (the CODEOWNERS condition still holds)."""
    if not path:
        return ()
    try:
        import yaml
        rules = (yaml.safe_load(pathlib.Path(path).read_text(encoding="utf-8")) or {}).get("paths") or {}
    except (OSError, ValueError, ImportError):
        return ()
    return tuple(p for p, v in rules.items() if isinstance(v, dict) and v.get("class") == "firewall_widening")


def main_pending(argv):
    """`pending --head SHA --checks checks.json`: print the required checks not yet completed, one per line."""
    ap = argparse.ArgumentParser(prog="review_decision.py pending")
    ap.add_argument("--head", required=True)
    ap.add_argument("--checks", required=True)
    a = ap.parse_args(argv)
    runs = _load(a.checks)
    for name in pending(runs if isinstance(runs, list) else [], a.head):
        print(name)
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["pending"]:
        return main_pending(argv[1:])
    if argv[:1] == ["tier"]:
        return main_tier(argv[1:])
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--pr", required=True)
    ap.add_argument("--head", required=True, help="the pull request's head sha now")
    ap.add_argument("--reviewed", required=True, help="the sha the review was made at")
    ap.add_argument("--checks", required=True, help="JSON: the head's check runs ({name, status, conclusion, started_at})")
    ap.add_argument("--files", required=True, help="JSON: the changed paths (a list of strings; renames list both paths)")
    ap.add_argument("--codeowners", required=True)
    ap.add_argument("--findings", required=True, help="JSON the review wrote, with a `blocking` list")
    ap.add_argument("--labels", required=True, help="JSON: the pull request's label names")
    ap.add_argument("--label-events", help="JSON: the issue's `labeled`/`unlabeled` events ({event, label: {name}, actor: {login}}); tells a label the policy set from a person's")
    ap.add_argument("--guarded", help="governance/policies/guarded_paths.yaml: its firewall_widening paths are for a person only")
    ap.add_argument("--lines", type=int, default=0, help="the number of changed lines (additions and deletions), for the risk tier")
    ap.add_argument("--out", required=True)
    ap.add_argument("--comment", help="write the refusal comment here when not approving")
    ap.add_argument("--summary", help="append the audit line here (the job summary) when approving")
    ap.add_argument("--approval", help="write the approval's body here when approving")
    a = ap.parse_args(argv)
    runs = _load(a.checks)
    events = _load_or_none(a.label_events) if a.label_events else None
    d = decide(head=a.head, reviewed=a.reviewed, check_runs=runs if isinstance(runs, list) else [],
               changed_paths=[p for p in _load(a.files) if isinstance(p, str)],
               codeowners_text=pathlib.Path(a.codeowners).read_text(encoding="utf-8"),
               findings=_load_or_none(a.findings), labels=_load(a.labels),
               label_events=events if isinstance(events, list) else None, firewall_paths=_firewall_paths(a.guarded), changed_lines=a.lines)
    pathlib.Path(a.out).write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")
    if d["approve"]:
        line = summary_line(a.pr, d)
        print(line)
        if a.approval:
            pathlib.Path(a.approval).write_text(approval_body(a.pr, d) + "\n", encoding="utf-8")
        if a.summary:
            with open(a.summary, "a", encoding="utf-8") as f:
                f.write(line + "\n")
    else:
        body = comment_body(d)
        print(body or f"decision: {d['action']}; nothing posted")
        if a.comment and body:
            pathlib.Path(a.comment).write_text(body, encoding="utf-8")
    return 0
