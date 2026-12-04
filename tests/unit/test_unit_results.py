"""governance/unit_results.py: the JUnit report C19 reads instead of running pytest twice."""
import importlib.util
import pathlib
import subprocess
import sys

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("ur", REPO / "governance" / "unit_results.py")
ur = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ur)

REPORT = """<?xml version="1.0" encoding="utf-8"?>
<testsuites><testsuite name="{name}" errors="{errors}" failures="{failures}" skipped="1" tests="4">
<testcase classname="tests.unit.test_a" name="test_ok"/>
<testcase classname="tests.unit.test_a" name="test_skip"><skipped/></testcase>
{cases}
</testsuite></testsuites>"""


def _write(tmp_path, name="abc123", failures=0, errors=0, cases=""):
    p = tmp_path / "r.xml"
    p.write_text(REPORT.format(name=name, failures=failures, errors=errors, cases=cases), encoding="utf-8")
    return p


def test_the_commit_counts_and_a_pass(tmp_path):
    commit, counts, failing = ur.read(_write(tmp_path))
    assert commit == "abc123" and counts == {"tests": 4, "failures": 0, "errors": 0, "skipped": 1} and failing == []
    ok, detail = ur.verdict(counts, failing)
    assert ok and detail.startswith("4 tests, 0 failed")


def test_failing_tests_are_named(tmp_path):
    cases = ('<testcase classname="tests.unit.test_b" name="test_bad"><failure message="x"/></testcase>'
             '<testcase classname="tests.unit.test_c" name="test_broken"><error message="y"/></testcase>')
    _, counts, failing = ur.read(_write(tmp_path, failures=1, errors=1, cases=cases))
    ok, detail = ur.verdict(counts, failing)
    assert not ok
    assert failing == ["tests.unit.test_b::test_bad", "tests.unit.test_c::test_broken"]
    assert "tests.unit.test_b::test_bad" in detail


def test_skipped_tests_are_named_as_node_ids_to_re_run(tmp_path):
    repo = tmp_path / "repo"
    (repo / "tests" / "unit").mkdir(parents=True)
    (repo / "tests" / "unit" / "test_a.py").write_text("", encoding="utf-8")
    report = tmp_path / "r.xml"
    report.write_text(
        '<testsuites><testsuite name="s" tests="3" skipped="2" failures="0" errors="0">'
        '<testcase classname="tests.unit.test_a" name="test_win_only"><skipped/></testcase>'
        '<testcase classname="tests.unit.test_a.TestK" name="test_p[x-1]"><skipped/></testcase>'
        '<testcase classname="tests.unit.test_a" name="test_ran"/>'
        '</testsuite></testsuites>', encoding="utf-8")
    assert ur.skipped_node_ids(report, repo) == ["tests/unit/test_a.py::test_win_only",
                                                 "tests/unit/test_a.py::TestK::test_p[x-1]"]


def test_c19_uses_the_report_only_for_its_own_commit(tmp_path):
    rep = _write(tmp_path, name="a" * 40)
    use = ur.choose("a" * 40, rep)
    assert use["use"] and use["counts"]["tests"] == 4
    wrong = ur.choose("b" * 40, rep)
    assert not wrong["use"] and "not HEAD bbbbbbb" in wrong["note"]


def test_c19_runs_here_without_a_readable_report(tmp_path):
    assert ur.choose("a" * 40, None) == {"use": False, "note": None}           # by hand: no note
    missing = ur.choose("a" * 40, tmp_path / "absent.xml")
    assert not missing["use"] and "no report" in missing["note"]
    bad = tmp_path / "bad.xml"
    bad.write_text("<testsuites><testsuite", encoding="utf-8")
    broken = ur.choose("a" * 40, bad)
    assert not broken["use"] and "could not be read" in broken["note"]


def test_no_test_run_is_not_a_pass():
    ok, detail = ur.verdict(dict.fromkeys(ur.KINDS, 0), [])
    assert not ok and "no test ran" in detail


# What the nested pytest is allowed to inherit. It must not depend on the caller's environment (a gate's isolated one, a developer's
# PYTEST_ADDOPTS, plugins that load slowly or hook the run), only on the interpreter and the OS basics it needs to start.
_KEEP_ENV = ("PATH", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "TEMP", "TMP", "TMPDIR", "HOME", "USERPROFILE", "LANG", "LC_ALL")


def _nested_pytest(tmp_path, suite_name):
    """Run a real pytest on a one-test file in `tmp_path` and return its CompletedProcess. Deterministic by construction: an explicit
    working directory, a clean environment, no plugin autoload, and a generous timeout; on a failure or a timeout the assertion
    message carries the nested run's own stdout and stderr, so the next failure explains itself."""
    import os
    (tmp_path / "test_tiny.py").write_text("def test_one():\n    assert True\n", encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k in _KEEP_ENV}
    env.update(PYTHONUTF8="1", PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", PYTEST_ADDOPTS="")
    xml = tmp_path / "out.xml"
    cmd = [sys.executable, "-m", "pytest", "test_tiny.py", "-q", "-p", "no:cacheprovider", f"--junitxml={xml}",
           "-o", f"junit_suite_name={suite_name}"]
    try:
        r = subprocess.run(cmd, cwd=tmp_path, env=env, capture_output=True, text=True, timeout=240)
    except subprocess.TimeoutExpired as e:
        pytest.fail(f"the nested pytest did not finish in 240 s: stdout={str(e.stdout)[-800:]!r} stderr={str(e.stderr)[-800:]!r}")
    assert r.returncode == 0, (f"the nested pytest exited {r.returncode}{chr(10)}stdout:{chr(10)}{r.stdout[-1500:]}"
                               f"{chr(10)}stderr:{chr(10)}{r.stderr[-1500:]}")
    return xml


def test_a_real_pytest_report_carries_the_suite_name(tmp_path):
    """The flags the workflow uses produce what read() expects."""
    xml = _nested_pytest(tmp_path, "deadbeef")
    commit, counts, failing = ur.read(xml)
    assert commit == "deadbeef" and counts["tests"] == 1 and failing == []
