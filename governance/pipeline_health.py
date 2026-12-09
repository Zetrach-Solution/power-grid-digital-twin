"""Stall detector: evaluate the pipeline's service-level objectives and keep one issue, "Pipeline health".

Run every 10 minutes by .github/workflows/pipeline_health.yml. Reads GitHub with READ_TOKEN, writes the issue with APP_TOKEN (the agents App).
Each breach is one line of the issue's body, carrying a hidden key. A comment is added only when a key is new, so GitHub notifies the
issue's watchers; a cleared breach disappears from the body at the next run. Breaches (minutes are the limits below):
  1 an open agent:work issue, not blocked, has no agent run and no open PR     2 an agent run waits for a runner
  3 a required check of an open PR is queued                                  4 an agent PR is all green and unmerged (information)
  5 the last agent run of an issue failed and none followed it
"""

import json
import os
import re
import sys
import urllib.request
from datetime import UTC, datetime

REPO = os.environ.get("GITHUB_REPOSITORY", "")
API = os.environ.get("GITHUB_API_URL", "https://api.github.com") + "/repos/" + REPO
TITLE = "Pipeline health"
WORKFLOW = "agent_job.yml"
LIMITS = {1: 15, 2: 15, 3: 10, 4: 30}  # minutes
KEY = re.compile(r"<!--key:([^ ]+)-->")


def call(method, url, token, body=None):
    req = urllib.request.Request(url if url.startswith("http") else API + url, method=method,
                                 data=None if body is None else json.dumps(body).encode(),
                                 headers={"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def age(ts, now):
    return (now - datetime.fromisoformat(ts.replace("Z", "+00:00"))).total_seconds() / 60


def breaches(get, now):
    """The current breaches as {key: line}. `get(path)` returns parsed JSON; a path that fails raises."""
    out = {}
    runs = get(f"/actions/workflows/{WORKFLOW}/runs?per_page=100")["workflow_runs"]
    by_issue = {}  # issue number -> runs, newest first
    for run in runs:
        m = re.search(r"issue #(\d+)", run.get("display_title") or "")
        if m:
            by_issue.setdefault(int(m[1]), []).append(run)
        if run["status"] in ("queued", "in_progress"):  # SLO 2: a job of a live run waits for a runner
            for job in get(f"/actions/runs/{run['id']}/jobs?per_page=100")["jobs"]:
                if job["status"] == "queued" and age(job["created_at"], now) > LIMITS[2]:
                    out[f"2:{run['id']}"] = f"2. Agent run [{run['id']}]({run['html_url']}): job `{job['name']}` queued for a runner {age(job['created_at'], now):.0f} min."
    for issue in get("/issues?labels=agent:work&state=open&per_page=100"):
        n = issue["number"]
        if "pull_request" in issue or any(b["state"] == "open" for b in get(f"/issues/{n}/dependencies/blocked_by")):
            continue
        mine = by_issue.get(n, [])
        pulls = get(f"/pulls?state=open&head={REPO.split('/')[0]}:agent/issue-{n}")
        events = [e for e in get(f"/issues/{n}/events?per_page=100") if e["event"] == "labeled" and e["label"]["name"] == "agent:work"]
        since = events[-1]["created_at"] if events else issue["updated_at"]
        if not mine and not pulls and age(since, now) > LIMITS[1]:
            out[f"1:{n}"] = f"1. #{n} carries `agent:work` and has had no agent run and no open PR for {age(since, now):.0f} min."
        if mine and mine[0]["status"] == "completed" and mine[0]["conclusion"] in ("failure", "timed_out", "cancelled"):
            out[f"5:{n}"] = f"5. #{n}: the last agent run [{mine[0]['id']}]({mine[0]['html_url']}) ended `{mine[0]['conclusion']}` and no run followed it."
    rules = get("/rules/branches/main")
    required = {c["context"] for r in rules if r["type"] == "required_status_checks" for c in r["parameters"]["required_status_checks"]}
    for pr in get("/pulls?state=open&per_page=100"):
        checks = get(f"/commits/{pr['head']['sha']}/check-runs?per_page=100")["check_runs"]
        for c in checks:  # SLO 3
            if c["status"] == "queued" and (not required or c["name"] in required) and age(c["started_at"], now) > LIMITS[3]:
                out[f"3:{pr['number']}:{c['name']}"] = f"3. PR #{pr['number']}: required check `{c['name']}` queued {age(c['started_at'], now):.0f} min."
        done = [c for c in checks if c["status"] == "completed"]
        if pr["head"]["ref"].startswith("agent/") and done and len(done) == len(checks) \
                and all(c["conclusion"] in ("success", "skipped", "neutral") for c in done) \
                and age(max(c["completed_at"] for c in done), now) > LIMITS[4]:
            out[f"4:{pr['number']}"] = f"4. (information) agent PR #{pr['number']} is all green and unmerged: the project lead's approval or bypass is awaited."
    return out


def body_of(found, now):
    stamp = now.strftime("%Y-%m-%d %H:%M UTC")
    if not found:
        return f"No breach. Last check: {stamp}."
    lines = [f"- {line} <!--key:{key}-->" for key, line in sorted(found.items())]
    return "\n".join([f"{len(found)} breach(es). Last check: {stamp}.", "", *lines])


def main():
    now = datetime.now(UTC)
    read, app = os.environ["READ_TOKEN"], os.environ["APP_TOKEN"]
    found = breaches(lambda p: call("GET", p, read), now)
    issues = [i for i in call("GET", "/issues?state=open&per_page=100", read) if i["title"] == TITLE and "pull_request" not in i]
    if issues:
        issue = issues[0]
    else:
        issue = call("POST", "/issues", app, {"title": TITLE, "body": body_of(found, now)})
        try:  # pinning is not in the REST API
            call("POST", "https://api.github.com/graphql", app, {"query": 'mutation{pinIssue(input:{issueId:"' + issue["node_id"] + '"}){issue{id}}}'})
        except Exception as exc:  # the issue works unpinned; say so
            print(f"::warning::could not pin the issue: {exc}")
    old = set(KEY.findall(issue.get("body") or ""))
    new = sorted(set(found) - old)
    call("PATCH", f"/issues/{issue['number']}", app, {"body": body_of(found, now)})
    if new:
        call("POST", f"/issues/{issue['number']}/comments", app, {"body": "New breach:\n" + "\n".join(f"- {found[k]}" for k in new)})
    print(f"{len(found)} breach(es), {len(new)} new")


if __name__ == "__main__":
    sys.exit(main())
