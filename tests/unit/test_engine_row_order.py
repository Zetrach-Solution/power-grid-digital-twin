"""IWA-101: the engine's roster and covariates must not depend on the order the
database returns rows in. qdf is stubbed, so no database is needed."""
import random

import pandas as pd
import pytest

from dt.engine.estimate.v6_5 import engine as E

# covariates(): households per station name, PV per station.
# Two real stations share one name in Kansai (Sanda), and a bare name and its distribution-tower
# form (Oi) collide on one key. The documented survivor: first name, then lowest station_id.
# cjk-ok-begin: data (station names as the register writes them)
COV_ROWS = [("三田変電所", 12057.0, 800.0, 12747.0), ("大井", 6670.0, 900.0, 5673.0),
            ("大井配電塔", 1634.0, 300.0, 1248.0), ("北野変電所", 5000.0, 400.0, 3000.0)]
PV_ROWS = [("三田変電所", "0908", 19.457, 1.999, 17.458), ("三田変電所", "1410", 0.525, 0.4, 0.125),
           ("大井", "大井", 58.941, 2.542, 56.399), ("大井配電塔", "大井配電塔", 6.052, 1.0, 5.052),
           ("北野変電所", "0400", 3.0, 1.0, 2.0)]
# cjk-ok-end

# roster_levels(): two roster rows share a key that is not in station_levels_v6.csv,
# so the fallback cap x lf_adj shows which one survived (the larger capacity).
# cjk-ok-begin: data (synthetic and real station names)
ROSTER_ROWS = [("試験甲変電所", 900001.0, 10.0, 0.0, "6.6kV"), ("試験甲変電所", 900002.0, 20.0, 0.0, "6.6kV"),
               ("試験乙変電所", 900003.0, 0.0, 7.0, "6.6kV"), ("三田変電所", 900004.0, 38.0, 0.0, "22/6.6kV"),
               ("三田変電所", 900005.0, 5.0, 0.0, "6.6kV")]
# cjk-ok-end


def _stub(order_seed):
    rng = random.Random(order_seed)

    def qdf(sql, names, num=()):
        if "substation_pv" in sql:
            rows = list(PV_ROWS)
        elif "haihen_roster" in sql:
            rows = list(ROSTER_ROWS)
        else:
            rows = list(COV_ROWS)
        rng.shuffle(rows)
        return pd.DataFrame(rows, columns=names)
    return qdf


@pytest.fixture
def run_with_order(monkeypatch, tmp_path):
    # The station levels file lives in the private data root, outside Git: the roster test reads a synthetic one that lists none of
    # the roster's keys, so every level is the fallback cap x lf_adj.
    out = tmp_path / "artifacts" / "out"
    out.mkdir(parents=True)
    (out / "station_levels_v6.csv").write_text("utility,key,level_v6,p_load,cap\nKANSAI,Unrelated,1.0,0.5,2.0\n", encoding="utf-8")
    monkeypatch.setattr(E, "ROOT", str(tmp_path))

    def run(fn, seed):
        monkeypatch.setattr(E, "qdf", _stub(seed))
        return fn()
    return run


def test_covariates_ignore_row_order(run_with_order):
    results = [run_with_order(lambda: E.covariates("KANSAI"), s) for s in range(6)]
    for r in results[1:]:
        pd.testing.assert_frame_equal(results[0], r)
    c = results[0]
    assert c.loc["三田", "pv_mw"] == 19.457          # the lowest station_id keeps its PV; cjk-ok: data
    assert c.loc["大井", "hh"] == 6670.0             # the name first in codepoint order; cjk-ok: data
    assert c.index.is_unique


def test_one_row_per_key_is_the_ruled_rule():
    """IWA-103, option 3: the first name in codepoint order, then the lowest station_id
    within that name. It is not the lowest station_id across names: Yamato with the substation
    suffix keeps the key although Yamato distribution tower has the lower id, as in Chugoku today. A name with no PV row (no
    station_id) comes after one that has it. The input order never matters."""
    # cjk-ok-begin: data (station names as the register writes them)
    rows = [("三田変電所", "1410", 0.525), ("三田変電所", "0908", 19.457),
            ("大和配電塔", "0847", 1.0), ("大和(変)", "CO_山-大和", 2.0),
            ("北野変電所", None, 0.0), ("北野変電所", "0400", 3.0)]
    assert E.norm2("大和(変)") == E.norm2("大和配電塔")         # the two names collide
    for seed in range(6):
        c = pd.DataFrame(random.Random(seed).sample(rows, len(rows)), columns=["sid", "pid", "pv_mw"])
        out = E.one_row_per_key(c)
        assert out.index.is_unique and len(out) == 3
        assert out.loc[E.norm2("三田変電所"), "pid"] == "0908"
        assert out.loc[E.norm2("大和(変)"), "sid"] == "大和(変)"
        assert out.loc[E.norm2("北野変電所"), "pid"] == "0400"
    # cjk-ok-end


def test_roster_ignores_row_order_and_keeps_larger_capacity(run_with_order):
    results = [run_with_order(lambda: E.roster_levels("KANSAI"), s) for s in range(6)]
    for r in results[1:]:
        pd.testing.assert_series_equal(results[0], r)
    lv = results[0]
    lf_adj = float(E._v5.at["KANSAI", "lf_adj"])
    assert lv.loc["試験甲"] == pytest.approx(20.0 * lf_adj)   # the larger of the two rows; cjk-ok: data
    assert list(lv.index) == ["試験甲", "試験乙", "三田"]      # register order (national_id); cjk-ok: data
