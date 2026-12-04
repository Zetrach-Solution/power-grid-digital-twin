"""The engine runs end to end on synthetic inputs, so a clone without the private data root still tests the engine path.

The real station levels (artifacts/out/station_levels_v6.csv) live in the private data root, outside Git (the public repository plan,
pull request 2). Here the engine reads a synthetic file of the same shape (utility, key, level_v6, p_load, cap), built in tmp_path, and the
TEPCO correction factors and edge table beside it; `qdf` is stubbed with synthetic covariates, a roster, regional PV and line flows, so no
database is needed. compute_region runs for TEPCO (the calibration area, its edge table path) and then for KANSAI (the direction path,
which takes TEPCO's sector curve as its fallback base). Every name and number is made up: nothing here is a real station.
"""
import json

import numpy as np
import pandas as pd
import pytest

from dt.engine.estimate.v6_5 import engine as E

N_LINED = 36            # stations with a measured line: more than the 30 the engine needs to fit its own sector curve
N_UNLINED = 4           # stations with no line: the model layer (z2)
FAST = "S35"            # a lined station whose measured mean is twice its level: the measured-shape layer (z1s)
NOT_IN_LEVELS = "S37"   # a roster station the levels file does not list: level = cap x lf_adj
NO_COVARIATES = "S38"   # a roster station with no covariate row: the area's median covariates


def _names():
    return [f"S{i:02d}" for i in range(N_LINED + N_UNLINED)]


def _levels(area):
    """The synthetic station levels: one row per station but NOT_IN_LEVELS, level_v6 between 4 and 12 MW."""
    rows = []
    for i, n in enumerate(_names()):
        if n == NOT_IN_LEVELS:
            continue
        rows.append((area, n, 4.0 + (i % 9), 0.8, 2.0 * (4.0 + (i % 9))))
    return rows


def _write_inputs(root):
    out = root / "artifacts" / "out"
    out.mkdir(parents=True)
    pd.DataFrame(_levels("TEPCO") + _levels("KANSAI"), columns=["utility", "key", "level_v6", "p_load", "cap"]).to_csv(
        out / "station_levels_v6.csv", index=False, encoding="utf-8-sig")
    (out / "monthly_factor_tepco.json").write_text(json.dumps([1.0] * 12), encoding="utf-8")
    (out / "hourshape_factor_tepco.json").write_text(
        json.dumps({s: [1.0] * 24 for s in ("spring", "summer", "autumn", "winter")}), encoding="utf-8")
    # The TEPCO edge table: each line measured at its own station, with no far end.
    edges = [{"is_line": True, "dirn": "D", "stem": f"L{n}", "colidx": 0, "meas": n, "far_hit": False, "far": "", "raw": f"{n} line"}
             for n in _names()[:N_LINED]]
    pd.DataFrame(edges).to_csv(out / "tepco_edges_raw.csv", index=False)


def _curves():
    """Three sector curves over the year (households, manufacturing, tertiary), each with mean 1."""
    h = E.IDX.hour.values
    d = E.IDX.day_of_week.values
    hh = 1.0 + 0.4 * np.cos((h - 19) / 24 * 2 * np.pi)
    manu = np.where(d < 5, 1.2, 0.5) * (1.0 + 0.2 * np.cos((h - 13) / 24 * 2 * np.pi))
    tert = 1.0 + 0.5 * np.cos((h - 14) / 24 * 2 * np.pi)
    return [c / c.mean() for c in (hh, manu, tert)]


def _stub(area):
    names = _names()
    rng = np.random.default_rng(7)
    mix = {n: rng.uniform(0.2, 1.0, 3) for n in names}
    level = {n: lv for _, n, lv, _, _ in _levels(area)}
    curves = _curves()
    ts = E.IDX.strftime("%Y-%m-%d %H:00")

    def qdf(sql, cols, num=()):
        if "substation_pv" in sql:
            rows = [(n, f"P{n}", 2.0, 1.0, 1.0) for n in names if n != NO_COVARIATES]
        elif "haihen_roster" in sql:
            rows = [(n, float(i + 1), 2.0 * (4.0 + (i % 9)), 0.0, "6.6kV") for i, n in enumerate(names)]
        elif "pv_regional_gen" in sql:
            sun = np.clip(np.sin((E.IDX.hour.values - 6) / 12 * np.pi), 0, None)
            return pd.DataFrame({cols[0]: ts, cols[1]: 50.0 * sun})
        elif "flow_estimation_input" in sql:
            frames = []
            for n in names[:N_LINED]:
                w = mix[n] / mix[n].sum()
                shape = w[0] * curves[0] + w[1] * curves[1] + w[2] * curves[2]
                mean = level.get(n, 8.0) * (2.0 if n == FAST else 1.0)
                eid = f"D/L{n}_line#0"
                frames.append(pd.DataFrame({cols[0]: eid, cols[1]: n, cols[2]: f"UP→{n}", cols[3]: ts,
                                            cols[4]: mean * shape * rng.uniform(0.95, 1.05, len(ts))}))
            return pd.concat(frames, ignore_index=True)
        else:                                                   # the covariates: households, manufacturing, tertiary
            rows = [(n, 1000 * mix[n][0], 100 * mix[n][1], 300 * mix[n][2]) for n in names if n != NO_COVARIATES]
        return pd.DataFrame(rows, columns=cols)
    return qdf


@pytest.fixture
def engine(tmp_path, monkeypatch):
    _write_inputs(tmp_path)
    monkeypatch.setattr(E, "ROOT", str(tmp_path))
    monkeypatch.setattr(E, "_f_cache", {})
    return E


def _run(E, area, monkeypatch):
    monkeypatch.setattr(E, "qdf", _stub(area))
    return E.compute_region(area)


def test_the_engine_imports_without_the_station_levels_and_stops_at_first_use(tmp_path, monkeypatch):
    monkeypatch.setattr(E, "ROOT", str(tmp_path))                  # an empty root: no private data
    with pytest.raises(SystemExit) as stop:
        E.station_levels()
    assert "station_levels_v6.csv" in str(stop.value)


def test_the_engine_runs_end_to_end_on_a_synthetic_fixture(engine, monkeypatch):
    lf_adj = float(engine._v5.at["TEPCO", "lf_adj"])
    for area in ("TEPCO", "KANSAI"):                               # TEPCO first: its sector curve is KANSAI's fallback base
        r = _run(engine, area, monkeypatch)
        n = len(r["stations"])
        assert set(r["stations"]) == set(_names())                  # every roster station, those without covariates or a level too
        for part in ("net", "gross", "pv"):
            assert r[part].shape == (n, len(engine.IDX)) and np.isfinite(r[part]).all()
        np.testing.assert_allclose(r["gross"] - r["pv"], r["net"], atol=1e-9)
        assert r["f_src"] != "TEPCO fallback"                        # enough measured stations to fit the area's own curve
        src = dict(zip(r["stations"], r["src"], strict=True))
        assert src[FAST] == "z1s"
        assert {src[n] for n in _names()[N_LINED:]} == {"z2"}
        assert sum(s == "z1" for s in src.values()) >= 30
        levels = {k: lv for _, k, lv, _, _ in _levels(area)}
        assert r["lev"].loc["S00"] == pytest.approx(levels["S00"])  # the level comes from the station levels file
        if area == "TEPCO":
            assert r["lev"].loc[NOT_IN_LEVELS] == pytest.approx(2.0 * (4.0 + 37 % 9) * lf_adj)   # cap x lf_adj
        assert r["net"][r["stations"].index("S36")].mean() > 0
