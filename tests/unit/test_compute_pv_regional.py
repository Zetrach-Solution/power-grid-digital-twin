"""The PV generator (dt/foundation/compute_pv_regional_fy2024.py, IWA-83), on fixed data.

The live proof is the check mode against lab_data.pv_regional_gen (87,600 values,
byte for byte). These tests pin the steps that proof depends on, so a change to
one of them fails here before it moves a number.
"""
import importlib
import pathlib
import sys

import numpy as np
import pandas as pd
import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
import dt.foundation.compute_pv_regional_fy2024 as g  # noqa: E402

# The JIS unit curve on 18 fixed hours. Each row: air temperature (deg C), GHI (W/m2), latitude, longitude, day of year,
# hour (JST). The first ten cover every branch: night, twilight (i0h < 10), the 85-degree cosz floor, the three Erbs kt
# bands and high GHI. The last eight are earlier fixed hours.
JIS_HOURS = [
    (10.0, 0.0, 35.68, 139.77, 172.0, 1.0),  # night
    (2.0, 3.0, 43.06, 141.35, 355.0, 22.0),  # night, stray GHI
    (-3.0, 4.0, 43.06, 141.35, 355.0, 8.0),  # twilight, cosz below the 85-degree floor
    (8.0, 30.0, 35.68, 139.77, 80.0, 7.0),  # low sun
    (25.0, 45.0, 26.21, 127.68, 172.0, 20.0),  # sun just set
    (15.0, 60.0, 35.68, 139.77, 172.0, 12.0),  # overcast, kt <= 0.22
    (20.0, 450.0, 35.68, 139.77, 172.0, 12.0),  # mid kt
    (30.0, 1050.0, 35.68, 139.77, 172.0, 12.0),  # clear, kt > 0.80
    (28.0, 980.0, 26.21, 127.68, 172.0, 13.0),  # high GHI, low latitude
    (1.0, 520.0, 43.06, 141.35, 355.0, 12.0),  # winter noon, kt > 0.80
    (5.2, 0.0, 36.89, 129.02, 259.0, 18.0),  # a
    (-7.9, 595.8, 42.65, 133.68, 282.0, 6.0),  # b
    (20.2, 490.1, 35.46, 130.43, 167.0, 12.0),  # c
    (4.8, 564.7, 44.14, 139.22, 51.0, 14.0),  # d
    (6.5, 694.6, 40.29, 135.36, 258.0, 14.0),  # e
    (1.9, 399.1, 27.29, 128.5, 310.0, 6.0),  # f
    (32.6, 530.1, 33.0, 134.98, 324.0, 8.0),  # g
    (9.5, 425.4, 24.63, 140.55, 16.0, 8.0),  # h
]
JIS_WS10 = [0.0, 1.5, 3.0, 6.0, 12.0, 2.0] * 3  # wind at 10 m (m/s) for the annex-3 wind method
# What the pre-migration legacy/pv_etl_pvunit.py's jis_unit returned for them: key (beta, c, azimuth, mount for the wind
# method or '-'). Derived from that file as it stood at 411f1ba3 (its last version on main; git show
# 411f1ba3:legacy/pv_etl_pvunit.py), calling jis_unit on these hours for each key; the generator's copy matched it bit for
# bit on all 108 values when it left main. Pinned so a change to the copy fails here.
JIS_PINNED = {
    (21.8, 21.5, 'dispersed', '-'): [
        0.0, 0.002431171612152664, 0.00333131341923974,
        0.02382611615281044, 0.032915836657439926, 0.04581117433792126,
        0.324348921155099, 0.6835908520035741, 0.6316487330261866,
        0.5551319221991348, 0.0, 0.4779452230513439,
        0.351637893395114, 0.530877796425115, 0.5665071098880725,
        0.3126452368217782, 0.5706355283586947, 0.4552925524724569,
    ],
    (21.8, 21.5, 'south', '-'): [
        0.0, 0.002431171612152664, 0.0033404515630552616,
        0.023738114285825222, 0.032915836657439926, 0.04581772047022731,
        0.3253513609022001, 0.7007479327572149, 0.6352427907066631,
        0.6665358912817924, 0.0, 0.4779452230513439,
        0.35316391665143976, 0.6091457498047617, 0.6090112616970437,
        0.3126452368217782, 0.6597270923703922, 0.5298779980497063,
    ],
    (20.0, 18.4, 'dispersed', '-'): [
        0.0, 0.0024424783355276474, 0.0033442603805537755,
        0.02392129032223533, 0.033087429631718276, 0.046057960263610614,
        0.32787563722001273, 0.6986610917263808, 0.6459550441966385,
        0.5511304977956152, 0.0, 0.4836033729446799,
        0.35570123510942026, 0.5306863065393469, 0.5718331573982994,
        0.3156371969081067, 0.5584108280921198, 0.4471994636002651,
    ],
    (20.0, 18.4, 'south', '-'): [
        0.0, 0.0024424783355276474, 0.0033528715120265686,
        0.023850914733818684, 0.033087429631718276, 0.046063998306636635,
        0.32881056542289705, 0.7150384903066844, 0.649366833479984,
        0.6564017160195127, 0.0, 0.4836033729446799,
        0.3571262618347849, 0.6044807902708077, 0.6119002725918429,
        0.3156371969081067, 0.6490880733989601, 0.5207939664220217,
    ],
    (21.8, 21.5, 'dispersed', 'rack'): [
        0.0, 0.002450610802352061, 0.003357534708982046,
        0.024021043132078302, 0.033242002950776166, 0.046076016746092484,
        0.3100588284378016, 0.6413806194270124, 0.6144897593005518,
        0.5571607469965058, 0.0, 0.46888489032079084,
        0.33439059286683737, 0.5137502638389484, 0.5567057308956215,
        0.3144466653288502, 0.5874040093431844, 0.44560990692731633,
    ],
    (21.8, 21.5, 'dispersed', 'roof'): [
        0.0, 0.0024505886008637065, 0.0033575385704798237,
        0.024022898008323267, 0.03324736720781185, 0.046071425872139526,
        0.30745229043052247, 0.6386085574050027, 0.6147086945572723,
        0.5582345640830527, 0.0, 0.468432251108915,
        0.33129752235275495, 0.5125229779900023, 0.5568439925030219,
        0.31477038721549583, 0.589453693012683, 0.4451317915779313,
    ],
}


@pytest.mark.parametrize("key", sorted(JIS_PINNED))
def test_jis_unit_returns_the_pinned_values(key):
    beta, cc, az, mount = key
    cols = [np.array(c) for c in zip(*JIS_HOURS, strict=True)]
    kw = {"az": az} if mount == "-" else {"ws10": np.array(JIS_WS10), "mount": mount}
    got = g.jis_unit(*cols, beta, cc, **kw)
    np.testing.assert_allclose(got, JIS_PINNED[key], rtol=1e-12, atol=0)


def test_county_names_are_stripped_for_the_centroid_match():
    assert g.norm_nogun("福島県西白河郡西郷村") == "福島県西郷村"  # cjk-ok: data
    assert g.norm_nogun("東京都 千代田区") == "東京都千代田区"  # cjk-ok: data


def _cap(rows):
    return pd.DataFrame(rows, columns=["muni", "utility"] + list(g.COLK.values()))


def test_an_unmatched_municipality_takes_its_prefecture_mean_and_the_nearest_point():
    # The prefecture pattern needs two or three characters before the prefecture suffix, as real names have.
    cap = _cap([["AB県甲市", "X", 1, 0, 0, 0], ["AB県乙市", "X", 2, 0, 0, 0], ["AB県丙町", "X", 4, 0, 0, 0]])  # cjk-ok: data
    cen = pd.DataFrame({"muni": ["AB県甲市", "AB県乙市"], "lat": [35.0, 36.0], "lon": [139.0, 139.0]})  # cjk-ok: data
    pts = pd.DataFrame({"cite": [7, 8, 9], "lat": [35.0, 35.5, 36.0], "lon": [139.0, 139.0, 139.0]})
    gp, n_miss = g.assign(cap, cen, pts)
    assert n_miss == 1
    got = dict(zip(gp["cite"], gp["ac_lt10_kw"], strict=True))
    assert got == {7: 1, 8: 4, 9: 2}         # the third town falls back to (35.5, 139.0), nearest to point 8


def _piv(values):
    idx = pd.Index(["2024-08-01 11:00:00", "2024-08-01 12:00:00", "2024-08-01 13:00:00"])
    return {"roof": pd.DataFrame({7: values}, index=idx), "rack": pd.DataFrame({7: [v / 2 for v in values]}, index=idx)}


def test_an_area_series_applies_the_overload_ratio_and_clips_at_ac():
    gp = pd.DataFrame({"utility": ["X"], "cite": [7], "ac_lt10_kw": [1000.0], "ac_10_50_kw": [0.0],
                       "ac_50_2000_kw": [2000.0], "ac_ge2000_kw": [0.0]})
    rows, skipped = g.area_series(gp, _piv([0.0, 0.5, 2.0]))
    assert skipped == []
    # lt10: min(1000*1.080*roof, 1000); 50-2000: min(2000*1.196*rack, 2000); kW -> MW, one decimal
    exp = [round((min(1080 * r, 1000) + min(2392 * r / 2, 2000)) / 1000, 1) for r in (0.0, 0.5, 2.0)]
    assert [v for _, _, v in rows] == exp


def test_an_area_below_99_percent_weather_coverage_is_skipped_not_underestimated():
    gp = pd.DataFrame({"utility": ["X", "X"], "cite": [7, 99], "ac_lt10_kw": [100.0, 2.0],
                       "ac_10_50_kw": [0.0, 0.0], "ac_50_2000_kw": [0.0, 0.0], "ac_ge2000_kw": [0.0, 0.0]})
    rows, skipped = g.area_series(gp, _piv([1.0, 1.0, 1.0]))   # point 99 has no weather: 98% covered
    assert rows == [] and skipped == ["X"]


def test_the_canonical_form_is_sorted_with_one_decimal():
    rows = [("TEPCO", "2024-04-01 01:00:00", 2.0), ("CHUBU", "2024-04-01 00:00:00", 10.25)]
    assert g.canonical_csv(rows) == b"CHUBU,2024-04-01 00:00:00,10.2\nTEPCO,2024-04-01 01:00:00,2.0\n"


def test_importing_the_generator_touches_nothing(monkeypatch):
    from dt import db
    monkeypatch.setattr(db, "psql", lambda *a, **k: pytest.fail("database at import"))
    monkeypatch.setattr(db, "text", lambda *a, **k: pytest.fail("database at import"))
    sys.modules.pop("dt.foundation.compute_pv_regional_fy2024", None)
    assert callable(importlib.import_module("dt.foundation.compute_pv_regional_fy2024").main)


def test_apply_refuses_without_allow_db_write(monkeypatch):
    monkeypatch.delenv("ALLOW_DB_WRITE", raising=False)
    with pytest.raises(SystemExit) as e:
        g.apply([("X", "2024-04-01 00:00:00", 1.0)])
    assert "ALLOW_DB_WRITE" in str(e.value.code)
