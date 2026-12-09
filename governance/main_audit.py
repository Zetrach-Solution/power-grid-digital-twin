#!/usr/bin/env python3
"""Every commit on main arrived as a merged pull request that met the ruleset, or as the project lead's own merge: the
detective control (decision 0015 §4), after the merge gate retired (decision 0046).

The repository ruleset refuses a direct push to main and asks for the required checks before a merge. It has one bypass
actor, the project lead. This audit does not prevent anything; it notices, after the fact, a merge the ruleset should
have refused and every merge that went around the required checks. It walks main's first-parent history after `since`
(default: `live_since` in governance/policies/merge_gate.yaml) and accepts a commit only if it is one of:

  - an agents merge: a merge commit of a pull request whose second parent is that pull request's head, merged by a
    genuine `Bot` actor with the agents App's login, where every required check reported a passing conclusion at that
    head before the merge. The required checks are the ruleset's: the two jobs of gates.yml and, for a merge from
    GUARD_REQUIRED_SINCE on, the guard of the result (guard_diff.yml);
  - the project lead's merge: the same shape, merged by the project lead's account. A required check that had not
    passed makes it a bypass. A bypass is the project lead's to make, so it is listed, never an alarm;
  - a queued merge: the first-parent commit is the merge group's commit, whose second parent is the pull request's head,
    merged by the merge queue's actor, where every required check passed at that commit (the merge group's head), not at
    the pull request's head. The project lead's bypass does not go through the queue;
  - a gate revert from before reverts went through pull requests: a commit authored by the agents App's git identity
    with a `Gate-Revert: #N <merge>` trailer, whose only parent is the merge it names and whose tree equals that
    merge's first parent's tree. A revert opened by .github/workflows/post_merge_verify.yml is an ordinary agents
    merge and needs no rule of its own.

Anything else is an alarm, naming the commit and why. The alarm is a failing run (exit 1); the scheduled workflow
.github/workflows/main_audit.yml makes it visible. It reads only: git history, pull requests and check runs.

    python governance/main_audit.py                   # from live_since
    python governance/main_audit.py --since <sha>     # from any commit (exclusive)
"""
import argparse
import importlib.util
import json
import pathlib
import re
import subprocess
import sys

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
_AS_APP_SPEC = importlib.util.spec_from_file_location("pgdt_as_app", ROOT / "governance" / "as_app.py")
_as_app = importlib.util.module_from_spec(_AS_APP_SPEC)
_AS_APP_SPEC.loader.exec_module(_as_app)
REPO = _as_app.full_name()                         # owner/name, written once in governance/as_app.py
CONFIG = "governance/policies/merge_gate.yaml"
EXCEPTIONS = "governance/policies/audit_exceptions.yaml"
CHECKS = ("unit tests (no database)", "contracts, golden, imports (needs the database)")
GUARD = "guard of the result (C17 diff against the base)"
GUARD_REQUIRED_SINCE = "2026-11-24T01:59:00Z"      # the project lead made the guard the ruleset's third required check at 10:59 JST on 2026-11-24
QUEUE_LOGIN = "github-merge-queue"                 # the merge queue's actor as GraphQL gives it (`github-merge-queue[bot]` in git); to be confirmed on the first queued merge
PASSING = {"success", "neutral", "skipped"}        # a job skipped by its `if` counts as passed for a required check
REVERT = re.compile(r"^Gate-Revert:\s*#(\d+)\s+([0-9a-f]{7,40})\s*$", re.M)
PR_QUERY = ("query($owner:String!,$name:String!,$pr:Int!){repository(owner:$owner,name:$name){pullRequest(number:$pr){"
            "headRefOid mergedAt mergedBy{login __typename}}}}")


def bot_bare_login(cfg):
    """The agents App's login as GraphQL gives it (`pgdt-agents`), from the git-identity form (`pgdt-agents[bot]`)."""
    b = (cfg or {}).get("bot_login") or ""
    return b[:-len("[bot]")] if b.endswith("[bot]") else b


def is_bot(actor, cfg):
    return bool(actor) and actor.get("type") == "Bot" and bool(bot_bare_login(cfg)) and actor.get("login") == bot_bare_login(cfg)


def is_queue(actor):
    """The merge queue's own actor. GitHub's documentation was not readable when this was written, so the login and type are the
    expected ones, not a confirmed fact: the Operator confirms them on the first queued merge (RUNBOOK.md, "The main audit")."""
    return bool(actor) and actor.get("type") == "Bot" and actor.get("login") == QUEUE_LOGIN


def is_lead(actor, cfg):
    who = (cfg or {}).get("project_lead_login")
    return bool(actor) and bool(who) and actor.get("type") == "User" and actor.get("login") == who


def required_checks(merged_at):
    """The ruleset's required checks for a merge at `merged_at`: the guard is the third one from GUARD_REQUIRED_SINCE on, and was not before it."""
    return CHECKS + (GUARD,) if str(merged_at or "") >= GUARD_REQUIRED_SINCE else CHECKS


def missing_checks(checks, required, merged_at):
    """The required checks that did not pass at the head before the merge, each with the reason. `checks` is
    [{"name", "conclusion", "completed_at"}]; the newest run of each name counts, as GitHub counts it."""
    newest = {}
    for c in checks or []:
        name = c.get("name")
        if name in required and str(c.get("completed_at") or "") >= str((newest.get(name) or {}).get("completed_at") or ""):
            newest[name] = c
    out = []
    for name in required:
        c = newest.get(name)
        if c is None:
            out.append(f"{name}: no run at the head")
        elif str(c.get("conclusion") or "").lower() not in PASSING:
            out.append(f"{name}: {c.get('conclusion') or 'not finished'}")
        elif merged_at and c.get("completed_at") and c["completed_at"] > merged_at:
            out.append(f"{name}: passed only after the merge")
    return out


def _revert_ok(commit, cfg, commit_of, tree_of):
    """(ok, why) for a single-parent commit carrying a Gate-Revert trailer."""
    m = REVERT.search(commit.get("message") or "")
    named = m.group(2)
    if commit.get("author") != (cfg or {}).get("bot_login"):
        return False, "a Gate-Revert trailer on a commit the agents App did not author"
    target = commit_of(named) if len(named) == 40 else None
    if commit["parents"] != [named] or target is None:
        return False, f"Gate-Revert names {named[:7]}, which is not this commit's only parent"
    if len(target["parents"]) != 2:
        return False, f"Gate-Revert names {named[:7]}, which is not a merge"
    t_revert, t_before = tree_of(commit["sha"]), tree_of(target["parents"][0])
    if t_revert is None or t_revert != t_before:
        return False, f"Gate-Revert names {named[:7]} but this commit's tree is not what main held before that merge"
    return True, f"a gate revert of #{m.group(1)}"


def classify(commit, pr, cfg, commit_of=None, tree_of=None):
    """(ok, why) for one first-parent commit. `pr` is None when GitHub knows no pull request merged as this commit, else
    {"number", "head", "merged_by" ({"login", "type"}), "merged_at", "checks"}. Pure given `commit_of(sha)` and
    `tree_of(sha)`."""
    parents = commit["parents"]
    if len(parents) == 1 and REVERT.search(commit.get("message") or ""):
        if commit_of is None or tree_of is None:
            return False, "a Gate-Revert commit, and no history to verify it against"
        return _revert_ok(commit, cfg, commit_of, tree_of)
    if len(parents) != 2:
        return False, "a commit pushed straight to main, not a merge"
    if pr is None:
        return False, "a merge commit with no pull request"
    if pr["head"] != parents[1]:
        return False, f"it merged {parents[1][:7]}, not the head of #{pr['number']} ({pr['head'][:7]})"
    if is_queue(pr.get("merged_by")):
        # GitHub merges the merge group's commit, which is main's commit; the queue tested that commit, not the pull request's head.
        missing = missing_checks(pr.get("merge_checks"), required_checks(pr.get("merged_at")), pr.get("merged_at"))
        if missing:
            return False, f"the merge queue merged #{pr['number']} without its required checks at the merge group's head: {'; '.join(missing)}"
        return True, f"a queued merge of #{pr['number']}"
    missing = missing_checks(pr.get("checks"), required_checks(pr.get("merged_at")), pr.get("merged_at"))
    if is_bot(pr.get("merged_by"), cfg):
        if missing:
            return False, f"the agents App merged #{pr['number']} without its required checks: {'; '.join(missing)}"
        return True, f"an agents merge of #{pr['number']}"
    if is_lead(pr.get("merged_by"), cfg):
        if missing:
            return True, f"the project lead's merge of #{pr['number']}, a bypass ({'; '.join(missing)})"
        return True, f"the project lead's merge of #{pr['number']}"
    return False, f"#{pr['number']} was merged by {(pr.get('merged_by') or {}).get('login')!r}, neither the agents App nor the project lead"


# -- reading git and GitHub ---------------------------------------------------------------------------------------------

def _run(argv):
    return subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace")


def _git(*args):
    return _run(["git", "-C", str(ROOT), *args])


def _fetch_main():
    p = _git("fetch", "-q", "origin", "main")
    if p.returncode:
        raise SystemExit(f"[main_audit] cannot fetch origin/main: {p.stderr.strip()[:200]}")


def load_config(ref="origin/main"):
    """merge_gate.yaml from origin/main, never this checkout's own copy: what judges main is never the change judged."""
    p = _git("show", f"{ref}:{CONFIG}")
    cfg = yaml.safe_load(p.stdout) if p.returncode == 0 else None
    if not isinstance(cfg, dict) or not cfg.get("bot_login") or not cfg.get("project_lead_login"):
        raise SystemExit(f"[main_audit] cannot read bot_login and project_lead_login from {CONFIG} at {ref}")
    return cfg


def load_exceptions(ref="origin/main"):
    """{full sha: entry} of the commits the Lead has explained, from origin/main. An entry without a 40-hex sha, a reason, a date and an approver is ignored, so a
    half-written entry explains nothing."""
    p = _git("show", f"{ref}:{EXCEPTIONS}")
    data = yaml.safe_load(p.stdout) if p.returncode == 0 else None
    out = {}
    for e in (data or {}).get("exceptions") or []:
        if isinstance(e, dict) and re.fullmatch(r"[0-9a-f]{40}", str(e.get("sha") or "")) and e.get("reason") and e.get("date") and e.get("approved_by"):
            out[e["sha"]] = e
    return out


def _parse(rec):
    sha, parents, an, ae, body = rec.strip("\n").split("\x1f", 4)
    return {"sha": sha, "parents": parents.split(), "author": an, "author_email": ae, "message": body}


def first_parent_commits(since):
    """[{sha, parents, author, author_email, message}] on main after `since`, oldest first."""
    p = _git("log", "--first-parent", "--reverse", f"{since}..origin/main", "--format=%H%x1f%P%x1f%an%x1f%ae%x1f%B%x1e")
    if p.returncode:
        raise SystemExit(f"[main_audit] git log failed: {p.stderr.strip()[:300]}")
    return [_parse(r) for r in p.stdout.split("\x1e") if r.strip()]


def commit_of(sha):
    p = _git("log", "-1", sha, "--format=%H%x1f%P%x1f%an%x1f%ae%x1f%B")
    return _parse(p.stdout) if p.returncode == 0 and p.stdout.strip() else None


def tree_of(sha):
    p = _git("rev-parse", "--verify", "-q", f"{sha}^{{tree}}")
    return p.stdout.strip() if p.returncode == 0 else None


def _gh_json(args):
    p = _run(["gh", *args])
    if p.returncode:
        raise SystemExit(f"[main_audit] gh {' '.join(args[:3])} failed: {p.stderr.strip()[:200]}")
    return json.loads(p.stdout)


def pull_request_of(sha):
    """The pull request merged as commit `sha`, with its merger and the check runs at its head; None if there is none."""
    prs = [x for x in _gh_json(["api", f"repos/{REPO}/commits/{sha}/pulls"]) if x.get("merge_commit_sha") == sha]
    if not prs:
        return None
    n = prs[0]["number"]
    owner, name = REPO.split("/")
    d = _gh_json(["api", "graphql", "-f", f"query={PR_QUERY}", "-F", f"owner={owner}", "-F", f"name={name}", "-F", f"pr={n}"])
    pr = d["data"]["repository"]["pullRequest"]
    by = pr.get("mergedBy") or {}
    runs = _gh_json(["api", f"repos/{REPO}/commits/{pr['headRefOid']}/check-runs?per_page=100"]).get("check_runs") or []
    checks = [{"name": r.get("name"), "conclusion": r.get("conclusion"), "completed_at": r.get("completed_at")} for r in runs]
    merge_checks = []
    if by.get("login") == QUEUE_LOGIN:                 # a queued merge: the checks that count are the merge group's, at the commit that became main's
        mruns = _gh_json(["api", f"repos/{REPO}/commits/{sha}/check-runs?per_page=100"]).get("check_runs") or []
        merge_checks = [{"name": r.get("name"), "conclusion": r.get("conclusion"), "completed_at": r.get("completed_at")} for r in mruns]
    return {"number": n, "head": pr["headRefOid"], "merged_at": pr.get("mergedAt"), "checks": checks, "merge_checks": merge_checks,
            "merged_by": {"login": by.get("login"), "type": by.get("__typename")}}


def main(argv=None):
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Every commit on main is a merge the ruleset allowed, or the project lead's.")
    ap.add_argument("--since", help="audit commits after this one (default: live_since in merge_gate.yaml)")
    a = ap.parse_args(argv)
    _fetch_main()
    cfg = load_config()
    since = a.since or cfg.get("live_since")
    if not since:
        print(f"no live_since in {CONFIG} and no --since: nothing to hold main to")
        return 1
    if _git("merge-base", "--is-ancestor", since, "origin/main").returncode:
        print(f"ALARM {since[:7]} is not an ancestor of origin/main: history was rewritten, or live_since is wrong")
        return 1
    commits = first_parent_commits(since)
    explained = load_exceptions()
    alarms, bypasses, known = 0, 0, 0
    for c in commits:
        pr = pull_request_of(c["sha"]) if len(c["parents"]) == 2 else None
        good, why = classify(c, pr, cfg, commit_of, tree_of)
        if not good and c["sha"] in explained:
            e = explained[c["sha"]]
            known += 1
            print(f"  explained {c['sha'][:7]} #{e.get('pr')}: {e['reason']} ({e['approved_by']}); the audit says: {why}")
            continue
        alarms += not good
        bypasses += good and "a bypass" in why
        print(f"  {'ok   ' if good else 'ALARM'} {c['sha'][:7]} {why}")
    print(f"{len(commits)} commits on main since {since[:7]}; {alarms} alarm(s), {known} explained, {bypasses} bypass(es) by the project lead")
    return 1 if alarms else 0


if __name__ == "__main__":
    sys.exit(main())
