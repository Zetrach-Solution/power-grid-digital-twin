#!/usr/bin/env python3
"""The four DORA metrics of the members' site, from the production deployment records and the release tags (Zetrach-Solution/power-grid-dt-history#1772).

    python conf/deploy/dora.py --since 2026-11-01                       # up to now, read from GitHub with read-only `gh api` calls
    python conf/deploy/dora.py --since 2026-11-01 --until 2026-12-01
    python conf/deploy/dora.py --since 2026-11-01 --from-json f.json    # the same, from a saved record (what the tests use)

The records are the ones `conf/deploy/promote.py` writes: Deployments in the environment `production` with task `promote` or `rollback`, each with its statuses.
Each metric is counted over the window and printed with its denominator, overall and for each product (grid, data-platform):

  deployment frequency   successful promotions whose success falls in the window, per week of the window (rollbacks are counted beside it, not in it)
  lead time for changes  for each such promotion, each commit it brought to production (the commits between the previous production sha of the product, or its
                         previous release tag, and the promoted sha), from the commit's committer time to the promotion's success; median and 90th percentile, in hours.
                         Beside the count: the comparisons' total (`truncated: true` when fewer were read) and the promotions with no base to compare against
  change failure rate    promotions created in the window that failed (their final status is failure, or a later rollback rolled back from their tag), over the
                         promotions created in the window that ended; a promotion still pending is counted apart, not in either
  time to restore        for each failed promotion, from the failure (its failure status, or the creation of the first rollback from its tag) to the next
                         successful deployment of the product, a rollback or a promotion; median, in hours, with the number not yet restored and the number a
                         rollback restored. A rollback by digest (decision 0051, slice 5) is a record with task `rollback` like any other, so a rollback that
                         failed and was run again restores at the success of the second

`overall` sums the products' counts and takes the medians over the union of their times. Every list is read 100 a page to its end; a list that could not be
read to its end stops the report rather than give a short denominator.

Release tags of the products set in the window are listed beside it: until the first recorded promotion they are the only record of a release.
"""
import argparse
import datetime as dt
import importlib.util
import json
import pathlib
import re
import statistics
import subprocess
import sys

TASKS = ("promote", "rollback")
TERMINAL = ("success", "failure", "error")
PRODUCT = re.compile(r"^(grid|data-platform|estimate)-[0-9]+\.[0-9]+\.[0-9]+$")


def when(text):
    """An ISO 8601 time (GitHub's `Z` form or a date) as an aware UTC datetime."""
    if len(text) == 10:
        text += "T00:00:00Z"
    return dt.datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(dt.UTC)


def product_of(tag):
    m = PRODUCT.fullmatch(tag or "")
    return m.group(1) if m else None


def version_of(tag):
    return tuple(int(x) for x in tag.rsplit("-", 1)[1].split("."))


def first(statuses, state):
    times = [when(s["created_at"]) for s in statuses or [] if s.get("state") == state]
    return min(times) if times else None


def outcome(d):
    terminal = [s for s in d.get("statuses") or [] if s.get("state") in TERMINAL]
    if not terminal:
        return "pending"
    newest = max(terminal, key=lambda s: (s["created_at"], s.get("id") or 0))
    return "success" if newest["state"] == "success" else "failure"


def recorded(deployments):
    mine = [d for d in deployments if d.get("task") in TASKS and d.get("environment", "production") == "production"]
    return sorted(mine, key=lambda d: (d["created_at"], d.get("id") or 0))


def quantile(values, q):
    if not values:
        return None
    s = sorted(values)
    return s[min(len(s) - 1, int(round(q * (len(s) - 1))))]


def hours(delta):
    return round(delta.total_seconds() / 3600, 2)


def product_counts(deps, tags, commits_between, since, until):
    """The raw counts for one product's records (oldest first). tags: [{name, date}] of that product; commits_between(base, head) -> (commit times read, total)."""
    rolled_back = {}
    for d in deps:
        if d["task"] == "rollback":
            tag = (d.get("payload") or {}).get("rolled_back_from_tag")
            if tag and tag not in rolled_back:
                rolled_back[tag] = when(d["created_at"])
    # a deployment that succeeded (a promotion rolled back later still succeeded as a deployment; it counts as a failed change below)
    successes = sorted([(first(d["statuses"], "success"), d) for d in deps if outcome(d) == "success"], key=lambda x: x[0])

    # deployment frequency and lead time
    promoted = [(t, d) for t, d in successes if d["task"] == "promote" and since <= t < until]
    rollbacks = [(t, d) for t, d in successes if d["task"] == "rollback" and since <= t < until]
    lead, total, without_base = [], 0, 0
    for t, d in promoted:
        earlier = [e for s, e in successes if s < t and e["sha"] != d["sha"]]
        base = earlier[-1]["sha"] if earlier else None
        if base is None:
            older = [g["name"] for g in tags if g["name"] != d["ref"] and version_of(g["name"]) < version_of(d["ref"])]
            base = max(older, key=version_of) if older else None
        if base is None:
            without_base += 1
            continue
        times, n = commits_between(base, d["sha"])
        lead += [hours(t - when(c)) for c in times]
        total += n

    # change failure rate and time to restore
    created = [d for d in deps if d["task"] == "promote" and since <= when(d["created_at"]) < until]
    ended = [d for d in created if outcome(d) != "pending" or d["ref"] in rolled_back]
    failed = [d for d in ended if outcome(d) == "failure" or d["ref"] in rolled_back]
    restore, unrestored, by_rollback = [], 0, 0
    for d in failed:
        start = first(d["statuses"], "failure") or first(d["statuses"], "error") or rolled_back.get(d["ref"])
        after = [(t, e) for t, e in successes if t > start and e["id"] != d["id"]]
        if after:
            t, e = after[0]                                    # successes are in time order: the first one after the failure restored it
            restore.append(hours(t - start))
            by_rollback += e["task"] == "rollback"
        else:
            unrestored += 1
    return {"promoted": len(promoted), "rollbacks": len(rollbacks), "lead": lead, "commits_total": total, "without_base": without_base,
            "created": len(created), "ended": len(ended), "failed": len(failed), "restore": restore, "unrestored": unrestored, "by_rollback": by_rollback}


def report_of(c, weeks):
    """The four metrics, each with its denominator, from raw counts (one product's, or every product's summed)."""
    return {
        "deployment_frequency": {"successful_promotions": c["promoted"], "weeks": round(weeks, 2),
                                 "per_week": round(c["promoted"] / weeks, 2) if weeks > 0 else None, "successful_rollbacks": c["rollbacks"]},
        "lead_time_hours": {"commits": len(c["lead"]), "commits_total": c["commits_total"], "truncated": len(c["lead"]) < c["commits_total"],
                            "promotions_without_base": c["without_base"],
                            "median": statistics.median(c["lead"]) if c["lead"] else None, "p90": quantile(c["lead"], 0.9)},
        "change_failure_rate": {"failed": c["failed"], "ended": c["ended"], "pending": c["created"] - c["ended"],
                                "rate": round(c["failed"] / c["ended"], 3) if c["ended"] else None},
        "time_to_restore_hours": {"restored": len(c["restore"]), "by_rollback": c["by_rollback"], "not_restored": c["unrestored"],
                                  "median": statistics.median(c["restore"]) if c["restore"] else None},
    }


EMPTY = {"promoted": 0, "rollbacks": 0, "lead": [], "commits_total": 0, "without_base": 0, "created": 0, "ended": 0, "failed": 0, "restore": [], "unrestored": 0,
         "by_rollback": 0}


def metrics(deployments, tags, commits_between, since, until):
    """The report: the window, the releases tagged in it, and the four metrics overall and for each product. Overall sums the products' counts and
    takes the median over the union of their lead times and restore times; each product's lead time is measured against its own previous release."""
    recs = recorded(deployments)
    weeks = (until - since).total_seconds() / (7 * 86400)
    products = sorted({product_of(d["ref"]) for d in recs if product_of(d["ref"])})
    counts = {p: product_counts([d for d in recs if product_of(d["ref"]) == p], [t for t in tags if product_of(t["name"]) == p],
                                commits_between, since, until) for p in products}
    total = {k: (list(v) if isinstance(v, list) else v) for k, v in EMPTY.items()}
    for c in counts.values():
        for k in total:
            total[k] = total[k] + c[k]
    return {"window": {"since": since.isoformat(), "until": until.isoformat()},
            "recorded_deployments": len(recs),
            "release_tags_in_window": sorted(t["name"] for t in tags if since <= when(t["date"]) < until),
            "overall": report_of(total, weeks),
            "by_product": {p: report_of(c, weeks) for p, c in counts.items()}}


# ---- reading GitHub (read-only) ----

PER_PAGE = 100
MAX_PAGES = 20


def gh_json(path):
    r = subprocess.run(["gh", "api", path], capture_output=True, text=True, encoding="utf-8")
    if r.returncode != 0:
        sys.exit(f"[dora] gh api {path}: {r.stderr.strip()[:300]}")
    return json.loads(r.stdout or "null")


def paged(path, fetch=gh_json, max_pages=MAX_PAGES):
    """Every item of a list endpoint, 100 a page. A full last page that could not be followed stops the report: a short list would be a wrong denominator."""
    out = []
    for page in range(1, max_pages + 1):
        batch = fetch(f"{path}{'&' if '?' in path else '?'}per_page={PER_PAGE}&page={page}") or []
        out += batch
        if len(batch) < PER_PAGE:
            return out
    sys.exit(f"[dora] {path}: page {max_pages} was full and page {max_pages + 1} was not read; the list may be incomplete")


def compare_commits(repo, base, head, fetch=gh_json, max_pages=MAX_PAGES):
    """(the committer times of the commits read, the comparison's total_commits). Fewer read than the total is reported as truncated."""
    times, total = [], 0
    for page in range(1, max_pages + 1):
        cmp = fetch(f"repos/{repo}/compare/{base}...{head}?per_page={PER_PAGE}&page={page}") or {}
        total = cmp.get("total_commits", total)
        batch = cmp.get("commits") or []
        times += [c["commit"]["committer"]["date"] for c in batch]
        if len(batch) < PER_PAGE or len(times) >= total:
            break
    return times, max(total, len(times))


def read_github(repo):
    deployments = [d for d in paged(f"repos/{repo}/deployments?environment=production") if d.get("task") in TASKS]
    for d in deployments:
        d["statuses"] = paged(f"repos/{repo}/deployments/{d['id']}/statuses")
    tags = []
    for ref in paged(f"repos/{repo}/git/matching-refs/tags/"):
        name = ref["ref"][len("refs/tags/"):]
        if not product_of(name):
            continue
        obj = ref["object"]
        date = gh_json(f"repos/{repo}/git/tags/{obj['sha']}")["tagger"]["date"] if obj["type"] == "tag" else \
            gh_json(f"repos/{repo}/git/commits/{obj['sha']}")["committer"]["date"]
        tags.append({"name": name, "date": date})
    return deployments, tags, lambda base, head: compare_commits(repo, base, head)


def product_repository():
    """owner/name of the product repository, from governance/as_app.py, where the owner is written once."""
    spec = importlib.util.spec_from_file_location("pgdt_as_app", pathlib.Path(__file__).resolve().parents[2] / "governance" / "as_app.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.full_name()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--since", required=True, help="start of the window, a date or an ISO time (UTC)")
    ap.add_argument("--until", default="", help="end of the window (default: now)")
    ap.add_argument("--repo", default=product_repository(), help="owner/name (default: the product repository, from governance/as_app.py)")
    ap.add_argument("--from-json", default="", help="a saved record: {deployments, tags, commits: {'<base>...<head>': [times]}}")
    args = ap.parse_args(argv)
    since = when(args.since)
    until = when(args.until) if args.until else dt.datetime.now(dt.UTC)
    if args.from_json:
        with open(args.from_json, encoding="utf-8") as f:
            saved = json.load(f)
        deployments, tags = saved.get("deployments") or [], saved.get("tags") or []
        commits = saved.get("commits") or {}

        def commits_between(base, head):
            saved_times = commits.get(f"{base}...{head}", [])
            if isinstance(saved_times, dict):                  # {"times": [...], "total": n} when the saved comparison was cut short
                return saved_times["times"], saved_times["total"]
            return saved_times, len(saved_times)
    else:
        deployments, tags, commits_between = read_github(args.repo)
    print(json.dumps(metrics(deployments, tags, commits_between, since, until), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
