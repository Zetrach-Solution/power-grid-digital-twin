"""dt/grid/pvweights.py: the factorised PV series. Synthetic frames, no database."""
import numpy as np
import pandas as pd
import pytest

from dt.grid import pvweights as pw


def _stations():
    return pd.DataFrame({"utility": ["A", "A", "A", "B", "B"], "station_id": ["s1", "s2", "s3", "s4", "s5"],
                         "dc": [1.0, 3.0, 6.0, 5.0, 5.0]})


def test_shares_sum_to_one_per_area():
    w = pw.station_weights(_stations(), "pv1", "dc")
    assert w.groupby("utility")["w"].sum().round(12).tolist() == [1.0, 1.0]
    assert w.set_index("station_id")["w"]["s3"] == pytest.approx(0.6)


def test_zero_total_area_is_undefined_not_zero_and_not_an_equal_split():
    s = pd.DataFrame({"utility": ["A", "A", "B"], "station_id": ["s1", "s2", "s3"], "dc": [0.0, 0.0, 2.0]})
    w = pw.station_weights(s, "pv1", "dc")
    assert w[w.utility == "A"]["w"].isna().all()
    assert pw.count_undefined(w) == 2
    assert w[w.utility == "B"]["w"].iloc[0] == 1.0


def test_missing_value_carries_no_weight_and_is_undefined():
    s = pd.DataFrame({"utility": ["A", "A", "A"], "station_id": ["s1", "s2", "s3"], "dc": [1.0, np.nan, 3.0]})
    w = pw.station_weights(s, "grid", "dc")
    assert w["w"].iloc[0] == pytest.approx(0.25) and w["w"].iloc[2] == pytest.approx(0.75)
    assert np.isnan(w["w"].iloc[1])


def test_unknown_basis_and_duplicate_rows_are_refused():
    with pytest.raises(ValueError):
        pw.station_weights(_stations(), "both", "dc")
    d = pd.concat([_stations(), _stations().iloc[[0]]])
    with pytest.raises(ValueError):
        pw.station_weights(d, "pv1", "dc")


def test_cell_weights_per_area():
    c = pd.DataFrame({"utility_area": ["A", "A", "B"], "mesh_code": ["1", "2", "1"], "cap_kw": [1.0, 3.0, 2.0]})
    w = pw.cell_weights(c)
    assert w["w_cell"].tolist() == [0.25, 0.75, 1.0]


def test_generation_conserves_the_area_series_and_has_the_owners_shape():
    ts = pd.date_range("2024-04-01", periods=4, freq="h", tz="Asia/Tokyo")
    ser = pd.DataFrame({"utility": ["A"] * 4 + ["B"] * 4, "ts": list(ts) * 2,
                        "totalgen_lowhi_mw": [0.0, 10.0, 20.0, 5.0, 1.0, 2.0, 3.0, 4.0]})
    w = pw.station_weights(_stations(), "pv1", "dc")
    g = pw.generation(ser, w)
    assert len(g) == 4 * 5
    gap = pw.conservation(ser, g)
    assert gap["gap_mw"].abs().max() < 1e-12
    s1 = g[g.station_id == "s1"].sort_values("ts")["mw"].tolist()
    assert s1 == pytest.approx([0.0, 1.0, 2.0, 0.5])
    # uniform shape: every station's series is proportional to the area's
    s3 = g[g.station_id == "s3"].sort_values("ts")["mw"].to_numpy()
    assert np.allclose(s3 / 0.6, np.array([0.0, 10.0, 20.0, 5.0]))


def test_conservation_shows_a_gap_where_shares_do_not_cover_the_area():
    ts = pd.date_range("2024-04-01", periods=2, freq="h", tz="Asia/Tokyo")
    ser = pd.DataFrame({"utility": ["A", "A"], "ts": ts, "totalgen_lowhi_mw": [10.0, 20.0]})
    w = pw.station_weights(_stations(), "pv1", "dc")
    w = w[w.station_id != "s3"]                      # the stations that carry 60% are lost
    gap = pw.conservation(ser, pw.generation(ser, w))
    assert gap["gap_mw"].tolist() == pytest.approx([6.0, 12.0])


def test_compare_identical_bases_and_one_sided_stations():
    g = pw.station_weights(_stations(), "grid", "dc")
    p = pw.station_weights(_stations(), "pv1", "dc")
    m, a = pw.compare_shares(g, p)
    assert set(m.side) == {"both"}
    assert a["tv_distance"].tolist() == [0.0, 0.0] and a["n_grid_only"].sum() == 0 and a["n_pv1_only"].sum() == 0

    s2 = _stations().copy()
    s2 = s2[s2.station_id != "s1"]                    # s1 absent from pv1; s6 absent from grid
    s2.loc[len(s2)] = ["B", "s6", 5.0]
    p2 = pw.station_weights(s2, "pv1", "dc")
    m2, a2 = pw.compare_shares(g, p2)
    sides = m2.set_index("station_id")["side"].to_dict()
    assert sides["s1"] == "grid_only" and sides["s6"] == "pv1_only" and sides["s2"] == "both"
    ra = a2.set_index("utility").loc["A"]
    assert ra["n_grid_only"] == 1 and ra["grid_mass_unmatched"] == pytest.approx(0.1)
    assert ra["n_both"] == 2


def test_compare_distance_is_total_variation_on_the_matched_set():
    g = pd.DataFrame({"utility": ["A"] * 2, "station_id": ["x", "y"], "w": [0.8, 0.2]})
    p = pd.DataFrame({"utility": ["A"] * 2, "station_id": ["x", "y"], "w": [0.5, 0.5]})
    _, a = pw.compare_shares(g, p)
    assert a["tv_distance"].iloc[0] == pytest.approx(0.3)
    assert np.isnan(a["pearson"].iloc[0])                           # one side is constant: no correlation is defined


def test_shape_assumption_constant_is_the_value_the_migration_enforces():
    assert pw.SHAPE_ASSUMPTION == "area_uniform"
