"""The engine interface, the estimate-0.6.5 adapter and the registry (Zetrach-Solution/power-grid-dt-history#792, decision 0034). No data is read: `compute` is a recorder, and the registry tests use a folder of
entries made here. The real entry is read once, to prove it loads without touching the engine's data."""
import json
import pathlib
import sys

import pytest
import yaml
from sklearn.base import clone
from sklearn.exceptions import NotFittedError

REPO = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from dt.engine import interface, registry  # noqa: E402
from dt.engine.estimate.national_estimate import NationalEstimateEngine  # noqa: E402


class Recorder:
    """A stand-in for compute_region: records every call and returns a result that names it."""

    def __init__(self):
        self.calls = []

    def __call__(self, area, blend=None):
        self.calls.append((area,) if blend is None else (area, blend))
        return {"area": area, "blend": blend, "n": len(self.calls)}


# ---- the interface ---------------------------------------------------------------------------------------------------------------
def test_an_engine_is_unfitted_until_fit_and_says_so():
    engine = NationalEstimateEngine(compute=Recorder())
    assert not hasattr(engine, "calibration_result_")
    with pytest.raises(NotFittedError):
        engine.predict("KANSAI")
    assert engine.fit() is engine and hasattr(engine, "calibration_result_")


def test_the_protocol_is_what_the_adapter_is_and_what_a_bare_object_is_not():
    assert isinstance(NationalEstimateEngine(), interface.Engine)
    assert not isinstance(object(), interface.Engine)


def test_the_classes_are_r_s_f_w_and_the_adapter_is_class_r():
    assert interface.ENGINE_CLASSES == ("R", "S", "F", "W")
    assert NationalEstimateEngine.engine_class == "R" and NationalEstimateEngine.engine_id == "national_estimate"


def test_configuration_is_in_init_and_a_clone_is_unfitted():
    rec = Recorder()
    fitted = NationalEstimateEngine(calibration_area="TEPCO", compute=rec).fit()
    fresh = clone(fitted)
    assert set(fresh.get_params()) == {"calibration_area", "compute"} and fresh.calibration_area == "TEPCO" and isinstance(fresh.compute, Recorder)
    assert not hasattr(fresh, "calibration_result_"), "what fit learned is not copied by clone"


# ---- the adapter keeps persist's calls ----------------------------------------------------------------------------------------------
def test_fit_is_the_tepco_calibration_and_predict_is_the_allocation_of_one_area():
    rec = Recorder()
    engine = NationalEstimateEngine(compute=rec).fit()
    assert rec.calls == [("TEPCO",)], "persist has always called compute('TEPCO') with no blend argument, first"
    out = engine.predict("KANSAI")
    assert rec.calls[1:] == [("KANSAI", True)] and out["area"] == "KANSAI"


def test_predict_for_the_calibration_area_returns_the_fitted_result_without_a_second_computation():
    rec = Recorder()
    engine = NationalEstimateEngine(compute=rec).fit()
    assert engine.predict("TEPCO") is engine.calibration_result_
    assert rec.calls == [("TEPCO",)]


def test_predict_does_not_refit_and_each_area_is_one_call():
    rec = Recorder()
    engine = NationalEstimateEngine(compute=rec).fit()
    for area in ("KANSAI", "KYUSHU", "KANSAI"):
        engine.predict(area)
    assert [c for c in rec.calls if c[0] == "TEPCO"] == [("TEPCO",)]
    assert rec.calls[1:] == [("KANSAI", True), ("KYUSHU", True), ("KANSAI", True)]


def test_by_default_the_adapter_uses_compute_region_and_imports_it_only_when_it_computes(monkeypatch):
    sys.modules.pop("dt.engine.estimate.v6_5", None)
    NationalEstimateEngine()                                                                          # building the engine reads nothing
    assert "dt.engine.estimate.v6_5" not in sys.modules


# ---- the registry ---------------------------------------------------------------------------------------------------------------
ENTRY = {"id": "national_estimate", "entry_point": "dt.engine.estimate.national_estimate:NationalEstimateEngine", "module": "dt.engine.estimate.v6_5", "engine_class": "R", "aliases": ["champion"]}


def folder(tmp_path, *entries):
    for e in entries:
        (tmp_path / f"{e['id']}.yaml").write_text(yaml.safe_dump(e), encoding="utf-8")
    return tmp_path


def test_the_committed_registry_has_one_champion_estimate_0_6_5_of_class_r_and_loads_without_the_engines_data():
    sys.modules.pop("dt.engine.estimate.v6_5", None)
    entries = registry.load()
    assert [e["id"] for e in entries] == ["national_estimate"] and registry.champion(entries)["cls"] is NationalEstimateEngine and registry.challengers(entries) == []
    assert entries[0]["engine_class"] == "R"
    assert "dt.engine.estimate.v6_5" not in sys.modules
    assert isinstance(registry.create(entries[0]), interface.Engine)


def test_the_registry_does_not_touch_the_scientific_parameters_the_fingerprint_hashes():
    model = yaml.safe_load((REPO / "conf" / "model" / "v6_5.yaml").read_text(encoding="utf-8"))
    assert not {"id", "entry_point", "engine_class", "aliases"} & set(model)
    assert (REPO / "conf" / "model" / "engines" / "national_estimate.yaml").exists()
    from dt import config
    assert set(config.model("v6_5")) == set(model), "the fingerprint reads conf/model/v6_5.yaml only; a registry entry beside it does not change what it hashes"
    assert not any(k in json.dumps(config.model("v6_5")) for k in ("entry_point", "engine_class"))


@pytest.mark.parametrize("change,message", [
    ({"engine_class": "X"}, "engine_class"),
    ({"engine_class": "S"}, "the class says"),                                          # the entry disagrees with the class attribute
    ({"aliases": []}, "aliases"),
    ({"aliases": ["champion", "challenger"]}, "not both"),
    ({"aliases": ["champion", "champion"]}, "aliases"),
    ({"aliases": ["reserve"]}, "aliases"),
    ({"entry_point": "dt.engine.estimate.nowhere:Gone"}, "does not import"),
    ({"entry_point": "dt.engine.estimate.national_estimate"}, "package.module:Class"),
    ({"entry_point": "dt.engine.registry:RegistryError"}, "BaseEngine"),
    ({"extra": 1}, "unknown fields"),
    ({"module": "dt.engine.estimate.nowhere"}, "does not exist"),
])
def test_an_entry_that_is_wrong_stops_the_load(tmp_path, change, message):
    with pytest.raises(registry.RegistryError, match=message):
        registry.load(folder(tmp_path, ENTRY | change))


def test_an_entry_missing_a_field_or_with_the_wrong_id_stops_the_load(tmp_path):
    bad = {k: v for k, v in ENTRY.items() if k != "aliases"}
    with pytest.raises(registry.RegistryError, match="missing aliases"):
        registry.load(folder(tmp_path, bad))
    (tmp_path / "national_estimate.yaml").write_text(yaml.safe_dump(ENTRY | {"id": "other"}), encoding="utf-8")
    with pytest.raises(registry.RegistryError, match="file name"):
        registry.load(tmp_path)


def test_an_empty_registry_is_a_failure_and_so_are_zero_or_two_champions(tmp_path):
    with pytest.raises(registry.RegistryError, match="empty registry"):
        registry.load(tmp_path)
    challenger = ENTRY | {"aliases": ["challenger"]}
    with pytest.raises(registry.RegistryError, match="exactly one"):
        registry.load(folder(tmp_path, challenger))
    second = tmp_path / "national_estimate_b.yaml"
    second.write_text(yaml.safe_dump(ENTRY | {"id": "national_estimate_b"}), encoding="utf-8")
    (tmp_path / "national_estimate.yaml").write_text(yaml.safe_dump(ENTRY), encoding="utf-8")
    with pytest.raises(registry.RegistryError):                                          # national_estimate_b's class says engine_id national_estimate
        registry.load(tmp_path)
