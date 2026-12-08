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


def decide(*, head, reviewed, check_runs, changed_paths, codeowners_text, findings, labels, required=REQUIRED_CHECKS):
    """The decision. Pure. Returns {approve, head, reviewed, conditions: {name: bool}, reasons: [str]}."""
    reasons = []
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
        if state != "success":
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
    approve = all(conditions.values()) and not any(r.startswith("the review was made") for r in reasons)
    return {"approve": approve, "head": head, "reviewed": reviewed, "conditions": conditions, "reasons": reasons}


def summary_line(pr, decision):
    """The one audit line of an approval, for the job summary."""
    c = decision["conditions"]
    parts = " ".join(f"{k}={'yes' if c[k] else 'no'}" for k in CONDITIONS)
    return f"auto-approved: pull request #{pr}, sha {decision['head']}, {parts}"


def comment_body(decision):
    """The one comment posted when the decision is not to approve."""
    lines = [f"Automatic review: not approved at `{decision['head']}`. The project lead or a person decides; label `{WAITING_LABEL}` is set.", ""]
    lines += [f"- {r}" for r in decision["reasons"]]
    return "\n".join(lines) + "\n"


def approval_body(pr, decision):
    return (f"Approved at `{decision['head']}` by policy (governance/review_decision.py): required checks success, no CODEOWNERS path, "
            f"no blocking finding, no `{WAITING_LABEL}`.\n\n<!-- {MARKER} pr={pr} sha={decision['head']} -->")


def _load(path):
    return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))


def _load_or_none(path):
    """Findings the model wrote: a missing or unparsable file is None, which blocks."""
    try:
        return _load(path)
    except (OSError, ValueError):
        return None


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
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--pr", required=True)
    ap.add_argument("--head", required=True, help="the pull request's head sha now")
    ap.add_argument("--reviewed", required=True, help="the sha the review was made at")
    ap.add_argument("--checks", required=True, help="JSON: the head's check runs ({name, status, conclusion, started_at})")
    ap.add_argument("--files", required=True, help="JSON: the changed paths (a list of strings; renames list both paths)")
    ap.add_argument("--codeowners", required=True)
    ap.add_argument("--findings", required=True, help="JSON the review wrote, with a `blocking` list")
    ap.add_argument("--labels", required=True, help="JSON: the pull request's label names")
    ap.add_argument("--out", required=True)
    ap.add_argument("--comment", help="write the refusal comment here when not approving")
    ap.add_argument("--summary", help="append the audit line here (the job summary) when approving")
    ap.add_argument("--approval", help="write the approval's body here when approving")
    a = ap.parse_args(argv)
    runs = _load(a.checks)
    d = decide(head=a.head, reviewed=a.reviewed, check_runs=runs if isinstance(runs, list) else [],
               changed_paths=[p for p in _load(a.files) if isinstance(p, str)],
               codeowners_text=pathlib.Path(a.codeowners).read_text(encoding="utf-8"),
               findings=_load_or_none(a.findings), labels=_load(a.labels))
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
        print(body)
        if a.comment:
            pathlib.Path(a.comment).write_text(body, encoding="utf-8")
    return 0
