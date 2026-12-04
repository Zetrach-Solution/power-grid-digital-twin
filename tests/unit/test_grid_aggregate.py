"""dt.grid.aggregate: nested sums where the source is finer, labelled splits where it is not."""
import numpy as np
import pandas as pd
import pytest

from dt.grid import aggregate as a
from dt.grid import jis_mesh


def test_half_code_per_scheme():
    assert a.half_code("533900013", "half") == "533900013"
    assert a.half_code("5339000132", "quarter") == "533900013"
    # tenth: rows 0-4 are the south half, columns 0-4 the west half; 1 SW, 2 SE, 3 NW, 4 NE
    for code, half in (("5339000100", "1"), ("5339000144", "1"), ("5339000105", "2"), ("5339000149", "2"),
                       ("5339000150", "3"), ("5339000194", "3"), ("5339000155", "4"), ("5339000199", "4")):
        assert a.half_code(code, "tenth") == code[:8] + half, code


def test_bad_codes_and_schemes_are_refused():
    for code, scheme in (("53390001", "half"), ("533900015", "half"), ("5339000100", "quarter"), ("5339000150", "quarter"),
                         ("533900011", "tenth"), ("53390001x2", "tenth"), (None, "half"), (5339000112, "tenth")):
        with pytest.raises(ValueError):
            a.half_code(code, scheme)
    with pytest.raises(ValueError):
        a.half_code("533900011", "eighth")
    with pytest.raises(ValueError):
        a.native_resolution("eighth")


def test_the_tenth_mapping_agrees_with_the_half_mesh_geometry():
    # A 100 m cell is 3" of latitude by 4.5" of longitude within its 1 km mesh, counted from the south-west
    # corner. Its centre must lie inside the bounds jis_mesh gives for the half mesh the rule names.
    lat0, lat1, lon0, lon1 = jis_mesh.mesh_bounds("53390001")           # (lat_min, lat_max, lon_min, lon_max)
    seen = set()
    for row in range(10):
        for col in range(10):
            lat = lat0 + (row + 0.5) * (lat1 - lat0) / 10
            lon = lon0 + (col + 0.5) * (lon1 - lon0) / 10
            half = a.half_code(f"53390001{row}{col}", "tenth")
            b_lat0, b_lat1, b_lon0, b_lon1 = jis_mesh.mesh_bounds(half)
            assert b_lat0 <= lat <= b_lat1 and b_lon0 <= lon <= b_lon1, (row, col, half)
            seen.add(half)
    assert len(seen) == 4                                               # all four halves are reached
    # the test has to be able to fail: a point in the wrong half is outside the bounds the rule names
    sw = jis_mesh.mesh_bounds("533900011")
    assert not (sw[0] <= lat1 - 1e-9 <= sw[1] and sw[2] <= lon1 - 1e-9 <= sw[3])


def _quarters(parent_half, values):
    return pd.DataFrame({"code": [parent_half + d for d in "1234"], "n": values})


def test_extensive_fold_is_a_sum_and_conserves():
    f = pd.concat([_quarters("533900011", [1, 2, 3, 4]), _quarters("533900012", [10, np.nan, 30, 40]),
                   _quarters("533900013", [np.nan] * 4)])
    out = a.fold_nested(f, "code", "quarter", extensive=["n"]).set_index("mesh_code")
    assert out.loc["533900011", "n"] == 10 and out.loc["533900012", "n"] == 80
    assert np.isnan(out.loc["533900013", "n"])                       # no value is NaN, never zero
    assert out["n"].sum() == f["n"].sum()
    assert set(out["native_resolution"]) == {"250m"} and set(out["derivation"]) == {"nested_sum"}
    assert out["n_source_cells"].tolist() == [4, 4, 4]


def test_intensive_fold_is_a_mean_and_weighted_when_asked():
    f = pd.DataFrame({"code": ["5339000100", "5339000101", "5339000144"], "t": [10.0, 20.0, 30.0], "w": [1.0, 1.0, 2.0]})
    out = a.fold_nested(f, "code", "tenth", intensive=["t"]).set_index("mesh_code")
    assert out.loc["533900011", "t"] == 20.0 and out.loc["533900011", "n_source_cells"] == 3
    w = a.fold_nested(f, "code", "tenth", intensive=["t"], weight_col="w").set_index("mesh_code")
    assert w.loc["533900011", "t"] == pytest.approx((10 * 1 + 20 * 1 + 30 * 2) / 4)
    assert set(w["derivation"]) == {"nested_mean"} and set(w["native_resolution"]) == {"100m"}
    zero = a.fold_nested(f.assign(w=0.0), "code", "tenth", intensive=["t"], weight_col="w")
    assert np.isnan(zero["t"].iloc[0])                                    # not quietly the plain mean (20.0)
    assert zero["derivation"].iloc[0] == "undefined_zero_weight" and a.count_undefined(zero) == 1
    assert a.count_undefined(w) == 0


def test_a_missing_value_carries_no_weight():
    # [10, NaN] with weights [1, 1] is 10, not 5: the weight of a row without a value is not in the denominator
    f = pd.DataFrame({"code": ["5339000100", "5339000101", "5339000200"], "t": [10.0, np.nan, np.nan], "w": [1.0, 1.0, 1.0]})
    out = a.fold_nested(f, "code", "tenth", intensive=["t"], weight_col="w").set_index("mesh_code")
    assert out.loc["533900011", "t"] == 10.0
    assert np.isnan(a.fold_nested(f[f["t"].isna()], "code", "tenth", intensive=["t"], weight_col="w")["t"]).all()
    folded = pd.DataFrame({"mesh_code": ["533900011", "533900012"], "t": [10.0, np.nan], "w": [1.0, 1.0]})
    assert a.resum_to_1km(folded, intensive=["t"], weight_col="w")["t"].iloc[0] == 10.0
    # a cell with no value at all is "no data" (NaN, nested_mean), not an undefined weighted mean
    assert a.count_undefined(a.fold_nested(f[f["t"].isna()], "code", "tenth", intensive=["t"], weight_col="w")) == 0
    # valued rows that all have zero or missing weight: undefined, and counted
    z = pd.DataFrame({"code": ["5339000100", "5339000101", "5339000200"], "t": [10.0, 30.0, 5.0], "w": [0.0, np.nan, 2.0]})
    out_z = a.fold_nested(z, "code", "tenth", intensive=["t"], weight_col="w").set_index("mesh_code")
    assert np.isnan(out_z.loc["533900011", "t"]) and out_z.loc["533900011", "derivation"] == "undefined_zero_weight"
    assert out_z.loc["533900021", "t"] == 5.0 and out_z.loc["533900021", "derivation"] == "nested_mean"
    assert a.count_undefined(out_z.reset_index()) == 1
    # the re-sum agrees: no positive weight, no mean
    assert np.isnan(a.resum_to_1km(pd.DataFrame({"mesh_code": ["533900011"], "t": [10.0], "w": [0.0]}),
                                   intensive=["t"], weight_col="w")["t"].iloc[0])


def test_one_call_cannot_mix_extensive_and_intensive_or_double_count():
    f = _quarters("533900011", [1, 2, 3, 4]).assign(t=1.0)
    with pytest.raises(ValueError):
        a.fold_nested(f, "code", "quarter", extensive=["n"], intensive=["t"])
    with pytest.raises(ValueError):
        a.fold_nested(f, "code", "quarter")
    with pytest.raises(ValueError):
        a.fold_nested(pd.concat([f, f]), "code", "quarter", extensive=["n"])


def test_one_km_source_extensive_is_split_and_intensive_is_copied_with_the_label():
    cells = [p + d for p in ("53390001", "53390002") for d in "1234"] + ["533900031", "533900033"]
    src = pd.DataFrame({"mesh_1km": ["53390001", "53390002", "53390003", "53390004"],
                        "pop": [400.0, 80.0, 10.0, 7.0], "temp": [15.0, 16.0, 17.0, 18.0]})
    ext, orphans = a.from_1km(src, "mesh_1km", cells, extensive=["pop"])
    assert orphans == ["53390004"]                                    # reported, not dropped
    e = ext.set_index("mesh_code")["pop"]
    assert e["533900011"] == 100.0 and e["533900022"] == 20.0 and e["533900031"] == 5.0 and e["533900033"] == 5.0
    assert e.sum() == 400 + 80 + 10                                   # conserved except the orphan
    assert set(ext["native_resolution"]) == {"1km"} and set(ext["derivation"]) == {"equal_split"}
    inten, _ = a.from_1km(src, "mesh_1km", cells, intensive=["temp"])
    t = inten.set_index("mesh_code")["temp"]
    assert t["533900011"] == 15.0 and t["533900014"] == 15.0 and t["533900031"] == 17.0      # copied, not divided
    assert set(inten["derivation"]) == {"replicated"}


def test_one_km_source_refuses_duplicates_bad_cells_and_mixed_kinds():
    src = pd.DataFrame({"mesh_1km": ["53390001"], "pop": [1.0], "t": [1.0]})
    for bad in ([53390001], pd.Series([53390001], dtype=object)):           # an integer code matches no cell
        with pytest.raises(ValueError, match="text codes"):
            a.from_1km(src.assign(mesh_1km=bad), "mesh_1km", ["533900011"], extensive=["pop"])
    with pytest.raises(ValueError):
        a.from_1km(pd.concat([src, src]), "mesh_1km", ["533900011"], extensive=["pop"])
    with pytest.raises(ValueError):
        a.from_1km(src, "mesh_1km", ["53390001"], extensive=["pop"])
    with pytest.raises(ValueError):
        a.from_1km(src, "mesh_1km", ["533900011"], extensive=["pop"], intensive=["t"])


def test_resum_equals_the_one_km_table_the_same_source_built():
    # The faithfulness proof in miniature: a 1 km table built from the finer source equals the 500 m cells re-summed.
    fine = pd.DataFrame({"code": [f"53390001{r}{c}" for r in range(10) for c in range(10)]
                                 + [f"53390002{r}{c}" for r in range(3) for c in range(3)]})
    fine["n"] = np.arange(len(fine), dtype=float)
    one_km = fine.assign(mesh_1km=fine["code"].str[:8]).groupby("mesh_1km", as_index=False)["n"].sum()
    folded = a.fold_nested(fine, "code", "tenth", extensive=["n"])
    back = a.resum_to_1km(folded, extensive=["n"])
    assert a.compare(back, one_km, "mesh_1km", ["n"]) == ([], [], [])


def test_compare_names_each_kind_of_difference():
    new = pd.DataFrame({"k": ["a", "b", "c"], "v": [1.0, 2.0, np.nan]})
    old = pd.DataFrame({"k": ["b", "c", "d"], "v": [2.5, np.nan, 4.0]})
    only_new, only_old, diff = a.compare(new, old, "k", ["v"])
    assert only_new == ["a"] and only_old == ["d"] and diff == [("b", "v", 2.0, 2.5)]
    assert a.compare(new, old, "k", ["v"], abs_tol=1.0)[2] == []        # a stated tolerance, not a default


# ---- the geometry test of the 100 m order (the hard stop of the builder) -------------------------------------

def _cell_centre_latlon(code10, swapped=False):
    lat_min, lat_max, lon_min, lon_max = jis_mesh.mesh_bounds(code10[:8])
    row, col = int(code10[8]), int(code10[9])
    if swapped:
        row, col = col, row
    return (lat_min + (row + 0.5) * (lat_max - lat_min) / 10, lon_min + (col + 0.5) * (lon_max - lon_min) / 10)


def test_cells_whose_geometry_agrees_with_their_codes_pass():
    codes = [f"53390001{r}{c}" for r in range(10) for c in range(10)]
    lats, lons = zip(*[_cell_centre_latlon(c) for c in codes], strict=True)
    res = a.check_tenth_geometry(codes, lats, lons)
    assert res["checked"] == 100 and res["mismatched"] == 0 and res["swapped_would_agree"] == 0


def test_a_swapped_row_and_column_is_caught_and_named():
    codes = [f"53390001{r}{c}" for r in range(10) for c in range(10)]
    lats, lons = zip(*[_cell_centre_latlon(c, swapped=True) for c in codes], strict=True)      # the files put the column first
    res = a.check_tenth_geometry(codes, lats, lons)
    # the 10 cells on the diagonal are the same either way; the other 90 are caught, and all say "swapped"
    assert res["mismatched"] == 90 and res["swapped_would_agree"] == 90 and len(res["examples"]) == 5
    # ... which a re-sum to 1 km cannot see: every 1 km total is unchanged
    fine = pd.DataFrame({"code": codes, "n": np.arange(100.0)})
    swapped_codes = [c[:8] + c[9] + c[8] for c in codes]
    a_sum = a.resum_to_1km(a.fold_nested(fine, "code", "tenth", extensive=["n"]), extensive=["n"])
    b_sum = a.resum_to_1km(a.fold_nested(fine.assign(code=swapped_codes), "code", "tenth", extensive=["n"]), extensive=["n"])
    assert a.compare(a_sum, b_sum, "mesh_1km", ["n"]) == ([], [], [])


def test_a_cell_in_the_wrong_place_is_a_mismatch_but_not_a_swap():
    lat, lon = _cell_centre_latlon("5339000123")
    res = a.check_tenth_geometry(["5339000123"], [lat + 0.001], [lon])             # about 110 m north: out of tolerance
    assert res["mismatched"] == 1 and res["swapped_would_agree"] == 0
    assert a.check_tenth_geometry(["5339000123"], [lat], [lon + 0.00005])["mismatched"] == 0   # inside the tolerance


def test_the_geometry_check_refuses_bad_input():
    with pytest.raises(ValueError):
        a.check_tenth_geometry(["5339000123"], [35.0, 35.1], [139.0])
    with pytest.raises(ValueError):
        a.tenth_cell_center("533900012")
