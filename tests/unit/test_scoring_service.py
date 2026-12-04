"""orchestration/scoring_service.py's own logic (IWA-147, decision 0019 phase 0): the
parts that do not need the database. load_truth()/iter_scored()/cv_rmse() are
dt/validate's own and are covered there; this file only proves the estimate-from-file
reader produces the shape those functions expect, and that the service's own
bookkeeping (hashing, column checks, the national summary) is correct.
"""
import importlib.util
import pathlib
import shutil
import tempfile

import pandas as pd
import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("scoring_service", REPO / "orchestration" / "scoring_service.py")
svc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(svc)


@pytest.fixture
def short_tmp_path():
    """A short temp directory, not pytest's own `tmp_path` (review of Zetrach-Solution/power-grid-dt-history#116): `tmp_path`
    nests under `pytest-of-<user>/pytest-<N>/<this test's own, fairly long, name>0/`,
    and MLflow's own store adds further segments on top of whatever root it is given --
    comfortably over Windows' 260-character path limit from a normal local pytest run,
    even for a test that never touches an artifact (the sqlite db file and MLflow's
    default local artifact root are both under the tracking root). CI is Linux, so this
    passed there; it bit a reviewer's own deeper local scratch path.

    `tempfile.mkdtemp()` with no `dir=` (review of Zetrach-Solution/power-grid-dt-history#121, second note): a hard-coded
    `C:/tmp` with a fallback to the very default temp dir that originally failed defeats
    the fix on any machine without a `C:/tmp`. `mkdtemp()`'s own default root is already
    short by construction on every platform -- it's pytest's *own* nesting on top of
    that root which was ever the problem, not the root itself, so a bare `mkdtemp()`
    sidesteps that nesting without hard-coding anything."""
    root = pathlib.Path(tempfile.mkdtemp())
    try:
        yield root
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_content_hash_matches_hashlibs_own_sha256(tmp_path):
    p = tmp_path / "x.bin"
    p.write_bytes(b"pgdt" * 500_000)   # bigger than the 1 MiB read chunk, so it streams
    import hashlib
    assert svc.content_hash(p) == hashlib.sha256(b"pgdt" * 500_000).hexdigest()


def test_content_hash_differs_for_different_content(tmp_path):
    a, b = tmp_path / "a.bin", tmp_path / "b.bin"
    a.write_bytes(b"one")
    b.write_bytes(b"two")
    assert svc.content_hash(a) != svc.content_hash(b)


def _write_estimate(tmp_path, rows, extra_cols=()):
    df = pd.DataFrame(rows, columns=["run_id", "utility", "station_id", "ts", "demand_net_mw",
                                     *extra_cols])
    p = tmp_path / "estimate.parquet"
    df.to_parquet(p)
    return p


def test_check_estimate_columns_passes_a_well_shaped_file(tmp_path):
    p = _write_estimate(tmp_path, [("r1", "TEPCO", "k1", "2024-04-01 00:00:00+09", 1.0)])
    svc.check_estimate_columns(p)   # must not raise


def test_check_estimate_columns_refuses_a_missing_column(tmp_path):
    df = pd.DataFrame({"run_id": ["r1"], "utility": ["TEPCO"], "ts": ["2024-04-01 00:00:00+09"]})
    p = tmp_path / "bad.parquet"
    df.to_parquet(p)
    with pytest.raises(svc.ScoringError, match="station_id"):
        svc.check_estimate_columns(p)


def test_load_estimate_from_file_matches_load_estimates_shape(tmp_path):
    """The wide frame load_estimate_from_file() builds must have the same shape
    load_estimate() (dt/validate/station_scores.py) would: index = IDX (every FY2024
    hour), columns = station key. iter_scored() and cv_rmse() only ever see this shape,
    whichever loader produced it."""
    rows = [
        ("r1", "TEPCO", "k1", "2024-04-01 00:00:00+09", 10.0),
        ("r1", "TEPCO", "k1", "2024-04-01 01:00:00+09", 11.0),
        ("r1", "TEPCO", "k2", "2024-04-01 00:00:00+09", 5.0),
        ("r1", "KANSAI", "k1", "2024-04-01 00:00:00+09", 99.0),   # a different area, ignored
    ]
    p = _write_estimate(tmp_path, rows)
    ew = svc.load_estimate_from_file(p, "TEPCO")
    assert list(ew.index) == list(svc.IDX)
    assert set(ew.columns) == {"k1", "k2"}
    assert ew.loc[svc.IDX[0], "k1"] == 10.0
    assert ew.loc[svc.IDX[1], "k1"] == 11.0
    assert pd.isna(ew.loc[svc.IDX[1], "k2"])   # k2 has no row for that hour


def test_load_estimate_from_file_returns_none_for_an_absent_utility(tmp_path):
    p = _write_estimate(tmp_path, [("r1", "TEPCO", "k1", "2024-04-01 00:00:00+09", 1.0)])
    assert svc.load_estimate_from_file(p, "KYUSHU") is None


def test_national_summary_is_median_based_on_the_tepco_basis():
    df = pd.DataFrame([
        dict(area="TEPCO", station_key="a", n_hours=8000, ape=10.0, r=0.9, mq="station", cv_rmse=20.0),
        dict(area="TEPCO", station_key="b", n_hours=8000, ape=30.0, r=0.7, mq="partial", cv_rmse=40.0),
        dict(area="TEPCO", station_key="c", n_hours=8000, ape=None, r=None, mq="partial", cv_rmse=None),
        dict(area="KANSAI", station_key="d", n_hours=8000, ape=1.0, r=0.1, mq="station", cv_rmse=1.0),
    ])
    s = svc.national_summary(df)
    assert s["station_basis"] == "TEPCO"
    # only a, b count: c has no ape/r/cv_rmse (NaN, ignored by median), KANSAI is out of basis
    assert s["n"] == 3            # n counts included rows (mq in station/partial), NaNs included
    assert s["ape_median"] == 20.0
    assert s["r_median"] == 0.8
    assert s["cv_rmse_median"] == 30.0


def test_national_summary_can_take_a_different_basis():
    df = pd.DataFrame([dict(area="KANSAI", station_key="d", n_hours=8000, ape=1.0, r=0.1,
                            mq="station", cv_rmse=1.0)])
    s = svc.national_summary(df, basis="KANSAI")
    assert s["station_basis"] == "KANSAI" and s["n"] == 1


def test_national_summary_refuses_an_empty_basis():
    df = pd.DataFrame([dict(area="KANSAI", station_key="d", n_hours=8000, ape=1.0, r=0.1,
                            mq="station", cv_rmse=1.0)])
    with pytest.raises(svc.ScoringError, match="no scored stations"):
        svc.national_summary(df, basis="TOHOKU")


def test_refuses_the_frozen_container(monkeypatch):
    monkeypatch.setenv("DT_DB_CONTAINER", "frozen_baseline")
    with pytest.raises(svc.ScoringError, match="frozen baseline"):
        svc._refuse_frozen()


def test_does_not_refuse_the_live_container(monkeypatch):
    monkeypatch.setenv("DT_DB_CONTAINER", "pgdt-db")
    svc._refuse_frozen()   # must not raise


def test_refuses_a_dsn_naming_the_frozen_ports_own_port(monkeypatch):
    """Review of Zetrach-Solution/power-grid-dt-history#116: DT_DB_CONTAINER alone missed the DSN route — dt/db/client.py
    connects through DT_DSN when it is set, regardless of DT_DB_CONTAINER's value."""
    monkeypatch.delenv("DT_DB_CONTAINER", raising=False)
    monkeypatch.setenv("DT_DSN", "postgresql://postgres@localhost:55432/lab_database")
    with pytest.raises(svc.ScoringError, match="frozen baseline"):
        svc._refuse_frozen()


def test_does_not_refuse_a_dsn_naming_the_live_port(monkeypatch):
    monkeypatch.delenv("DT_DB_CONTAINER", raising=False)
    monkeypatch.setenv("DT_DSN", "postgresql://postgres@localhost:5432/lab_database")
    svc._refuse_frozen()   # must not raise


def test_does_not_refuse_when_neither_is_set(monkeypatch):
    monkeypatch.delenv("DT_DB_CONTAINER", raising=False)
    monkeypatch.delenv("DT_DSN", raising=False)
    svc._refuse_frozen()   # must not raise


def test_refuses_a_keyword_value_dsn_naming_the_frozen_port(monkeypatch):
    monkeypatch.delenv("DT_DB_CONTAINER", raising=False)
    monkeypatch.setenv("DT_DSN", "host=localhost port=55432 dbname=lab_database user=postgres")
    with pytest.raises(svc.ScoringError, match="frozen baseline"):
        svc._refuse_frozen()


def test_refuses_the_frozen_port_with_no_database_named_in_a_keyword_value_dsn(monkeypatch):
    """Must-fix, review of Zetrach-Solution/power-grid-dt-history#121: requiring the database name too (a conjunction) was a
    regression, not a strengthening. With no database named, libpq takes it from
    PGDATABASE or the connecting user's own name — this DSN can still land on the
    frozen cluster, so it must still be refused on the port alone."""
    monkeypatch.delenv("DT_DB_CONTAINER", raising=False)
    monkeypatch.setenv("DT_DSN", "host=localhost port=55432 user=postgres")
    with pytest.raises(svc.ScoringError, match="frozen baseline"):
        svc._refuse_frozen()


def test_refuses_the_frozen_port_with_no_database_named_in_a_uri_dsn(monkeypatch):
    """Same must-fix, the URI form the reviewer's second probe used."""
    monkeypatch.delenv("DT_DB_CONTAINER", raising=False)
    monkeypatch.setenv("DT_DSN", "postgresql://postgres@localhost:55432")
    with pytest.raises(svc.ScoringError, match="frozen baseline"):
        svc._refuse_frozen()


def test_refuses_the_frozen_port_even_with_an_unrelated_database_name(monkeypatch):
    """The port is what actually distinguishes the frozen cluster (CLAUDE.md); a
    different database name at that port does not make it safe to read from."""
    monkeypatch.delenv("DT_DB_CONTAINER", raising=False)
    monkeypatch.setenv("DT_DSN", "postgresql://postgres@localhost:55432/some_other_database")
    with pytest.raises(svc.ScoringError, match="frozen baseline"):
        svc._refuse_frozen()


def test_does_not_refuse_when_55432_is_only_a_substring_elsewhere_in_the_dsn(monkeypatch):
    monkeypatch.delenv("DT_DB_CONTAINER", raising=False)
    monkeypatch.setenv("DT_DSN", "postgresql://postgres:hunter55432two@localhost:5432/lab_database")
    svc._refuse_frozen()   # must not raise: 55432 is only ever a substring of the password here


def test_dsn_port_and_dbname_parses_a_uri():
    assert svc._dsn_port_and_dbname("postgresql://postgres@localhost:55432/lab_database") == ("55432", "lab_database")


def test_dsn_port_and_dbname_parses_keyword_value_form():
    assert svc._dsn_port_and_dbname("host=localhost port=55432 dbname=lab_database") == ("55432", "lab_database")


def test_dsn_port_and_dbname_parses_quoted_keyword_value_form():
    assert svc._dsn_port_and_dbname("host=localhost port='55432' dbname='lab_database'") == ("55432", "lab_database")


def test_dsn_port_and_dbname_is_none_for_missing_fields():
    assert svc._dsn_port_and_dbname("host=localhost") == (None, None)


# ── the idempotency key must not paper over a dirty scorer (review of Zetrach-Solution/power-grid-dt-history#116) ──

def test_log_to_mlflow_refuses_a_dirty_scorer(short_tmp_path):
    """The idempotency key is (estimate hash, scorer commit, service commit); the
    commit does not move while dt/validate is dirty, so a run recorded against dirty
    code would be reused later under whatever commit eventually lands — a result
    nobody could reproduce standing in for one the code doesn't currently match.
    Chose refusal over adding dirtiness to the key: a dirty scoring is for a quick
    local check, never a recorded one."""
    tmp_path = short_tmp_path
    tracking_uri = f"sqlite:///{tmp_path / 'mlflow.db'}"
    p = tmp_path / "x.parquet"
    p.write_bytes(b"x")
    summary = {"station_basis": "TEPCO", "n": 1, "ape_median": 1.0, "r_median": 1.0, "cv_rmse_median": 1.0}
    with pytest.raises(svc.ScoringError, match="dt/validate is dirty"):
        svc.log_to_mlflow(tracking_uri, "run", p, summary, "c" * 40, True, "d" * 40, False)


def test_log_to_mlflow_refuses_a_missing_scorer_commit(short_tmp_path):
    """The same provenance hole as the dirty-scorer case, from the other side (review of
    Zetrach-Solution/power-grid-dt-history#116): dt_validate_commit() can return None (git log failed, or found nothing), and
    a run recorded with no scorer commit at all could never be told apart from any
    other later, nor safely reused. Checked before the dirty check, since indexing a
    None commit for the dirty message would raise its own, more confusing error."""
    tmp_path = short_tmp_path
    tracking_uri = f"sqlite:///{tmp_path / 'mlflow.db'}"
    p = tmp_path / "x.parquet"
    p.write_bytes(b"x")
    summary = {"station_basis": "TEPCO", "n": 1, "ape_median": 1.0, "r_median": 1.0, "cv_rmse_median": 1.0}
    with pytest.raises(svc.ScoringError, match="commit could not be determined"):
        svc.log_to_mlflow(tracking_uri, "run", p, summary, None, False, "d" * 40, False)
    with pytest.raises(svc.ScoringError, match="commit could not be determined"):
        svc.log_to_mlflow(tracking_uri, "run", p, summary, "", True, "d" * 40, False)   # empty, and dirty too


def test_log_to_mlflow_refuses_a_dirty_service(short_tmp_path):
    """IWA-155, the same refusal as a dirty dt/validate, for the scoring service's own
    tree: a run recorded against an uncommitted scoring_service.py would be reused
    later under whatever commit eventually lands there."""
    tmp_path = short_tmp_path
    tracking_uri = f"sqlite:///{tmp_path / 'mlflow.db'}"
    p = tmp_path / "x.parquet"
    p.write_bytes(b"x")
    summary = {"station_basis": "TEPCO", "n": 1, "ape_median": 1.0, "r_median": 1.0, "cv_rmse_median": 1.0}
    with pytest.raises(svc.ScoringError, match="scoring_service.py is dirty"):
        svc.log_to_mlflow(tracking_uri, "run", p, summary, "c" * 40, False, "d" * 40, True)


def test_log_to_mlflow_refuses_a_missing_service_commit(short_tmp_path):
    """IWA-155, the same refusal as a missing dt/validate commit, for the scoring
    service's own tree."""
    tmp_path = short_tmp_path
    tracking_uri = f"sqlite:///{tmp_path / 'mlflow.db'}"
    p = tmp_path / "x.parquet"
    p.write_bytes(b"x")
    summary = {"station_basis": "TEPCO", "n": 1, "ape_median": 1.0, "r_median": 1.0, "cv_rmse_median": 1.0}
    with pytest.raises(svc.ScoringError, match="commit could not be determined"):
        svc.log_to_mlflow(tracking_uri, "run", p, summary, "c" * 40, False, None, False)
    with pytest.raises(svc.ScoringError, match="commit could not be determined"):
        svc.log_to_mlflow(tracking_uri, "run", p, summary, "c" * 40, False, "", True)


def test_log_to_mlflow_records_a_clean_scorer(short_tmp_path):
    """The experiment's artifact_location is created explicitly under short_tmp_path
    (review of Zetrach-Solution/power-grid-dt-history#121, first note): left to MLflow's own default, a fresh sqlite-backed
    experiment's artifact root is `./mlruns/<experiment_id>` relative to the current
    working directory, not the tracking root -- so a real test run would leave an
    `mlruns/` behind in whatever directory pytest was invoked from, run after run."""
    import mlflow
    tmp_path = short_tmp_path
    tracking_uri = f"sqlite:///{tmp_path / 'mlflow.db'}"
    mlflow.set_tracking_uri(tracking_uri)
    mlflow.create_experiment(svc.EXPERIMENT_NAME, artifact_location=(tmp_path / "mlartifacts").as_uri())
    p = tmp_path / "x.parquet"
    p.write_bytes(b"x")
    summary = {"station_basis": "TEPCO", "n": 1, "ape_median": 1.0, "r_median": 1.0, "cv_rmse_median": 1.0}
    run_id = svc.log_to_mlflow(tracking_uri, "run", p, summary, "c" * 40, False, "d" * 40, False)
    mlflow.set_tracking_uri(tracking_uri)
    run = mlflow.get_run(run_id)
    assert run.data.params["scorer_dirty"] == "False"
    assert run.data.params["service_commit"] == "d" * 40
    assert run.data.params["service_dirty"] == "False"


# ── IWA-155: the reuse key must see a change in the scoring service itself ──

def test_find_existing_run_does_not_match_a_different_service_commit(short_tmp_path):
    """The defect this whole ticket is about: a run logged under one service commit
    must not be found by find_existing_run() for a different one, even with the same
    estimate hash and the same dt/validate commit -- otherwise a change to
    scoring_service.py (its DSN parsing, its frozen-database guard, anything) is
    invisible to the idempotency key, and a stale run gets reused with a label
    claiming nothing changed."""
    import mlflow
    tmp_path = short_tmp_path
    tracking_uri = f"sqlite:///{tmp_path / 'mlflow.db'}"
    mlflow.set_tracking_uri(tracking_uri)
    mlflow.create_experiment(svc.EXPERIMENT_NAME, artifact_location=(tmp_path / "mlartifacts").as_uri())
    p = tmp_path / "x.parquet"
    p.write_bytes(b"x")
    summary = {"station_basis": "TEPCO", "n": 1, "ape_median": 1.0, "r_median": 1.0, "cv_rmse_median": 1.0}
    sha = svc.content_hash(p)
    svc.log_to_mlflow(tracking_uri, "run", p, summary, "c" * 40, False, "d" * 40, False)

    # same estimate, same dt/validate commit, DIFFERENT service commit: must not be found
    assert svc.find_existing_run(tracking_uri, sha, "c" * 40, "e" * 40) is None
    # the exact triple that was logged: must be found
    found = svc.find_existing_run(tracking_uri, sha, "c" * 40, "d" * 40)
    assert found is not None
    assert found.data.params["service_commit"] == "d" * 40


def test_find_existing_run_does_not_match_a_run_tagged_superseded(short_tmp_path):
    """Must-fix, second review of Zetrach-Solution/power-grid-dt-history#121: superseding a run is only a real exclusion if
    find_existing_run() actually honors the tag. A run's own commit can be perfectly
    valid and exactly the triple being searched for -- that is precisely the case
    supersede exists for, since IWA-155's two runs were tagged rather than deleted so
    the record is never edited. Without this, the very next matching rerun would find
    the tagged run again and print "reused" for a run deliberately retired."""
    import mlflow
    tmp_path = short_tmp_path
    tracking_uri = f"sqlite:///{tmp_path / 'mlflow.db'}"
    mlflow.set_tracking_uri(tracking_uri)
    mlflow.create_experiment(svc.EXPERIMENT_NAME, artifact_location=(tmp_path / "mlartifacts").as_uri())
    p = tmp_path / "x.parquet"
    p.write_bytes(b"x")
    summary = {"station_basis": "TEPCO", "n": 1, "ape_median": 1.0, "r_median": 1.0, "cv_rmse_median": 1.0}
    sha = svc.content_hash(p)
    run_id = svc.log_to_mlflow(tracking_uri, "run", p, summary, "c" * 40, False, "d" * 40, False)

    # found before it is retired
    assert svc.find_existing_run(tracking_uri, sha, "c" * 40, "d" * 40) is not None

    client = mlflow.MlflowClient()
    client.set_tag(run_id, "superseded", "true")

    # the exact same, otherwise-matching triple must no longer be found
    assert svc.find_existing_run(tracking_uri, sha, "c" * 40, "d" * 40) is None


def test_find_existing_run_still_matches_an_untagged_run(short_tmp_path):
    """The exclusion must not swallow the common case: a run with no superseded tag at
    all (every run before IWA-155's supersede convention existed, and every ordinary
    fresh run since) must still be found."""
    import mlflow
    tmp_path = short_tmp_path
    tracking_uri = f"sqlite:///{tmp_path / 'mlflow.db'}"
    mlflow.set_tracking_uri(tracking_uri)
    mlflow.create_experiment(svc.EXPERIMENT_NAME, artifact_location=(tmp_path / "mlartifacts").as_uri())
    p = tmp_path / "x.parquet"
    p.write_bytes(b"x")
    summary = {"station_basis": "TEPCO", "n": 1, "ape_median": 1.0, "r_median": 1.0, "cv_rmse_median": 1.0}
    sha = svc.content_hash(p)
    svc.log_to_mlflow(tracking_uri, "run", p, summary, "c" * 40, False, "d" * 40, False)
    found = svc.find_existing_run(tracking_uri, sha, "c" * 40, "d" * 40)
    assert found is not None
    assert "superseded" not in found.data.tags


def test_refuse_missing_commits_raises_for_either_missing_commit():
    with pytest.raises(svc.ScoringError, match="dt/validate's own git commit"):
        svc.refuse_missing_commits(None, "d" * 40)
    with pytest.raises(svc.ScoringError, match="dt/validate's own git commit"):
        svc.refuse_missing_commits("", "d" * 40)
    with pytest.raises(svc.ScoringError, match="this file's own git commit"):
        svc.refuse_missing_commits("c" * 40, None)
    with pytest.raises(svc.ScoringError, match="this file's own git commit"):
        svc.refuse_missing_commits("c" * 40, "")


def test_refuse_missing_commits_does_not_raise_when_both_are_present():
    svc.refuse_missing_commits("c" * 40, "d" * 40)   # must not raise
