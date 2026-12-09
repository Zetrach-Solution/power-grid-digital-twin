from datetime import UTC, datetime

from governance import pipeline_health as ph

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)


def fake_get(routes):
    def get(path):
        for prefix, value in routes.items():
            if path.startswith(prefix):
                return value
        raise AssertionError(path)
    return get


def test_labelled_issue_with_no_run_is_a_breach_and_failed_run_too():
    routes = {
        "/actions/workflows": {"workflow_runs": [
            {"id": 9, "status": "completed", "conclusion": "failure", "display_title": "agent job for issue #8", "html_url": "u"}]},
        "/issues?labels": [{"number": 7, "updated_at": "2026-12-09T11:00:00Z"}, {"number": 8, "updated_at": "2026-12-09T11:00:00Z"}],
        "/issues/7/dependencies": [], "/issues/8/dependencies": [],
        "/pulls?state=open&head": [],
        "/issues/7/events": [], "/issues/8/events": [],
        "/rules": [], "/pulls?state=open&per_page": [],
    }
    found = ph.breaches(fake_get(routes), NOW)
    assert set(found) == {"1:7", "5:8"}


def test_body_says_no_breach_with_time():
    assert ph.body_of({}, NOW) == "No breach. Last check: 2026-12-09 12:00 UTC."
    assert "<!--key:1:7-->" in ph.body_of({"1:7": "x"}, NOW)
