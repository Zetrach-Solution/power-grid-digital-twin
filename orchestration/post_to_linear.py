#!/usr/bin/env python3
"""Post one markdown comment to a Linear issue (decision 0019 phase 0, IWA-147).

The weekly comparison's own output: a short summary on the issue, never a generated
page (the project lead's standing rule, 2026-09-17 — each tool covers its own
domain, and a cross-tool view is Grafana's, later, as dashboards-as-code).

**Needs `LINEAR_API_KEY`**, a personal API key from the project lead's own Linear
account (Settings -> API -> Personal API keys) — a new credential this phase
introduces; there was none in this repository before it. Referenced by environment
variable only, the same discipline `governance/as_app.py` holds the GitHub App keys
to: never printed, never passed on argv, never committed. Fails loudly, not
silently, when it is unset — a report that silently never posts is worse than one
that fails visibly and says why.

Usage (library):
    from orchestration.post_to_linear import post_comment
    post_comment("IWA-147", "### Weekly comparison\\n...")

Usage (CLI, for a manual post or a dry run):
    LINEAR_API_KEY=... python orchestration/post_to_linear.py IWA-147 body.md
    python orchestration/post_to_linear.py IWA-147 body.md --dry-run   # print, don't post
"""
import argparse
import json
import os
import sys
import urllib.error
import urllib.request

API_URL = "https://api.linear.app/graphql"


class LinearError(Exception):
    pass


def _graphql(query, variables, api_key):
    body = json.dumps({"query": query, "variables": variables}).encode("utf-8")
    req = urllib.request.Request(API_URL, data=body, method="POST", headers={
        "Content-Type": "application/json",
        "Authorization": api_key,
    })
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            payload = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise LinearError(f"[post_to_linear] Linear API returned {e.code}: {e.read().decode('utf-8', 'replace')[:300]}") from e
    except urllib.error.URLError as e:
        raise LinearError(f"[post_to_linear] could not reach {API_URL}: {e.reason}") from e
    if payload.get("errors"):
        raise LinearError(f"[post_to_linear] Linear API error(s): {payload['errors']}")
    return payload["data"]


def _api_key():
    key = os.environ.get("LINEAR_API_KEY")
    if not key:
        raise LinearError("[post_to_linear] LINEAR_API_KEY is not set; the weekly comparison "
                          "cannot post its summary. Set it to the project lead's Linear "
                          "personal API key (never on argv, never committed) and rerun — "
                          "this must fail loudly, not silently skip the post.")
    return key


def resolve_issue_id(identifier, api_key=None):
    """The issue's internal id for `identifier` (e.g. "IWA-147"), Linear's own human
    identifier — commentCreate needs the internal id, not the identifier string."""
    api_key = api_key or _api_key()
    data = _graphql("query($id: String!) { issue(id: $id) { id identifier title } }",
                    {"id": identifier}, api_key)
    issue = data.get("issue")
    if issue is None:
        raise LinearError(f"[post_to_linear] no Linear issue found for {identifier!r}")
    return issue["id"]


def post_comment(identifier, body, api_key=None):
    """Post `body` (markdown) as a comment on the Linear issue named `identifier`.
    Returns the comment's own id. Raises LinearError on any failure — never fails
    silently."""
    api_key = api_key or _api_key()
    issue_id = resolve_issue_id(identifier, api_key)
    data = _graphql(
        "mutation($input: CommentCreateInput!) { commentCreate(input: $input) "
        "{ success comment { id url } } }",
        {"input": {"issueId": issue_id, "body": body}}, api_key)
    result = data["commentCreate"]
    if not result["success"]:
        raise LinearError(f"[post_to_linear] Linear reported the comment was not created: {result}")
    return result["comment"]["id"]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("identifier", help='the Linear issue, e.g. "IWA-147"')
    ap.add_argument("body_file", help="path to the markdown body to post")
    ap.add_argument("--dry-run", action="store_true", help="print the body; do not post it")
    a = ap.parse_args(argv)
    body = open(a.body_file, encoding="utf-8").read()
    if a.dry_run:
        print(body)
        return 0
    comment_id = post_comment(a.identifier, body)
    print(f"posted comment {comment_id} on {a.identifier}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
