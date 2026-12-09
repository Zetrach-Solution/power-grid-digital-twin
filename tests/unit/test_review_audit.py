"""The weekly audit of automatic approvals (governance/review_audit.py)."""
import ast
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
    body = rd.approval_body(5, {"head": SHA, "tier": "low: documents or tests only"})
    assert ra.auto_approvals([review(body=body)], SINCE) == [(5, SHA, "2026-12-02T10:00:00Z")]


def test_a_review_by_hand_without_the_marker_is_not_listed():
    assert ra.auto_approvals([review(body="looks fine")], SINCE) == []


def test_only_approvals_of_the_week_count():
    assert ra.auto_approvals([review(at="2026-11-20T00:00:00Z"), review(state="COMMENTED")], SINCE) == []


def test_a_marker_naming_another_head_than_the_approval_is_not_counted():
    assert ra.auto_approvals([review(commit="d" * 40)], SINCE) == []
    assert ra.auto_approvals([review(body=f"<!-- {rd.MARKER} pr=9 sha={SHA} -->")], SINCE) == []


def test_collect_reads_through_a_replaceable_fetch_and_skips_old_pull_requests():
    seen = []

    def fetch(repo, path):
        seen.append((repo, path))
        if path.startswith("/pulls?"):
            return [{"number": 5, "updated_at": "2026-12-01T00:00:00Z"}, {"number": 6, "updated_at": "2026-11-01T00:00:00Z"}]
        return [review(pr=5)]

    got = ra.collect("o/r", SINCE, fetch=fetch)
    assert [r["pr"] for r in got] == [5]
    assert [p for _, p in seen] == ["/pulls?state=all&sort=updated&direction=desc", "/pulls/5/reviews"]


def test_main_uses_the_module_fetch(monkeypatch, tmp_path):
    monkeypatch.setattr(ra, "fetch_pages", lambda repo, path: [])
    t, b = tmp_path / "t.txt", tmp_path / "b.md"
    assert ra.main(["--repo", "o/r", "--title-out", str(t), "--body-out", str(b), "--now", "2026-12-06T00:00:00Z"]) == 0
    assert "No pull request was approved" in b.read_text()


def test_pages_of_100_are_followed_with_the_token(monkeypatch):
    calls = []

    def call(method, url, auth, body=None):
        calls.append((method, url, auth))
        return [{"n": i} for i in range(100)] if url.endswith("page=1") else [{"n": 100}]

    worker = ra._worker()
    real = worker.Api
    monkeypatch.setattr(ra, "_worker", lambda: type("W", (), {"Api": staticmethod(lambda token, repo: real(token, repo, call=call))}))
    monkeypatch.setenv("GH_TOKEN", "tok")
    got = ra.fetch_pages("o/r", "/pulls?state=all")
    assert len(got) == 101
    assert [c[0] for c in calls] == ["GET", "GET"]
    assert calls[0][1].endswith("/repos/o/r/pulls?state=all&per_page=100&page=1") and calls[1][1].endswith("page=2")
    assert all(c[2] == "Bearer tok" for c in calls)


def test_no_token_is_an_error(monkeypatch):
    monkeypatch.delenv("GH_TOKEN", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    try:
        ra.fetch_pages("o/r", "/pulls")
    except SystemExit as e:
        assert "GH_TOKEN" in str(e)
    else:
        raise AssertionError("no error")


def test_no_gh_subprocess_is_left_in_the_file():
    tree = ast.parse((ROOT / "governance" / "review_audit.py").read_text(encoding="utf-8"))
    imported = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert "subprocess" not in imported
    assert not [n for n in ast.walk(tree) if isinstance(n, ast.Constant) and n.value == "gh"]


def test_render_lists_each_approval_and_an_empty_week_says_so():
    title, body = ra.render("o/r", [(5, SHA, "2026-12-02T10:00:00Z")], SINCE, "2026-12-06T00:00:00Z")
    assert title == "Audit: automatic approvals, 2026-11-29 to 2026-12-06" and f"| #5 | `{SHA}` |" in body
    assert "No pull request was approved" in ra.render("o/r", [], SINCE, "2026-12-06T00:00:00Z")[1]
