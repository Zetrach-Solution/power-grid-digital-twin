"""The blend's row rule and key function (IWA-104), and the line endings of the files it writes."""
import ast
import pathlib

import numpy as np
import pandas as pd

from dt.core.naming import norm2, norm2_blend
from dt.validate import stage2_monthly_blend as B


def _frame():
    # sid, pid, pv_mw, hh: same-name stations (Sanda), names that share a key (Yamato), a name
    # with no PV row (pid NaN), and a name whose key is empty.
    return pd.DataFrame({
        "sid": ["三田変電所", "三田変電所", "大和配電塔", "大和(変)", "北町", "北町", "変電所"],  # cjk-ok: data
        "pid": ["0908", "0412", "0847", "CO_山-大和", np.nan, "0001", "9999"],  # cjk-ok: data
        "pv_mw": [19.457, 0.525, 0.5437, 0.6727, 0.0, 1.5, 2.0],
        "hh": [10.0, 10.0, 3.0, 4.0, 5.0, 5.0, 1.0],
    })


def test_row_rule_keeps_the_engines_row():
    got = B.one_row_per_key(_frame())
    assert got.at["三田", "pid"] == "0412"            # lowest station_id within the name; cjk-ok: data
    assert got.at["大和", "sid"] == "大和(変)"          # first name in codepoint order, not lowest id; cjk-ok: data
    assert got.at["北町", "pid"] == "0001"            # a name with a PV row beats one without; cjk-ok: data
    assert "" not in got.index                         # empty keys are dropped


def test_row_rule_ignores_row_order():
    base = _frame()
    want = B.one_row_per_key(base)
    rng = np.random.default_rng(104)
    for _ in range(200):
        got = B.one_row_per_key(base.iloc[rng.permutation(len(base))])
        pd.testing.assert_frame_equal(got, want)


def test_the_blend_keeps_its_own_key_function():
    """Charter section 3: unifying norm2 and norm2_blend is the professor's question."""
    assert B.norm2 is norm2_blend
    assert norm2_blend("勝山変電所 77/6kV") != norm2("勝山変電所 77/6kV")  # cjk-ok: data


def test_importing_the_module_runs_nothing():
    assert B.monthly_rows == [] and B.blend_rows == [] and B.f_bank == {}


def _to_csv_keywords():
    """The keyword arguments of every to_csv call in the module, read from its source."""
    tree = ast.parse(pathlib.Path(B.__file__).read_text(encoding="utf-8"))
    return [{k.arg: ast.literal_eval(k.value) for k in node.keywords}
            for node in ast.walk(tree)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "to_csv"]


def test_the_written_csvs_end_rows_in_lf(tmp_path):
    """Both CSVs are tracked in LF; pandas ends rows in CRLF on Windows unless told otherwise."""
    calls = _to_csv_keywords()
    assert len(calls) == 2                             # stage2_monthly_blind.csv and stage2_blend_validation.csv
    for kw in calls:
        assert kw.get("lineterminator") == "\n"
        out = tmp_path / "rows.csv"
        pd.DataFrame({"utility": ["HOKURIKU", "CHUBU"], "month_cv": [0.115, 0.127]}).to_csv(out, **kw)
        raw = out.read_bytes()
        assert b"\r" not in raw and raw.startswith(b"\xef\xbb\xbf") and raw.count(b"\n") == 3
