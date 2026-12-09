"""The agent job's Stop hook (E40) and the one list of fast checks it runs (governance/fast_checks.py).

The hook's three cases: green lets the session end, red blocks the stop and hands the model the failures, and red after MAX_STOP_BLOCKS blocked
stops lets it end with the failures recorded. Nothing here starts the model, a check, or the network.
"""

import importlib.util
import io
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


wk = _load("pgdt_agent_job_worker_hook", ROOT / "orchestration" / "agent_job" / "worker.py")
fc = _load("pgdt_fast_checks", ROOT / "governance" / "fast_checks.py")


def _hook(tmp_path, ok, report="FAIL ruff\nx.py:1: F401 unused"):
    buf = io.StringIO()
    code = wk.step_stop_hook({"OUT": str(tmp_path)}, run=lambda env: (ok, report), stdout=buf)
    assert code == 0
    return json.loads(buf.getvalue()) if buf.getvalue() else None


def test_green_lets_the_session_end(tmp_path):
    assert _hook(tmp_path, True) is None
    rec = wk.fast_check_record(tmp_path)
    assert rec["passed"] is True and rec["blocked"] == 0


def test_red_blocks_the_stop_and_gives_the_model_the_failures(tmp_path):
    answer = _hook(tmp_path, False)
    assert answer["decision"] == "block"
    assert "F401 unused" in answer["reason"]
    assert wk.fast_check_record(tmp_path)["blocked"] == 1


def test_red_is_blocked_at_most_three_times_then_the_session_ends_with_the_failures(tmp_path):
    for n in range(1, wk.MAX_STOP_BLOCKS + 1):
        assert _hook(tmp_path, False)["decision"] == "block"
        assert wk.fast_check_record(tmp_path)["blocked"] == n
    assert wk.MAX_STOP_BLOCKS == 3
    assert _hook(tmp_path, False) is None                       # the fourth stop is let through
    rec = wk.fast_check_record(tmp_path)
    assert rec == {"passed": False, "blocked": 3, "report": "FAIL ruff\nx.py:1: F401 unused"}


def test_a_fix_after_a_block_ends_green_and_keeps_the_count(tmp_path):
    assert _hook(tmp_path, False)["decision"] == "block"
    assert _hook(tmp_path, True) is None
    assert wk.fast_check_record(tmp_path) == {"passed": True, "blocked": 1, "report": ""}


def test_a_hook_that_never_ran_is_not_reported_as_passed(tmp_path):
    rec = wk.fast_check_record(tmp_path)
    assert rec["passed"] is None
    assert "did not run" in wk.fast_check_line(rec)


def test_the_settings_register_the_hook_by_flag_and_claude_args_passes_them():
    settings = wk.stop_hook_settings(wk.stop_hook_command("/venv/bin/python"))
    (entry,) = settings["hooks"]["Stop"][0]["hooks"]
    assert entry["type"] == "command" and entry["command"].endswith("-m orchestration.agent_job stop-hook")
    args = wk.claude_args(["x/"], "/work/checkout", settings="/tmp/s.json")
    assert args[args.index("--settings") + 1] == "/tmp/s.json"
    assert "--settings" not in wk.claude_args(["x/"], "/work/checkout")


def test_the_pull_request_names_the_failures_only_when_the_session_ended_red():
    red = {"passed": False, "blocked": 3, "report": "FAIL pytest @someone ```"}
    text = wk.fast_check_text(red, secrets=())
    assert "FAILED" in text and "```" in text and "@someone" not in text
    assert wk.fast_check_text({"passed": True, "blocked": 1, "report": ""}).count("FAIL") == 0
    assert wk.fast_check_text({"passed": None}) == ""


# ---- the one list of checks


def test_the_plan_reaches_only_what_the_change_touches():
    names = [c.name for c in fc.plan(["docs/x.md"])]
    assert names == ["contracts (no database)"]
    names = [c.name for c in fc.plan(["dt/api/x.py", "web/src/a.ts"])]
    assert names[:3] == ["ruff check", "ruff format", "mypy"]
    assert "web typecheck" in names and "web unit tests" in names
    assert fc.plan([]) == []


def test_mypy_runs_only_for_the_paths_pyproject_holds():
    assert "mypy" not in [c.group for c in fc.plan(["governance/x.py"])]
    assert "mypy" in [c.group for c in fc.plan(["dt/db/x.py"])]


def test_the_tests_a_change_reaches_are_its_own_and_those_naming_the_module(tmp_path):
    (tmp_path / "tests" / "unit").mkdir(parents=True)
    (tmp_path / "tests" / "unit" / "test_a.py").write_text("import dt.foo.bar\n", encoding="utf-8")
    (tmp_path / "tests" / "unit" / "test_b.py").write_text("import os\n", encoding="utf-8")
    got = fc.reached_tests(["dt/foo/bar.py", "tests/unit/test_b.py"], root=tmp_path)
    assert got == ["tests/unit/test_b.py", "tests/unit/test_a.py"]


def test_the_unit_suite_runs_without_the_database_variables_and_other_checks_keep_them():
    environ = {"DT_DSN": "x", "DT_DB_CONTAINER": "c", "DT_DB_ROLE": "r", "PGHOST": "h", "PGDT_CI_RO_DSN_FILE": "f", "PGDT_CPUS": "4", "PATH": "/bin"}
    got = fc.check_env(fc.Check("pytest", ("a",), "pytest"), environ)
    assert got == {"PGDT_CPUS": "4", "PATH": "/bin"}
    assert fc.check_env(fc.Check("contracts (no database)", ("a",), "contracts"), environ) == got   # C19 runs the whole suite
    assert fc.check_env(fc.Check("ruff", ("a",), "ruff"), environ) == environ


def test_run_check_hands_the_scrubbed_environment_to_the_pytest_process(monkeypatch):
    seen = {}

    def fake_run(argv, **kw):
        seen.update(kw["env"])
        return type("R", (), {"returncode": 0, "stdout": "", "stderr": ""})()

    monkeypatch.setenv("DT_DSN", "x")
    monkeypatch.setenv("DT_DB_CONTAINER", "c")
    monkeypatch.setattr(fc.subprocess, "run", fake_run)
    assert fc.run_check(fc.Check("pytest", ("a",), "pytest"))[0] == 0
    assert "DT_DSN" not in seen and "DT_DB_CONTAINER" not in seen and "PATH" in seen


def test_the_report_names_each_check_and_cuts_a_failed_one_to_its_tail():
    checks = [fc.Check("one", ("a",), "ruff"), fc.Check("two", ("b",), "pytest")]
    out = {"a": (0, "fine"), "b": (1, "\n".join(f"line {i}" for i in range(500)))}
    ok, report = fc.run_plan(checks, runner=lambda c, root: out[c.argv[0]])
    assert not ok
    assert "ok   one" in report and "FAIL two" in report
    assert "line 499" in report and "line 100" not in report
