"""orchestration/weekly_compare.py (IWA-147, decision 0019 phase 0): the registry, the
comparison table, and the two must-fixes from the reviewer's review of IWA-147 —
truth never escapes through a failure path, and the baseline is always named by an
immutable reference, never "latest".
"""
import importlib.util
import pathlib
import shutil
import tempfile

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("weekly_compare", REPO / "orchestration" / "weekly_compare.py")
wc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wc)
svc = wc.svc


def _row(name, role, run_id="r0", sha="a" * 64, commit="c" * 40, service_commit="d" * 40, **metrics):
    base = dict(station_basis="TEPCO", n=1249, ape_median=20.0, r_median=0.8,
               cv_rmse_median=40.0, run_id=run_id, estimate_sha256=sha, scorer_commit=commit,
               service_commit=service_commit)
    base.update(metrics)
    return name, role, base, False


# ── the registry ─────────────────────────────────────────────────────────────

def test_load_registry_reads_the_real_file():
    baseline, candidates = wc.load_registry()
    assert baseline == "v6.5"
    assert candidates[baseline]["role"] == "baseline"
    assert "v6.6" in candidates


def test_load_registry_refuses_a_baseline_not_among_the_candidates(tmp_path):
    p = tmp_path / "reg.yaml"
    p.write_text("baseline: ghost\ncandidates:\n  v6.5:\n    role: baseline\n    path: /x\n", encoding="utf-8")
    with pytest.raises(wc.CandidateFailure, match="is not among the candidates"):
        wc.load_registry(p)


def test_load_registry_refuses_a_baseline_whose_own_role_is_not_baseline(tmp_path):
    p = tmp_path / "reg.yaml"
    p.write_text("baseline: v6.5\ncandidates:\n  v6.5:\n    role: candidate\n    path: /x\n", encoding="utf-8")
    with pytest.raises(wc.CandidateFailure, match="own role is not"):
        wc.load_registry(p)


# ── must-fix 1 (review of IWA-147): nothing leaks on a failure path ─────────

def test_score_one_reports_a_missing_file_without_a_traceback(tmp_path):
    with pytest.raises(wc.CandidateFailure) as e:
        wc.score_one("ghost", {"path": str(tmp_path / "absent.parquet")}, "http://127.0.0.1:1")
    assert "file not found" in str(e.value)


def test_score_one_strips_the_original_exception_text(tmp_path, monkeypatch):
    """The reviewer's demonstration shape: an underlying failure whose own message quotes
    truth-looking numbers. score_one() must not repeat them anywhere in what it raises."""
    p = tmp_path / "x.parquet"
    p.write_bytes(b"not a real parquet file")
    secret_truth_value = "184.375"   # stands in for a truth-derived number
    monkeypatch.setattr(svc, "content_hash", lambda path: "a" * 64)
    monkeypatch.setattr(svc, "dt_validate_commit", lambda: ("c" * 40, False))
    monkeypatch.setattr(svc, "find_existing_run", lambda *a, **k: None)

    def fake_score_file(path):
        raise ValueError(f"station k1: truth mean {secret_truth_value} MW outside expected range")

    monkeypatch.setattr(svc, "score_file", fake_score_file)
    with pytest.raises(wc.CandidateFailure) as e:
        wc.score_one("v6.5", {"path": str(p)}, "http://127.0.0.1:1")
    msg = str(e.value)
    assert secret_truth_value not in msg
    assert "ValueError" in msg   # the type is fine to keep; the content is not
    assert "detail withheld" in msg


def test_score_one_passes_through_scoring_services_own_errors_verbatim(tmp_path, monkeypatch):
    """scoring_service.ScoringError is hand-written by this codebase, never a library's,
    so it is safe to keep — unlike an arbitrary underlying exception."""
    p = tmp_path / "x.parquet"
    p.write_bytes(b"x")
    monkeypatch.setattr(svc, "content_hash", lambda path: "a" * 64)
    monkeypatch.setattr(svc, "dt_validate_commit", lambda: ("c" * 40, True))
    monkeypatch.setattr(svc, "find_existing_run", lambda *a, **k: None)
    monkeypatch.setattr(svc, "score_file", lambda path: (None, None))
    monkeypatch.setattr(svc, "national_summary", lambda df: {})

    def fake_log(*a, **k):
        raise svc.ScoringError("[scoring_service] refusing to record a run: dt/validate is dirty")

    monkeypatch.setattr(svc, "log_to_mlflow", fake_log)
    with pytest.raises(wc.CandidateFailure, match="dirty"):
        wc.score_one("v6.5", {"path": str(p)}, "http://127.0.0.1:1")


def test_score_one_forces_a_rescore_when_the_service_commit_changes(tmp_path, monkeypatch):
    """IWA-155: the reuse key must see a change in the scoring service itself, not only
    in dt/validate. A rerun where find_existing_run() can no longer find a match --
    because scoring_service.py's own commit moved -- must fall through to a fresh score
    and log the new service_commit, not silently reuse the old run."""
    p = tmp_path / "x.parquet"
    p.write_bytes(b"x")
    monkeypatch.setattr(svc, "content_hash", lambda path: "a" * 64)
    monkeypatch.setattr(svc, "dt_validate_commit", lambda: ("c" * 40, False))
    monkeypatch.setattr(svc, "service_commit", lambda: ("new_service_sha", False))
    seen = {}

    def fake_find(tracking_uri, sha, commit, svc_commit):
        seen["find_args"] = (sha, commit, svc_commit)
        return None   # the old run was logged under a different service commit

    monkeypatch.setattr(svc, "find_existing_run", fake_find)
    monkeypatch.setattr(svc, "score_file", lambda path: (None, None))
    monkeypatch.setattr(svc, "national_summary", lambda df: {"station_basis": "TEPCO", "n": 1,
                                                             "ape_median": 1.0, "r_median": 1.0,
                                                             "cv_rmse_median": 1.0})

    def fake_log(tracking_uri, name, path, summary, commit, dirty, svc_commit, svc_dirty):
        seen["log_svc_commit"] = svc_commit
        return "new-run-id"

    monkeypatch.setattr(svc, "log_to_mlflow", fake_log)
    summary, reused = wc.score_one("v6.5", {"path": str(p)}, "http://127.0.0.1:1")
    assert seen["find_args"] == ("a" * 64, "c" * 40, "new_service_sha")
    assert seen["log_svc_commit"] == "new_service_sha"
    assert reused is False
    assert summary["service_commit"] == "new_service_sha"


def test_score_one_refuses_a_missing_commit_before_querying_for_reuse(tmp_path, monkeypatch):
    """Must-fix, second review of Zetrach-Solution/power-grid-dt-history#121: a guard placed after the thing it protects is
    not a guard. find_existing_run() itself refuses nothing on a missing commit, so
    score_one() must refuse before calling it -- proven here by making find_existing_run
    itself raise if it is ever called at all."""
    p = tmp_path / "x.parquet"
    p.write_bytes(b"x")
    monkeypatch.setattr(svc, "content_hash", lambda path: "a" * 64)
    monkeypatch.setattr(svc, "dt_validate_commit", lambda: (None, False))   # git log failed
    monkeypatch.setattr(svc, "service_commit", lambda: ("d" * 40, False))

    def must_not_be_called(*a, **k):
        raise AssertionError("find_existing_run() must not be called with an untrustworthy commit")

    monkeypatch.setattr(svc, "find_existing_run", must_not_be_called)
    with pytest.raises(wc.CandidateFailure, match="commit could not be determined"):
        wc.score_one("v6.5", {"path": str(p)}, "http://127.0.0.1:1")


def test_score_one_does_not_chain_the_original_exception(tmp_path, monkeypatch):
    """__cause__ must be empty too — a formatter that walks the exception chain (not just
    str()) must find nothing left to print from the original failure."""
    p = tmp_path / "x.parquet"
    p.write_bytes(b"x")
    monkeypatch.setattr(svc, "content_hash", lambda path: "a" * 64)
    monkeypatch.setattr(svc, "dt_validate_commit", lambda: ("c" * 40, False))
    monkeypatch.setattr(svc, "find_existing_run", lambda *a, **k: None)
    monkeypatch.setattr(svc, "score_file", lambda path: (_ for _ in ()).throw(RuntimeError("truth=999.0")))
    with pytest.raises(wc.CandidateFailure) as e:
        wc.score_one("v6.5", {"path": str(p)}, "http://127.0.0.1:1")
    assert e.value.__cause__ is None
    assert "999.0" not in str(e.value)


# ── must-fix 2 (review of IWA-147): the baseline is named by an immutable reference ──

def test_render_summary_names_the_baseline_by_its_mlflow_run_id():
    rows = [_row("v6.5", "baseline", run_id="run-abc123"), _row("v6.6", "candidate", run_id="run-def456")]
    body = wc.render_summary("v6.5", rows, [], "2026-09-17 00:00")
    assert "run-abc123" in body
    assert "latest" not in body.lower()


def test_render_summary_gives_a_provenance_line_per_candidate_with_hash_and_commit():
    rows = [_row("v6.5", "baseline", sha="a" * 64, commit="c" * 40)]
    body = wc.render_summary("v6.5", rows, [], "2026-09-17 00:00")
    assert ("a" * 12) in body
    assert ("c" * 12) in body


def test_render_summary_states_the_scoring_services_own_commit_too(monkeypatch):
    """IWA-155: dt/validate's commit alone let a change in the scoring service itself
    hide behind an unmoved provenance line. The service's own commit must be visible
    too, distinctly from dt/validate's."""
    rows = [_row("v6.5", "baseline", sha="a" * 64, commit="c" * 40, service_commit="e" * 40)]
    body = wc.render_summary("v6.5", rows, [], "2026-09-17 00:00")
    assert ("e" * 12) in body


def test_render_summary_computes_deltas_against_the_baseline():
    rows = [_row("v6.5", "baseline", ape_median=22.3, r_median=0.786, cv_rmse_median=42.1),
           _row("v6.6", "candidate", ape_median=19.7, r_median=0.785, cv_rmse_median=37.0)]
    body = wc.render_summary("v6.5", rows, [], "2026-09-17 00:00")
    assert "-2.6" in body
    assert "-5.1" in body


def test_render_summary_lists_failures_by_name_and_reason():
    body = wc.render_summary("v6.5", [_row("v6.5", "baseline")], ["v6.6: file not found: /x"], "t")
    assert "v6.6: file not found: /x" in body
    assert "Skipped, not silently" in body


# ── the summary is recorded in MLflow before a Linear post is even attempted ──

def test_log_summary_artifact_records_the_body_as_an_mlflow_artifact():
    """The project lead's ruling (2026-09-17): LINEAR_API_KEY doesn't exist on this host
    yet, so the weekly run must still be useful without it. Verified against a real,
    local MLflow store (a temp sqlite file), not mocked, since this is exactly the
    guarantee that must hold.

    A short temp root, not pytest's own `tmp_path` (review of Zetrach-Solution/power-grid-dt-history#116): `tmp_path` nests
    under `pytest-of-<user>/pytest-<N>/<this test's own, fairly long, name>0/`, and
    MLflow's artifact path adds its own experiment/run/artifact segments on top —
    comfortably over Windows' 260-character path limit from a normal pytest run,
    though not from a short CI path, which is why this passed there and would still
    fail for someone running it locally. `mkdtemp()` with no `dir=` (review of Zetrach-Solution/power-grid-dt-history#121,
    second note): a hard-coded `C:/tmp` with a fallback to the very default temp dir
    that originally failed defeats the fix on a machine with no `C:/tmp` -- `mkdtemp()`'s
    own default root is already short; pytest's nesting on top of it was the problem.

    The experiment is created explicitly with its `artifact_location` under `root`
    (review of Zetrach-Solution/power-grid-dt-history#121, first note), rather than left to MLflow's own default -- which,
    for a fresh sqlite-backed experiment, is `./mlruns/<experiment_id>` relative to
    the **current working directory**, not the tracking root. Left to that default,
    every test run using a real MLflow store leaves an `mlruns/` behind in whatever
    directory pytest was invoked from -- gitignored, so it doesn't reach a commit, but
    the working tree still accumulates it run after run."""
    import mlflow
    root = pathlib.Path(tempfile.mkdtemp())
    try:
        tracking_uri = f"sqlite:///{root / 'mlflow.db'}"
        mlflow.set_tracking_uri(tracking_uri)
        mlflow.create_experiment(wc.WEEKLY_EXPERIMENT_NAME, artifact_location=(root / "mlartifacts").as_uri())
        run_id = wc.log_summary_artifact(tracking_uri, "2026-09-17 09:00", "### hello\nworld\n")
        mlflow.set_tracking_uri(tracking_uri)
        client = mlflow.MlflowClient()
        local = client.download_artifacts(run_id, "summary.md", str(root))
        assert pathlib.Path(local).read_text(encoding="utf-8") == "### hello\nworld\n"
    finally:
        shutil.rmtree(root, ignore_errors=True)


# ── an MLflow outage must not also cost the Linear post (review of Zetrach-Solution/power-grid-dt-history#116) ────

def test_main_still_posts_to_linear_when_mlflow_is_unreachable(monkeypatch):
    posted = {}

    monkeypatch.setattr(wc, "load_registry", lambda path: ("v6.5", {
        "v6.5": {"role": "baseline", "path": "/x/v6.5.parquet"}}))
    monkeypatch.setattr(wc, "score_one", lambda name, entry, uri: (
        {"station_basis": "TEPCO", "n": 1, "ape_median": 1.0, "r_median": 1.0, "cv_rmse_median": 1.0,
         "run_id": "r0", "estimate_sha256": "a" * 64, "scorer_commit": "c" * 40,
         "service_commit": "d" * 40}, False))

    def fake_log_summary_artifact(*a, **k):
        raise ConnectionError("MLflow is unreachable")

    def fake_post_comment(issue, body):
        posted["issue"], posted["body"] = issue, body
        return "comment-1"

    monkeypatch.setattr(wc, "log_summary_artifact", fake_log_summary_artifact)
    monkeypatch.setattr(wc, "post_comment", fake_post_comment)

    rc = wc.main(["--tracking-uri", "http://127.0.0.1:1"])
    assert posted.get("issue") == wc.DEFAULT_ISSUE   # the post still happened
    assert rc == 1   # still fails loudly overall: the MLflow record is missing
