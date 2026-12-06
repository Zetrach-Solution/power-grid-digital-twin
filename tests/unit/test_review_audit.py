"""The weekly audit of automatic approvals (governance/review_audit.py)."""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "governance"))
import review_audit as ra  # noqa: E402
import review_decision as rd  # noqa: E402

SHA = "c" * 40
SINCE = "2026-11-29T00:00:00Z"


def review(pr=5, sha=SHA, state="APPROVED", at="2026-12-02T10:00:00Z", body=None, commit=None):
    body = f"x\n<!-- {rd.MARKER} pr={pr} sha={sha} -->" if body is None else body
    return {"pr": pr, "state": state, "body": body, "submitted_at": at, "commit_id": commit or sha}


def test_the_approval_the_decision_writes_is_found():
    body = rd.approval_body(5, {"head": SHA})
    assert ra.auto_approvals([review(body=body)], SINCE) == [(5, SHA, "2026-12-02T10:00:00Z")]


def test_a_review_by_hand_without_the_marker_is_not_listed():
    assert ra.auto_approvals([review(body="looks fine")], SINCE) == []


def test_only_approvals_of_the_week_count():
    assert ra.auto_approvals([review(at="2026-11-20T00:00:00Z"), review(state="COMMENTED")], SINCE) == []


def test_a_marker_naming_another_head_than_the_approval_is_not_counted():
    assert ra.auto_approvals([review(commit="d" * 40)], SINCE) == []
    assert ra.auto_approvals([review(body=f"<!-- {rd.MARKER} pr=9 sha={SHA} -->")], SINCE) == []


def test_render_lists_each_approval_and_an_empty_week_says_so():
    title, body = ra.render("o/r", [(5, SHA, "2026-12-02T10:00:00Z")], SINCE, "2026-12-06T00:00:00Z")
    assert title == "Audit: automatic approvals, 2026-11-29 to 2026-12-06" and f"| #5 | `{SHA}` |" in body
    assert "No pull request was approved" in ra.render("o/r", [], SINCE, "2026-12-06T00:00:00Z")[1]
