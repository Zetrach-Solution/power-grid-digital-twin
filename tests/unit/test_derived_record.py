"""dt.registry.derived names the pipeline run that wrote the record (#846). No database."""
import json

from dt.registry import derived


def test_the_record_names_the_run_that_wrote_it_and_forgets_it_outside_a_run(monkeypatch, tmp_path):
    monkeypatch.setattr(derived, "STORE", tmp_path)
    monkeypatch.setenv(derived.RUN_ID_ENV, "manual__2026-12-11T00:00:00+00:00")
    assert derived.record("v6_5", "LF_REAL", 0.4, how="h", inputs={"n": 1}) == 0.4
    doc = json.loads((tmp_path / "v6_5.json").read_text(encoding="utf-8"))
    assert doc["_meta"]["run_id"] == "manual__2026-12-11T00:00:00+00:00"
    assert doc["LF_REAL"] == {"value": 0.4, "how": "h", "inputs": {"n": 1}}
    assert derived.values("v6_5") == {"LF_REAL": 0.4}                      # the run id is metadata, never a value
    monkeypatch.delenv(derived.RUN_ID_ENV)
    derived.record("v6_5", "PLOAD_SCALE", 1.0, how="h")
    doc = json.loads((tmp_path / "v6_5.json").read_text(encoding="utf-8"))
    assert "run_id" not in doc["_meta"]                                    # an older run's id does not outlive a write outside a run
    assert set(doc) == {"_meta", "LF_REAL", "PLOAD_SCALE"}
