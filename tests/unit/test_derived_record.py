"""dt.registry.derived writes its tracked record only when a constant changes (#846). No database."""

import json
import types

from dt.registry import derived


def _doc(tmp_path):
    return json.loads((tmp_path / "v6_5.json").read_text(encoding="utf-8"))


def _stamp(monkeypatch, stamp):
    """Fix the time record() stamps on a write, so a rewrite shows."""
    monkeypatch.setattr(derived, "time", types.SimpleNamespace(strftime=lambda fmt: stamp))


def test_recording_the_same_constant_again_leaves_the_file_as_it_was(monkeypatch, tmp_path):
    monkeypatch.setattr(derived, "STORE", tmp_path)
    inputs = {"n": 1, "areas": ("TEPCO",)}
    assert derived.record("v6_5", "LF_REAL", 0.4, how="h", inputs=inputs) == 0.4
    before = (tmp_path / "v6_5.json").read_bytes()
    _stamp(monkeypatch, "2099-01-01 00:00:00")
    # The same entry again, its tuple compared as the list it is stored as: no write, no new stamp.
    assert derived.record("v6_5", "LF_REAL", 0.4, how="h", inputs=inputs) == 0.4
    assert (tmp_path / "v6_5.json").read_bytes() == before
    assert derived.values("v6_5") == {"LF_REAL": 0.4}


def test_a_changed_or_new_constant_rewrites_the_file_and_its_stamp(monkeypatch, tmp_path):
    monkeypatch.setattr(derived, "STORE", tmp_path)
    derived.record("v6_5", "LF_REAL", 0.4, how="h", inputs={"n": 1})
    _stamp(monkeypatch, "2099-01-01 00:00:00")
    derived.record("v6_5", "LF_REAL", 0.41, how="h", inputs={"n": 1})
    doc = _doc(tmp_path)
    assert doc["_meta"] == {"model_version": "v6_5", "updated": "2099-01-01 00:00:00"}
    assert doc["LF_REAL"] == {"value": 0.41, "how": "h", "inputs": {"n": 1}}
    _stamp(monkeypatch, "2099-01-02 00:00:00")
    derived.record("v6_5", "LF_REAL", 0.41, how="h", inputs={"n": 2})  # inputs are part of it
    assert _doc(tmp_path)["_meta"]["updated"] == "2099-01-02 00:00:00"
    _stamp(monkeypatch, "2099-01-03 00:00:00")
    derived.record("v6_5", "PLOAD_SCALE", 1.0, how="h")
    doc = _doc(tmp_path)
    assert doc["_meta"]["updated"] == "2099-01-03 00:00:00"
    assert set(doc) == {"_meta", "LF_REAL", "PLOAD_SCALE"}


def test_no_run_id_is_written_even_inside_an_airflow_run(monkeypatch, tmp_path):
    monkeypatch.setattr(derived, "STORE", tmp_path)
    monkeypatch.setenv("PGDT_RUN_ID", "manual__2026-12-11T00:00:00+00:00")
    monkeypatch.setenv("AIRFLOW_CTX_DAG_RUN_ID", "manual__2026-12-11T00:00:00+00:00")
    derived.record("v6_5", "LF_REAL", 0.4, how="h")
    assert "run_id" not in _doc(tmp_path)["_meta"]
    assert "manual__" not in (tmp_path / "v6_5.json").read_text(encoding="utf-8")
