#!/usr/bin/env python3
"""The weekly audit of automatic approvals: the pull requests the reviewer App approved by policy in the last seven days.

    .venv/bin/python -c "import sys; sys.path.insert(0, 'governance'); import review_audit as r; sys.exit(r.main())" \
        --repo OWNER/NAME --title-out title.txt --body-out body.md

No `__main__` guard, on purpose: the entry-point ratchet takes no new runnable script (see governance/review_decision.py).

The approvals are found by the marker governance/review_decision.py writes into every approval's body (`pgdt-auto-approval pr=N sha=SHA`), so a
review a person made by hand is not listed. The reads are HTTPS GETs of GitHub's REST API (no gh CLI), with GH_TOKEN; the workflow (reviewer_audit.yml) opens the issue, labelled
`kind/audit`, from the two files this writes. A week with no approval still gets its issue: an empty list is a fact worth reading.
"""
import argparse
import datetime as dt
import importlib.util
import os
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import review_decision as rd  # noqa: E402

MARK = re.compile(rf"<!--\s*{rd.MARKER}\s+pr=(\d+)\s+sha=([0-9a-f]{{40}})\s*-->")
DAYS = 7


def auto_approvals(reviews, since):
    """[(pr, sha, submitted_at)] of the reviews that are approvals by policy since `since` (an ISO time). Pure.

    `reviews` is a list of {pr, state, body, submitted_at, commit_id}; the marker's sha must equal the review's own commit_id, so a marker that
    names a head the approval was not posted on is not counted.
    """
    out = []
    for r in reviews:
        m = MARK.search(r.get("body") or "")
        if r.get("state") == "APPROVED" and m and str(r.get("submitted_at") or "") >= since and m.group(2) == r.get("commit_id") and int(m.group(1)) == r.get("pr"):
            out.append((r["pr"], r["commit_id"], r["submitted_at"]))
    return sorted(out, key=lambda t: (t[2], t[0]))


def render(repo, approvals, since, until):
    title = f"Audit: automatic approvals, {since[:10]} to {until[:10]}"
    lines = [f"Pull requests of `{repo}` approved by policy (governance/review_decision.py) between {since} and {until}.", ""]
    if approvals:
        lines += ["| pull request | approved head | approved at |", "|---|---|---|"]
        lines += [f"| #{pr} | `{sha}` | {at} |" for pr, sha, at in approvals]
        lines += ["", "Each approval's two conditions are in its run's job summary."]
    else:
        lines.append("No pull request was approved automatically in this period.")
    return title, "\n".join(lines) + "\n"


MAX_PAGES = 20


def _as_app():
    """governance/as_app.py's REST call (retries a 5xx; a 4xx is the answer), loaded by path: there is one client, not two."""
    spec = importlib.util.spec_from_file_location("pgdt_as_app", ROOT / "governance" / "as_app.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def fetch_pages(repo, path):
    """Every item of a list endpoint of `repo` (`path` is relative to the repository), 100 a page, by HTTPS GET. The token is GH_TOKEN or
    GITHUB_TOKEN from the environment; it is sent to GitHub's API only. Tests replace this function."""
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not token:
        raise SystemExit("review_audit: GH_TOKEN (or GITHUB_TOKEN) is not set")
    app = _as_app()
    out, sep = [], "&" if "?" in path else "?"
    for page in range(1, MAX_PAGES + 1):
        got = app._call("GET", f"{app.API}/repos/{repo}{path}{sep}per_page=100&page={page}", f"Bearer {token}") or []
        out += got
        if len(got) < 100:
            break
    return out


def collect(repo, since, fetch=None):
    """The reviews of the pull requests updated since `since`. GETs only. `fetch(repo, path)` defaults to fetch_pages."""
    fetch = fetch or fetch_pages
    reviews = []
    for pr in fetch(repo, "/pulls?state=all&sort=updated&direction=desc"):
        if str(pr.get("updated_at") or "") < since:
            continue
        reviews += [dict(r, pr=pr["number"]) for r in fetch(repo, f"/pulls/{pr['number']}/reviews")]
    return reviews


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--repo", required=True)
    ap.add_argument("--title-out", required=True)
    ap.add_argument("--body-out", required=True)
    ap.add_argument("--now", help="ISO time, for a rerun of a past week")
    a = ap.parse_args(argv)
    until = a.now or dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    since = (dt.datetime.strptime(until, "%Y-%m-%dT%H:%M:%SZ") - dt.timedelta(days=DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    title, body = render(a.repo, auto_approvals(collect(a.repo, since), since), since, until)
    pathlib.Path(a.title_out).write_text(title + "\n", encoding="utf-8")
    pathlib.Path(a.body_out).write_text(body, encoding="utf-8")
    print(title)
    return 0
