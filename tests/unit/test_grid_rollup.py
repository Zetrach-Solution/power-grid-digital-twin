"""dt.grid.rollup: areal weighting on synthetic frames. Conservation is the property that matters."""
import pandas as pd
import pytest

from dt.grid import rollup as r

KEYS = ["utility", "station_id"]


def _cw(rows):
    return pd.DataFrame(rows, columns=["mesh_code", "utility", "station_id", "overlap_area_m2"])


def test_parent_and_children():
    assert r.parent_of("533900012") == "53390001"
    assert r.children_of("53390001") == ["533900011", "533900012", "533900013", "533900014"]
    for bad in ["53390001", "5339000123", "abc", None, 53390001]:
        with pytest.raises(ValueError):
            r.parent_of(bad)
    with pytest.raises(ValueError):
        r.children_of("533900012")


def test_split_equal_conserves_and_reports_children():
    parents = pd.DataFrame({"mesh_1km": ["53390001", "53390002", "53390003"], "kw": [400.0, 90.0, 10.0]})
    cells = r.children_of("53390001") + ["533900021", "533900024"]  # 4 children, 2 children, none
    out, rep = r.split_equal(parents, cells, ["kw"])
    assert out.set_index("mesh_code")["kw"].to_dict() == {
        "533900011": 100.0, "533900012": 100.0, "533900013": 100.0, "533900014": 100.0,
        "533900021": 45.0, "533900024": 45.0}
    assert rep["lost"] == {"kw": 10.0} and rep["parents_without_children"] == 1
    assert rep["total_in"]["kw"] == pytest.approx(rep["total_out"]["kw"] + rep["lost"]["kw"])
    assert rep["children_per_parent"] == {2: 1, 4: 1}


def test_split_equal_refuses_duplicates_and_bad_codes():
    dup = pd.DataFrame({"mesh_1km": ["53390001", "53390001"], "kw": [1.0, 2.0]})
    with pytest.raises(ValueError):
        r.split_equal(dup, ["533900011"], ["kw"])
    with pytest.raises(ValueError):
        r.split_equal(dup.iloc[:1], ["53390001"], ["kw"])


def test_missing_value_is_zero_and_counted():
    parents = pd.DataFrame({"mesh_1km": ["53390001"], "kw": [None]})
    out, rep = r.split_equal(parents, ["533900011"], ["kw"])
    assert out["kw"].tolist() == [0.0] and rep["missing_values_read_as_zero"] == {"kw": 1}


def test_rollup_normalised_conserves_raw_loses_the_uncovered_part():
    cells = pd.DataFrame({"mesh_code": ["533900011", "533900012", "533900013"], "kw": [100.0, 100.0, 50.0]})
    areas = pd.Series({"533900011": 100.0, "533900012": 100.0, "533900013": 100.0})
    # cell 1: all in A; cell 2: 30 in A, 30 in B (60% covered); cell 3: no boundary at all
    cw = _cw([("533900011", "U", "A", 100.0), ("533900012", "U", "A", 30.0), ("533900012", "U", "B", 30.0)])
    norm, raw, rep = r.rollup(cells, cw, areas, KEYS, ["kw"])
    n = norm.set_index("station_id")["kw"]
    assert n["A"] == pytest.approx(150.0) and n["B"] == pytest.approx(50.0)
    assert rep["uncovered"] == {"kw": 50.0} and rep["cells_uncovered"] == 1
    assert norm["kw"].sum() + rep["uncovered"]["kw"] == pytest.approx(rep["total_in"]["kw"])
    assert raw["kw"].sum() == pytest.approx(100.0 + 30.0 + 30.0)
    assert rep["border_loss"]["kw"]["value"] == pytest.approx(40.0)
    assert rep["border_loss"]["kw"]["share_of_total"] == pytest.approx(40.0 / 250.0)


def test_rollup_refuses_bad_inputs():
    cells = pd.DataFrame({"mesh_code": ["533900011"], "kw": [1.0]})
    areas = pd.Series({"533900011": 100.0})
    with pytest.raises(ValueError):
        r.rollup(cells, _cw([("533900011", "U", "A", 0.0)]), areas, KEYS, ["kw"])
    with pytest.raises(ValueError):
        r.rollup(cells, _cw([("533900011", "U", "A", 5.0)]), pd.Series(dtype=float), KEYS, ["kw"])
    with pytest.raises(ValueError):
        r.rollup(pd.concat([cells, cells]), _cw([("533900011", "U", "A", 5.0)]), areas, KEYS, ["kw"])


def test_main_keys_picks_largest_overlap_and_flags_straddle():
    cw = _cw([("533900011", "U", "A", 80.0), ("533900011", "U", "B", 20.0),
              ("533900012", "U", "A", 50.0), ("533900012", "U", "B", 50.0),   # tie: smaller key wins
              ("533900021", "U", "B", 100.0), ("533900022", "U", "B", 100.0)])
    cells, parents = r.main_keys(cw, KEYS)
    assert cells.set_index("mesh_code")["station_id"].to_dict() == {
        "533900011": "A", "533900012": "A", "533900021": "B", "533900022": "B"}
    assert parents.set_index("parent")["n_main"].to_dict() == {"53390001": 1, "53390002": 1}
    cw2 = _cw([("533900011", "U", "A", 100.0), ("533900012", "U", "B", 100.0)])
    assert r.main_keys(cw2, KEYS)[1]["n_main"].tolist() == [2]


def _pipeline():
    """Two 1 km meshes: M1 sits wholly in A, M2 straddles A/B; plus one mesh the old allocation lacks."""
    parents = pd.DataFrame({"mesh_1km": ["53390001", "53390002", "53390003"], "kw": [400.0, 400.0, 40.0]})
    cells = r.children_of("53390001") + r.children_of("53390002") + ["533900031"]
    cw = _cw([(c, "U", "A", 100.0) for c in r.children_of("53390001")]
             + [("533900021", "U", "A", 100.0), ("533900022", "U", "A", 100.0),
                ("533900023", "U", "B", 100.0), ("533900024", "U", "B", 100.0)]
             + [("533900031", "U", "B", 100.0)])
    areas = pd.Series(100.0, index=cells)
    old = pd.DataFrame({"mesh_1km": ["53390001", "53390002"], "utility": "U", "station_id": ["A", "A"]})
    return parents, cells, cw, areas, old


def test_partitioned_acceptance_on_a_small_example():
    parents, cells, cw, areas, old = _pipeline()
    cv, _ = r.split_equal(parents, cells, ["kw"])
    norm, _, rep = r.rollup(cv, cw, areas, KEYS, ["kw"])
    # totals conserve; no station lost
    assert norm["kw"].sum() == pytest.approx(parents["kw"].sum()) and rep["uncovered"] == {"kw": 0.0}
    assert set(norm["station_id"]) == {"A", "B"}
    # per-cell shares folded into per-parent shares
    cell_shares = cw.assign(share=1.0)[["mesh_code", "utility", "station_id", "share"]]
    shares = r.shares_by_parent(cell_shares)
    assert shares.groupby("mesh_1km")["share"].sum().round(12).eq(1.0).all()
    _, per_parent = r.main_keys(cw, KEYS)
    mv = r.decompose_movement(parents, old, shares, per_parent, KEYS, ["kw"]).set_index("class")
    assert mv.loc["not straddling", "kw_moved"] == 0.0                    # non-straddlers match the old roll-up
    assert mv.loc["straddling", "kw_moved"] == pytest.approx(200.0)       # half of M2 left A
    assert mv.loc["not in the old allocation", "kw_value"] == 40.0
    assert mv["meshes"].sum() == 3 and mv["kw_value"].sum() == pytest.approx(840.0)  # the classes are the whole


def test_decompose_movement_refuses_a_repeated_parent_in_the_old_allocation():
    parents, cells, cw, areas, old = _pipeline()
    shares = r.shares_by_parent(cw.assign(share=1.0)[["mesh_code", "utility", "station_id", "share"]])
    _, per_parent = r.main_keys(cw, KEYS)
    twice = pd.concat([old, old.iloc[:1].assign(station_id="B")])
    for frame in (twice, twice.iloc[::-1]):   # the answer must not depend on row order: it refuses
        with pytest.raises(ValueError):
            r.decompose_movement(parents, frame, shares, per_parent, KEYS, ["kw"])
