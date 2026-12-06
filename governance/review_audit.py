#!/usr/bin/env python3
"""The weekly audit of automatic approvals: the pull requests the reviewer App approved by policy in the last seven days.

    .venv/bin/python -c "import sys; sys.path.insert(0, 'governance'); import review_audit as r; sys.exit(r.main())" \
        --repo OWNER/NAME --title-out title.txt --body-out body.md

No `__main__` guard, on purpose: the entry-point ratchet takes no new runnable script (see governance/review_decision.py).

The approvals are found by the marker governance/review_decision.py writes into every approval's body (`pgdt-auto-approval pr=N sha=SHA`), so a
review a person made by hand is not listed. The reads are `gh api` GETs; the workflow (reviewer_audit.yml) opens the issue, labelled
`kind/audit`, from the two files this writes. A week with no approval still gets its issue: an empty list is a fact worth reading.
"""
import argparse
import datetime as dt
import json
import pathlib
import re
import subprocess
import sys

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
        lines += ["", "Each approval's four conditions are in its run's job summary."]
    else:
        lines.append("No pull request was approved automatically in this period.")
    return title, "\n".join(lines) + "\n"


def _gh(*args):
    done = subprocess.run(["gh", "api", *args], capture_output=True, text=True, check=True)
    return json.loads(done.stdout or "null")


def collect(repo, since):
    """The reviews of the pull requests updated since `since`. GETs only."""
    prs = _gh("--paginate", "--slurp", f"repos/{repo}/pulls?state=all&sort=updated&direction=desc&per_page=100")
    reviews = []
    for page in prs:
        for pr in page:
            if str(pr.get("updated_at") or "") < since:
                continue
            for page2 in _gh("--paginate", "--slurp", f"repos/{repo}/pulls/{pr['number']}/reviews?per_page=100"):
                reviews += [dict(r, pr=pr["number"]) for r in page2]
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
