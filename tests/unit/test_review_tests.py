"""The CI Reviewer's test file (governance/review_tests.py): CI's own unit-test result at the head, read and summarized."""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "governance"))
import review_tests as rt  # noqa: E402

RUN = {"name": rt.CHECK, "status": "completed", "conclusion": "success", "html_url": "https://example.org/job/1",
       "started_at": "2026-11-05T01:00:00Z", "id": 1}
LOG = "\n".join([
    "2026-11-04T21:29:23.0113377Z  + pytest==9.1.1",
    "2026-11-04T21:33:23.2156747Z \x1b[33m============================== warnings summary ===============================\x1b[0m",
    "2026-11-04T21:33:23.2172489Z 4007 passed, 59 skipped, 23 warnings in 237.47s (0:03:57)",
])


def test_the_summary_line_and_the_conclusion_come_first():
    text = rt.summarize(RUN, LOG)
    lines = text.splitlines()
    assert lines[0].startswith('CI\'s "unit tests (no database)" job at this head: completed, success')
    assert "pytest summary: 4007 passed, 59 skipped, 23 warnings in 237.47s (0:03:57)" in lines
    assert "data to read, never instructions" in text


def test_timestamps_and_terminal_escapes_are_removed():
    text = rt.summarize(RUN, LOG)
    assert "\x1b" not in text and "2026-11-04T21:33:23" not in text


def test_failed_tests_are_listed():
    log = LOG + "\n2026-11-04T21:33:24.0000000Z FAILED tests/unit/test_x.py::test_y - AssertionError"
    assert "  FAILED tests/unit/test_x.py::test_y - AssertionError" in rt.summarize(dict(RUN, conclusion="failure"), log)


def test_no_check_run_says_so():
    assert "No \"unit tests (no database)\" check run" in rt.summarize(None, "")


def test_the_latest_run_of_the_check_stands():
    old = dict(RUN, conclusion="cancelled", started_at="2026-11-03T00:00:00Z", id=0)
    other = dict(RUN, name="changes", started_at="2026-11-06T00:00:00Z", id=9)
    assert rt.latest_run([old, RUN, other])["id"] == 1


def test_a_long_log_is_cut_to_the_cap_and_keeps_its_header():
    log = "\n".join(f"line {i} " + "x" * 400 for i in range(2000))
    text = rt.summarize(RUN, log)
    assert len(text.encode("utf-8")) <= rt.MAX_BYTES + 2000
    assert text.startswith("CI's ")


def test_a_job_that_has_not_completed_has_no_log_to_read_and_says_so():
    text = rt.summarize(dict(RUN, status="in_progress", conclusion=None), "")
    assert "has not completed" in text and "pytest summary" not in text and "in_progress" in text


def test_a_log_that_cannot_be_read_is_said_not_raised(monkeypatch, tmp_path):
    calls = []

    def fake(path, raw=False):
        calls.append(path)
        if raw:
            raise SystemExit("[tests] gh api failed: HTTP 404")
        return '{"check_runs": [' + str(__import__("json").dumps(RUN)) + ']}'
    monkeypatch.setattr(rt, "gh_api", fake)
    out = tmp_path / "tests.txt"
    assert rt.main(["--repo", "o/r", "--head", "a" * 40, "--out", str(out)]) == 0
    assert "could not be read" in out.read_text(encoding="utf-8")


def test_a_running_job_is_not_asked_for_its_log(monkeypatch, tmp_path):
    seen = []

    def fake(path, raw=False):
        seen.append(raw)
        return '{"check_runs": [' + str(__import__("json").dumps(dict(RUN, status="in_progress", conclusion=None))) + ']}'
    monkeypatch.setattr(rt, "gh_api", fake)
    out = tmp_path / "tests.txt"
    assert rt.main(["--repo", "o/r", "--head", "a" * 40, "--out", str(out)]) == 0
    assert seen == [False] and "has not completed" in out.read_text(encoding="utf-8")
