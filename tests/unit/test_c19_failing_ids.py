"""C19 names every failing test in full: a red run must say which tests failed, not the first few."""
import pathlib
import sys

REPO = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "governance"))
import unit_results as ur  # noqa: E402

SRC = (REPO / "governance" / "check_contracts.py").read_text(encoding="utf-8")


def test_the_verdict_names_all_failing_tests_not_five():
    ids = [f"tests.unit.test_x.test_case_{i}" for i in range(12)]
    ok, detail = ur.verdict({"tests": 100, "failures": 12, "errors": 0, "skipped": 0}, ids)
    assert not ok
    assert all(i in detail for i in ids) and "more" not in detail


def test_a_clean_run_and_an_empty_run_read_as_before():
    assert ur.verdict({"tests": 3, "failures": 0, "errors": 0, "skipped": 1}, []) == (True, "3 tests, 0 failed, 0 errors, 1 skipped")
    ok, detail = ur.verdict({"tests": 0, "failures": 0, "errors": 0, "skipped": 0}, [])
    assert not ok and detail.endswith("no test ran")


def test_c19_does_not_cut_the_detail_of_a_failing_run():
    line = [ln for ln in SRC.splitlines() if ln.startswith("check(\"C19")][0]
    assert "[:300]" in line and "if not (_ok and _rc_ok) else" in line      # the cap applies to a pass only


def test_c19_is_skipped_only_inside_github_actions_and_otherwise_runs_the_suite():
    """DT_C19_JUDGED_BY (gates.yml) makes C19 report that the unit job judges it, and only when GITHUB_ACTIONS is "true"; any other run takes the old logic."""
    i = SRC.index("_judged_by = ")
    gate = SRC[i:SRC.index("\n", i)]
    assert '_os.environ.get("GITHUB_ACTIONS") == "true"' in gate and "DT_C19_JUDGED_BY" in gate and gate.endswith("else None")
    tail = SRC[i:SRC.index('check("C19 ')]
    assert "if _judged_by:" in tail and "judged by {_judged_by}" in tail
    else_part = tail[tail.index("else:"):]
    assert '"pytest"' in else_part and "DT_UNIT_RESULTS" in else_part            # without the variable, C19 reads the report or runs pytest as before


def test_the_workflow_sets_the_variable_in_the_jobs_that_run_contracts_and_never_sets_github_actions():
    wf = (REPO / ".github" / "workflows" / "gates.yml").read_text(encoding="utf-8")
    assert wf.count("DT_C19_JUDGED_BY") == 2                                       # the unit job (no-database tier: C19 is judged there) and the database job
    assert "GITHUB_ACTIONS" not in wf                                              # Actions sets it itself
