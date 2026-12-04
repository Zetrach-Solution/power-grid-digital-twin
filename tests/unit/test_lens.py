"""The lens build (dt/publish/lens.py): allocation, conservation, coverage, the residual line and blank units. The database is not involved.
There is no grain rule: the project lead decided on 2026-11-13 that the lens has none, so every unit with a contributing station is hourly."""
import pathlib
import sys

import numpy as np
import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from dt.publish import lens  # noqa: E402

HOURS = lens.HOURS


def run_of(values):
    return np.asarray(values, dtype="<f2").tobytes()


def series_of(scale, rng):
    gross = rng.uniform(0.5, 1.0, HOURS) * scale
    pv = np.clip(np.sin(np.linspace(0, 365 * 2 * np.pi, HOURS)), 0, None) * scale * 0.3
    return {"gross": run_of(gross), "pv": run_of(pv), "net": run_of(np.asarray(gross, dtype="<f2").astype(np.float64) - np.asarray(pv, dtype="<f2").astype(np.float64))}


def world(spec):
    """spec: {station: {unit: weight}} with one weight for demand and PV alike; returns the build's arguments."""
    stations = list(spec)
    rng = np.random.default_rng(5)                                     # the same spec is always the same series
    series = {s: series_of(10.0 + 5 * i, rng) for i, s in enumerate(spec)}
    pairs = {s: {u: (1, w, w) for u, w in units.items()} for s, units in spec.items() if units}
    units = sorted({u for us in spec.values() for u in us})
    return stations, series, pairs, units


def built(spec, prefecture_of=None):
    stations, series, pairs, units = world(spec)
    return lens.build(stations, series, pairs, units, prefecture_of or {u: "01" for u in units})


def col(out, lens_name, variable, i):
    return np.frombuffer(out[lens_name]["frames"][variable], dtype="<f2").reshape(HOURS, -1)[:, i]


# ---- allocation and conservation ----------------------------------------------------------------------------------------------------------------
def test_a_stations_series_is_split_by_its_weights_and_net_is_demand_minus_pv():
    spec = {"A/1": {"u1": 3.0, "u2": 1.0}, "A/2": {"u2": 1.0}}
    out = built(spec)
    stations, series, *_ = world(spec)
    x = np.frombuffer(series["A/1"]["gross"], dtype="<f2").astype(np.float64)
    y = np.frombuffer(series["A/2"]["gross"], dtype="<f2").astype(np.float64)
    pv1 = np.frombuffer(series["A/1"]["pv"], dtype="<f2").astype(np.float64)
    assert col(out, "municipality", "demand", 0).tobytes() == (0.75 * x).astype("<f2").tobytes()
    assert col(out, "municipality", "demand", 1).tobytes() == (0.25 * x + y).astype("<f2").tobytes()
    assert col(out, "municipality", "pv", 0).tobytes() == (0.75 * pv1).astype("<f2").tobytes()
    assert col(out, "municipality", "net", 0).tobytes() == (0.75 * x - 0.75 * pv1).astype("<f2").tobytes()


def test_every_unit_with_a_contributor_is_hourly_not_a_daily_mean():
    out = built({"A/1": {"u1": 1.0}, "A/2": {"u2": 1.0}})
    assert out["municipality"]["grain"] == ["hourly", "hourly"]
    frame = np.frombuffer(out["municipality"]["frames"]["demand"], dtype="<f2").reshape(HOURS, 2)
    assert all(len(set(frame[24 * d:24 * d + 24, c].tolist())) > 1 for c in (0, 1) for d in (0, 100, 364)), "values differ hour to hour within a day"
    assert out["definitions"]["lens_municipality_hourly_units"] == ("2", "units") and out["definitions"]["lens_municipality_blank_units"] == ("0", "units")


def test_a_unit_with_no_contributing_station_or_only_stations_without_a_series_is_blank_never_zero():
    stations, series, pairs, units = world({"A/1": {"u1": 1.0}})
    pairs["A/ghost"] = {"u2": (3, 1.0, 1.0)}                              # allocated to u2 but no series
    out = lens.build(stations, series, pairs, units + ["u2", "nobody"], {"u1": "01", "u2": "01", "nobody": "02"})
    grain = dict(zip(out["municipality"]["units"], out["municipality"]["grain"], strict=True))
    assert grain == {"u1": "hourly", "u2": None, "nobody": None}
    for v in lens.VARIABLES:
        frame = np.frombuffer(out["municipality"]["frames"][v], dtype="<f2").reshape(HOURS, 3)
        assert np.isnan(frame[:, 1]).all() and np.isnan(frame[:, 2]).all() and not np.isnan(frame[:, 0]).any()
    assert dict(zip(out["prefecture"]["units"], out["prefecture"]["grain"], strict=True)) == {"01": "hourly", "02": None}
    assert out["definitions"]["lens_municipality_blank_units"] == ("2", "units")


def test_a_variable_with_no_weight_in_a_unit_is_blank_there_never_zero_and_net_is_blank_when_either_input_is():
    """u1 has demand weight and no PV weight, u3 has PV weight and no demand weight, u2 has both. The Validator's ruling (2026-11-13): a zero PV would read as "no PV here", a claim the lens cannot make."""
    stations, series, pairs, units = world({"A/1": {"u1": 1.0}})
    pairs["A/1"] = {"u1": (1, 3.0, 0.0), "u2": (1, 1.0, 2.0), "u3": (1, 0.0, 1.0)}      # (meshes, demand weight, PV weight)
    out = lens.build(stations, series, pairs, ["u1", "u2", "u3"], {"u1": "01", "u2": "01", "u3": "02"})
    m = out["municipality"]
    frame = {v: np.frombuffer(m["frames"][v], dtype="<f2").reshape(HOURS, 3) for v in lens.VARIABLES}
    assert np.isnan(frame["pv"][:, 0]).all() and not np.isnan(frame["demand"][:, 0]).any() and np.isnan(frame["net"][:, 0]).all()          # u1: demand only
    assert np.isnan(frame["demand"][:, 2]).all() and not np.isnan(frame["pv"][:, 2]).any() and np.isnan(frame["net"][:, 2]).all()          # u3: PV only
    assert all(not np.isnan(frame[v][:, 1]).any() for v in lens.VARIABLES)                                                                   # u2: all three
    assert not any((frame[v][:, c] == 0).all() for v in lens.VARIABLES for c in range(3)), "a blank must be NaN, not a column of zeros"
    assert m["grain"] == ["hourly", "hourly", "hourly"]                                      # each unit has a value for at least one variable
    d = out["definitions"]
    assert (d["lens_municipality_blank_units_pv"], d["lens_municipality_blank_units_demand"], d["lens_municipality_blank_units_net"]) == (("1", "units"), ("1", "units"), ("2", "units"))
    assert d["lens_municipality_blank_units"] == ("0", "units")                              # blank in every variable: none
    # the prefecture of u1 and u2 has both inputs from its units, so none of its variables is blank; the prefecture of u3 has PV only
    p = {v: np.frombuffer(out["prefecture"]["frames"][v], dtype="<f2").reshape(HOURS, 2) for v in lens.VARIABLES}
    assert not any(np.isnan(p[v][:, 0]).any() for v in lens.VARIABLES)
    assert np.isnan(p["demand"][:, 1]).all() and np.isnan(p["net"][:, 1]).all() and not np.isnan(p["pv"][:, 1]).any()
    assert out["prefecture"]["definitions"]["lens_prefecture_blank_units_demand"] == ("1", "units")


def test_the_unit_totals_plus_the_residual_equal_the_station_sums_and_the_residual_is_one_line():
    spec = {"A/1": {"u1": 1.0}, "A/2": {"u1": 1.0, "u2": 2.0}, "A/3": {}, "B/4": {}}                       # A/3 and B/4 have no allocated mesh
    out = built(spec)
    assert out["residual"]["stations"] == 2 and out["stats"]["residual_keys"] == ["A/3", "B/4"]
    defs = out["definitions"]
    assert defs["lens_residual_stations"] == ("2", "stations")
    for v in lens.VARIABLES:
        assert float(defs[f"lens_residual_energy_mwh_{v}"][0]) == pytest.approx(out["residual"]["energy_mwh"][v], abs=0.1)
    assert max(out["stats"]["conservation_gap_mw"].values()) < 1e-6
    assert not any(k.startswith("lens_residual") and ("hour" in k or "area" in k or "/" in k) for k in defs), "no hourly, per-area or named residual is recorded"


def test_an_allocation_that_loses_value_stops_the_build(monkeypatch):
    stations, series, pairs, units = world({"A/1": {"u1": 1.0}})
    real = lens.shares

    def leaking(pairs_, variable):
        share, fallback = real(pairs_, variable)
        return {s: {u: x * 0.9 for u, x in us.items()} for s, us in share.items()}, fallback
    monkeypatch.setattr(lens, "shares", leaking)
    with pytest.raises(SystemExit, match="does not conserve"):
        lens.build(stations, series, pairs, units, {u: "01" for u in units})


def test_a_station_with_no_weight_in_any_unit_falls_back_to_its_mesh_count_and_is_counted():
    share, fallback = lens.shares({"A/1": {"u1": (3, 0.0, 0.0), "u2": (1, 0.0, 0.0)}}, "pv")
    assert share["A/1"] == {"u1": 0.75, "u2": 0.25} and fallback == 1
    share, fallback = lens.shares({"A/1": {"u1": (3, 5.0, 0.0), "u2": (1, 15.0, 0.0)}}, "demand")
    assert share["A/1"] == {"u1": 0.25, "u2": 0.75} and fallback == 0


def test_the_prefecture_is_the_sum_of_its_municipalities_before_rounding():
    out = built({"A/1": {"u1": 1.0, "u2": 1.0}, "A/2": {"u3": 1.0}}, prefecture_of={"u1": "01", "u2": "01", "u3": "02"})
    muni = np.frombuffer(out["municipality"]["frames"]["demand"], dtype="<f2").reshape(HOURS, 3).astype(np.float64)
    pref = np.frombuffer(out["prefecture"]["frames"]["demand"], dtype="<f2").reshape(HOURS, 2).astype(np.float64)
    assert np.allclose(pref[:, 0], muni[:, 0] + muni[:, 1], atol=0.05) and out["prefecture"]["units"] == ["01", "02"]


# ---- coverage and the second part of the residual -----------------------------------------------------------------------------------------------
def test_coverage_is_the_share_of_a_units_weight_on_stations_with_a_series_and_unserved_weight_is_never_spread():
    stations, series, pairs, units = world({"A/1": {"u1": 3.0, "u2": 1.0}, "A/2": {"u2": 1.0}})
    pairs["A/ghost"] = {"u1": (4, 1.0, 1.0), "u3": (1, 5.0, 5.0)}              # allocated meshes, no series
    out = lens.build(stations, series, pairs, units + ["u3"], {"u1": "01", "u2": "01", "u3": "01"})
    cov = dict(zip(out["municipality"]["units"], zip(out["municipality"]["coverage"]["demand"], out["municipality"]["coverage"]["pv"], strict=True), strict=True))
    assert cov["u1"] == (0.75, 0.75) and cov["u2"] == (1.0, 1.0) and cov["u3"] == (0.0, 0.0)
    assert out["prefecture"]["coverage"]["demand"] == [round(5.0 / 11.0, 4)]
    assert out["unserved"]["stations"] == ["A/ghost"] and out["definitions"]["lens_unserved_stations"] == ("1", "stations")
    assert out["definitions"]["lens_unserved_weight_share_demand"][0] == f"{6.0 / 11.0:.4f}"
    assert max(out["stats"]["conservation_gap_mw"].values()) < 1e-6, "the unserved weight has no value to lose, and the served stations are conserved"
    assert np.isnan(np.frombuffer(out["municipality"]["frames"]["demand"], dtype="<f2").reshape(HOURS, 3)[:, 2]).all(), "u3 has no value: blank, not zero"


def test_a_unit_with_no_weight_at_all_has_no_coverage_figure_not_zero():
    stations, series, pairs, units = world({"A/1": {"u1": 1.0}})
    out = lens.build(stations, series, pairs, units + ["empty"], {"u1": "01", "empty": "01"})
    assert dict(zip(out["municipality"]["units"], out["municipality"]["coverage"]["demand"], strict=True))["empty"] is None


def test_the_coverage_level_is_a_build_definition_and_there_is_no_grain_rule_left():
    out = built({"A/1": {"u1": 1.0}})
    assert out["definitions"]["lens_coverage_min_share"] == ("0.5", "share") and lens.COVERAGE_MIN_SHARE == 0.5
    assert not any("daily" in k or "contributor" in k for k in out["definitions"]), "no daily-unit or contributor definition: the lens has no disclosure rule"
    assert not hasattr(lens, "assert_publishable") and not hasattr(lens, "grains")


def test_the_definitions_a_build_records_are_exactly_the_names_the_loader_removes():
    out = built({"A/1": {"u1": 1.0}, "A/2": {}})
    assert tuple(sorted(out["definitions"])) == tuple(sorted(lens.definition_names()))


def test_the_same_inputs_give_the_same_bytes_and_a_planted_unknown_unit_stops():
    spec = {"A/1": {"u1": 1.0, "u2": 2.0}, "A/2": {"u2": 1.0}}
    a, b = built(spec), built(spec)
    assert a["definitions"] == b["definitions"]
    stations, series, pairs, units = world(spec)
    with pytest.raises(SystemExit, match="not in the unit list"):
        lens.build(stations, series, pairs, ["u1"], {"u1": "01"})
    with pytest.raises(SystemExit, match="has no prefecture"):
        lens.build(stations, series, pairs, units, {"u1": "01"})


def test_a_station_outside_the_register_is_unserved_weight_but_not_an_unserved_station():
    """build(register=...): an allocated station whose key is not in the register has no series like a ghost, but it is recorded apart (lens_unregistered_*) and kept out of the register-basis count."""
    stations, series, pairs, units = world({"A/1": {"u1": 3.0}})
    pairs["A/ghost"] = {"u1": (4, 1.0, 1.0)}                                    # a register station with no series
    pairs["Z/unregistered"] = {"u1": (6, 4.0, 2.0)}                             # a key the register does not hold
    out = lens.build(stations, series, pairs, units, {"u1": "01"}, register={"A/1", "A/ghost"})
    d = out["definitions"]
    assert out["unserved"]["stations"] == ["A/ghost"] and d["lens_unserved_stations"] == ("1", "stations")
    assert out["unregistered"]["stations"] == ["Z/unregistered"] and d["lens_unregistered_stations"][0] == "1" and d["lens_unregistered_meshes"] == ("6", "meshes")
    assert d["lens_unregistered_weight_share_demand"][0] == f"{4.0 / 8.0:.4f}" and d["lens_unregistered_weight_share_pv"][0] == f"{2.0 / 6.0:.4f}"
    assert d["lens_unserved_weight_share_demand"][0] == f"{5.0 / 8.0:.4f}", "the unserved weight share counts both kinds"
    assert out["municipality"]["coverage"]["demand"] == [round(3.0 / 8.0, 4)]
    assert max(out["stats"]["conservation_gap_mw"].values()) < 1e-6
    none = lens.build(stations, series, pairs, units, {"u1": "01"})             # no register given: nothing is unregistered
    assert none["unregistered"]["stations"] == [] and none["definitions"]["lens_unregistered_stations"][0] == "0"
