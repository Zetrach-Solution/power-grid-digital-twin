"""pytest's JUnit report, read by C19 so that the suite runs once per CI run (2026-09-15).

The unit job runs pytest with `--junitxml` and names the suite after the commit it tested
(`-o junit_suite_name=<sha>`), then hands the report to the gates job. Contract C19 reads
that report instead of running the suite a second time, but only when the report's commit
is this checkout's HEAD. A report for another commit, a missing one, or one that cannot be
read is ignored, and C19 runs pytest itself, as it always did. Either way it names the
tests that failed.
"""
import xml.etree.ElementTree as ET

KINDS = ("tests", "failures", "errors", "skipped")


def read(path):
    """(commit or None, {tests, failures, errors, skipped}, [failing test ids]) from a JUnit report."""
    root = ET.parse(path).getroot()
    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
    names = {s.get("name") for s in suites}
    commit = names.pop() if len(names) == 1 else None
    counts = {k: sum(int(s.get(k) or 0) for s in suites) for k in KINDS}
    failing = [f"{c.get('classname')}::{c.get('name')}" for c in root.iter("testcase")
               if c.find("failure") is not None or c.find("error") is not None]
    return commit, counts, failing


def skipped_node_ids(path, repo):
    """pytest node ids (tests/unit/test_x.py::test_y[param]) of the tests the report skipped.

    The unit job runs on Linux, so a test that runs only on Windows is skipped there; C19
    runs these again on Windows, so that no test stops running anywhere. JUnit gives
    `classname` as a dotted module path, maybe with a class after it: the longest prefix that
    names a file under `repo` is the module."""
    out = []
    for c in ET.parse(path).getroot().iter("testcase"):
        if c.find("skipped") is None:
            continue
        parts = (c.get("classname") or "").split(".")
        for i in range(len(parts), 0, -1):
            rel = "/".join(parts[:i]) + ".py"
            if (repo / rel).is_file():
                out.append("::".join([rel, *parts[i:], c.get("name")]))
                break
    return out


def choose(head, report_path):
    """Whether C19 may use the unit job's report for this checkout, and why not if not.

    {"use": True, "counts": …, "failing": […]} when the report exists, reads, and names
    `head` as its commit; otherwise {"use": False, "note": <why C19 runs pytest here>}, with
    no note when no report was offered (a run by hand)."""
    import pathlib
    if not report_path:
        return {"use": False, "note": None}
    p = pathlib.Path(report_path)
    if not p.is_file():
        return {"use": False, "note": f"no report at {report_path}, so run here"}
    try:
        commit, counts, failing = read(p)
    except Exception as e:                       # noqa: BLE001  unreadable is a reason to run here
        return {"use": False, "note": f"the report could not be read ({type(e).__name__}), so run here"}
    if not commit or commit != head:
        return {"use": False, "note": f"a report for {(commit or '?')[:7]}, not HEAD {head[:7]}, so run here"}
    return {"use": True, "counts": counts, "failing": failing, "note": None}


def verdict(counts, failing):
    """(ok, detail). A run with no tests is not a pass: a suite that collected nothing
    would otherwise read as green."""
    ok = counts["tests"] > 0 and counts["failures"] == 0 and counts["errors"] == 0
    detail = (f"{counts['tests']} tests, {counts['failures']} failed, {counts['errors']} errors, "
              f"{counts['skipped']} skipped")
    if failing:
        detail += ": " + ", ".join(failing)             # every id, in full: a cut list hid which five tests failed on Linux
    elif counts["tests"] == 0:
        detail += ": no test ran"
    return ok, detail
