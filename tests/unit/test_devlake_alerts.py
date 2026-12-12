"""DevLake's compose, DORA record and the two Grafana alert queries (orchestration/devlake/). File-only: nothing here starts Docker.
The alert queries run against an in-memory SQLite copy of the two DevLake tables they read (SQLite 3.25+ has the window function)."""
import pathlib
import re
import sqlite3

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
DIR = ROOT / "orchestration" / "devlake"
COMPOSE = yaml.safe_load((DIR / "docker-compose.yml").read_text(encoding="utf-8"))
DORA = yaml.safe_load((DIR / "dora.yml").read_text(encoding="utf-8"))
ALERTS = yaml.safe_load((DIR / "grafana_alerts.yml").read_text(encoding="utf-8"))
RULES = {r["uid"]: r for g in ALERTS["groups"] for r in g["rules"]}


def _sql(uid):
    return next(d["model"]["rawSql"] for d in RULES[uid]["data"] if d["refId"] == "A")


def _threshold(uid):
    return next(d["model"]["conditions"][0]["evaluator"]["params"][0] for d in RULES[uid]["data"] if d["refId"] == "C")


def test_ports_are_loopback_only_mysql_publishes_none_and_nothing_is_a_literal_secret():
    published = [(n, p) for n, s in COMPOSE["services"].items() for p in s.get("ports", [])]
    assert published
    for name, port in published:
        assert re.fullmatch(r"127\.0\.0\.1:\d+:\d+", str(port)), f"{name} publishes {port}"
    assert "ports" not in COMPOSE["services"]["mysql"]
    for name, s in COMPOSE["services"].items():
        assert s.get("network_mode") != "host" and not s.get("privileged"), name
        for key, value in (s.get("environment") or {}).items():
            if re.search(r"PASSWORD|SECRET|TOKEN", key, re.I):
                assert str(value).startswith("${") or "${" in str(value), f"{name}: {key} is a literal"


def test_images_are_pinned_never_latest():
    for name, s in COMPOSE["services"].items():
        image = s["image"].split("#")[0].strip()
        assert "@sha256:" in image or not image.endswith(":latest") and ":" in image, f"{name}: {image}"


def _workflows():
    docs = [yaml.safe_load(p.read_text(encoding="utf-8")) for p in sorted((ROOT / ".github" / "workflows").glob("*.yml"))]
    return {d.get("name"): d for d in docs}


def test_dora_counts_one_deployment_per_promote_or_rollback_run_and_no_github_deployment():
    dep = DORA["dora"]["deployments"]
    assert dep["source"] == "github_actions_runs"
    workflows = _workflows()
    promote = workflows[dep["workflow"]]
    pattern = re.compile(dep["deployment_pattern"])
    # The record job's name carries the dispatched action: only a promotion and a rollback are deployments.
    template = promote["jobs"][dep["record_job"]]["name"]
    assert "${{ inputs.action }}" in template
    actions = promote[True]["workflow_dispatch"]["inputs"]["action"]["options"]
    assert {a for a in actions if pattern.search(template.replace("${{ inputs.action }}", a))} == {"promote", "rollback"}
    # No run and no other job matches, so a promotion counts once and no other workflow counts at all.
    others = list(workflows)
    for doc in workflows.values():
        for job_id, job in doc.get("jobs", {}).items():
            if job is not promote["jobs"][dep["record_job"]]:
                others += [job_id, str(job.get("name", job_id))]
    assert not [n for n in others if pattern.search(str(n))]
    production = re.compile(dep["production_pattern"])
    assert production.search(dep["workflow"]) and not production.search("main")
    # No GitHub Deployment is PRODUCTION: envNamePattern matches no environment name, and the raw lower-case `production` only differs from the
    # dashboard's 'PRODUCTION' because MySQL compares in utf8mb4_bin.
    env = re.compile(dep["env_name_pattern"])
    assert not any(env.search(n) for n in ("production", "staging", "PRODUCTION"))
    assert "--collation-server=utf8mb4_bin" in COMPOSE["services"]["mysql"]["command"]


def test_dora_reads_the_incident_label_and_the_workflows_exist():
    assert DORA["dora"]["incidents"]["issue_label"] == "incident/main-red"
    assert DORA["connection"]["token_scope"] == "read-only"
    names = set(_workflows())
    assert DORA["dora"]["deployments"]["workflow"] in names and DORA["alerts"]["reviewer_workflow"] in names
    assert set(DORA["alerts"]["required_workflows_on_main"]) <= names


def _db(rows):
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE cicd_pipelines (id TEXT, name TEXT, result TEXT, status TEXT, created_date TEXT, finished_date TEXT)")
    con.execute("CREATE TABLE cicd_pipeline_commits (pipeline_id TEXT, branch TEXT)")
    for i, (name, result, created, finished, branch) in enumerate(rows):
        con.execute("INSERT INTO cicd_pipelines VALUES (?,?,?,?,?,?)", (str(i), name, result, "DONE", created, finished))
        con.execute("INSERT INTO cicd_pipeline_commits VALUES (?,?)", (str(i), branch))
    return con


def _run(con, uid):
    sql = _sql(uid).replace("NOW() - INTERVAL 4 HOUR", "datetime('now', '-4 hours')")
    return con.execute(sql).fetchone()[0]


def test_reviewer_alert_fires_on_three_failures_in_a_row_only():
    uid = "pgdt-reviewer-3-red"
    red = [("reviewer", "FAILURE", f"2026-12-0{d}", f"2026-12-0{d}", "main") for d in (1, 2, 3)]
    assert _run(_db(red), uid) > _threshold(uid)
    broken = red[:2] + [("reviewer", "SUCCESS", "2026-12-04", "2026-12-04", "main")] + [red[2]]
    assert _run(_db(broken), uid) <= _threshold(uid)
    assert _run(_db(red[:2]), uid) <= _threshold(uid)          # two runs are not three
    other = [("gates", "FAILURE", f"2026-12-0{d}", f"2026-12-0{d}", "main") for d in (1, 2, 3)]
    assert _run(_db(other), uid) <= _threshold(uid)


def test_required_red_alert_waits_four_hours_and_clears_when_a_later_run_passes():
    uid = "pgdt-required-red-4h"
    con = _db([("gates", "FAILURE", "2020-01-01 00:00:00", "2020-01-01 00:10:00", "main")])
    assert _run(con, uid) > _threshold(uid)
    recent = _db([("gates", "FAILURE", "2999-01-01 00:00:00", "2999-01-01 00:10:00", "main")])
    assert _run(recent, uid) <= _threshold(uid)                 # red for under four hours
    healed = _db([("gates", "FAILURE", "2020-01-01 00:00:00", "2020-01-01 00:10:00", "main"),
                  ("gates", "SUCCESS", "2020-01-02 00:00:00", "2020-01-02 00:10:00", "main")])
    assert _run(healed, uid) <= _threshold(uid)
    branch = _db([("gates", "FAILURE", "2020-01-01 00:00:00", "2020-01-01 00:10:00", "feature")])
    assert _run(branch, uid) <= _threshold(uid)                 # only main counts
    notrequired = _db([("e2e", "FAILURE", "2020-01-01 00:00:00", "2020-01-01 00:10:00", "main")])
    assert _run(notrequired, uid) <= _threshold(uid)
