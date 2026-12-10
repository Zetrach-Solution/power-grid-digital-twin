"""Incident issues for red on main (issue #747; .github/workflows/incident_main_red.yml; RUNBOOK.md, "Incident issues"). Read as YAML; nothing runs."""
import pathlib
import re

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
WF = ROOT / ".github" / "workflows"


def _load(path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


DOC = _load(WF / "incident_main_red.yml")
ON = DOC.get("on", DOC.get(True))          # PyYAML reads the key `on` as True
JOB = DOC["jobs"]["incident"]


def _runs():
    return [s["run"] for job in DOC["jobs"].values() for s in job.get("steps", []) if "run" in s]


def test_it_watches_gates_and_build_images_by_their_names_on_main_when_they_complete():
    assert list(ON) == ["workflow_run"]
    trigger = ON["workflow_run"]
    watched = [_load(WF / f)["name"] for f in ("gates.yml", "build_images.yml")]
    assert trigger["workflows"] == watched == ["gates", "build images"]
    assert trigger["types"] == ["completed"]
    assert trigger["branches"] == ["main"]


def test_only_a_run_that_a_push_started_is_taken():
    assert JOB["if"] == "github.event.workflow_run.event == 'push'"


def test_the_token_writes_issues_and_reads_contents_and_actions_and_nothing_else():
    assert DOC["permissions"] == {"issues": "write", "contents": "read", "actions": "read"}
    assert all("permissions" not in job for job in DOC["jobs"].values())


def test_it_runs_on_a_github_hosted_runner_with_no_checkout_and_no_action():
    for job in DOC["jobs"].values():
        assert job["runs-on"] == "ubuntu-latest"
        assert not [s for s in job.get("steps", []) if "uses" in s]


def test_no_expression_is_interpolated_inside_a_run_script():
    runs = _runs()
    assert runs
    for run in runs:
        assert "${{" not in run, run
        assert not re.search(r"github\.event\.workflow_run\.", run), run
    env = JOB["steps"][0]["env"]
    assert env["GH_TOKEN"] == "${{ github.token }}"
    assert env["WORKFLOW"] == "${{ github.event.workflow_run.name }}" and env["HEAD_SHA"] == "${{ github.event.workflow_run.head_sha }}"


def test_the_label_is_the_one_devlake_reads_as_its_incident_source():
    dora = _load(ROOT / "orchestration" / "devlake" / "dora.yml")
    assert JOB["steps"][0]["env"]["LABEL"] == dora["dora"]["incidents"]["issue_label"] == "incident/main-red"


def test_red_opens_or_comments_and_green_closes_the_workflow_s_one_issue():
    run = _runs()[0]
    assert 'title="Red on main: ${WORKFLOW}"' in run
    assert "failure|timed_out|startup_failure)" in run and "success)" in run
    assert 'gh label create "$LABEL"' in run and "|| true" in run
    assert 'gh issue create --title "$title" --label "$LABEL"' in run
    assert 'gh issue comment "$open"' in run and 'gh issue close "$open" --comment' in run and "${HEAD_SHA}" in run
    assert 'gh run view "$RUN_ID" --json jobs' in run
    assert 'gh run view "$RUN_ID" --log-failed | tail -n 30' in run
    assert "'````text'" in run and "${RUN_URL}" in run
