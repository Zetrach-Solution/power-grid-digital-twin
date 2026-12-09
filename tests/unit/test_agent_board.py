"""The agent pipeline board (issue #651): the phase-to-Status mapping and the calls that set it (orchestration/agent_job/worker.py, set_phase)."""
import importlib.util
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
_SPEC = importlib.util.spec_from_file_location("pgdt_agent_job_worker_board", ROOT / "orchestration" / "agent_job" / "worker.py")
wk = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(wk)

PROJECT = {"repositoryOwner": {"projectV2": {"id": "P", "fields": {"nodes": [
    {"id": "S", "name": "Status", "options": [{"id": f"o-{n}", "name": n} for n in wk.PHASE_STATUS.values()]},
    {"id": "W", "name": "Why"}, {}]}}}}


class FakeApi:
    def __init__(self, project=PROJECT):
        self.project, self.sets = project, []

    def graphql(self, query, variables):
        if query == wk._PROJECT_QUERY:
            return self.project
        if query == wk._ADD_ITEM:
            return {"addProjectV2ItemById": {"item": {"id": "I"}}}
        self.sets.append((variables["f"], variables["v"]))
        return {}


def test_every_phase_has_the_status_the_issue_names():
    assert wk.PHASE_STATUS == {"queued": "Queued", "blocked": "Blocked", "running": "Running", "pr_open": "PR open", "failed": "Failed"}


def test_outcomes_map_to_phases():
    assert wk.phase_for("pr_opened") == "pr_open"
    assert {wk.phase_for(o) for o in ("refused", "no_change", "push_failed")} == {"failed"}


def test_why_is_one_short_line():
    assert wk.why_line("nothing was pushed, because the diff holds a private key block.") == "the diff holds a private key block"
    assert "\n" not in wk.why_line("a\nb")
    assert len(wk.why_line("x " * 500)) <= wk.MAX_WHY_CHARS


def test_failed_sets_status_and_reason():
    api = FakeApi()
    assert wk.set_phase(api, "org/repo", "N", "failed", "no commit")
    assert api.sets == [("S", {"singleSelectOptionId": "o-Failed"}), ("W", {"text": "no commit"})]


def test_pr_open_clears_the_reason():
    api = FakeApi()
    assert wk.set_phase(api, "org/repo", "N", "pr_open", "stale")
    assert api.sets == [("S", {"singleSelectOptionId": "o-PR open"}), ("W", {"text": ""})]


def test_missing_option_or_project_warns_and_does_not_raise(capsys):
    assert not wk.set_phase(FakeApi({"repositoryOwner": {"projectV2": None}}), "org/repo", "N", "failed", "x")
    assert "was not updated" in capsys.readouterr().out
