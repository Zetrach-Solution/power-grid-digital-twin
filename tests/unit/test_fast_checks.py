"""The one list of fast checks of a change (governance/fast_checks.py), which an agent job runs before it finishes. Nothing here runs a check."""

import importlib.util
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod                                   # its dataclasses need the module registered
    spec.loader.exec_module(mod)
    return mod


fc = _load("pgdt_fast_checks", ROOT / "governance" / "fast_checks.py")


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
    assert fc.check_env(fc.Check("contracts (no database)", ("a",), "contracts"), environ) == got   # as the unit job runs them: no database to reach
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
