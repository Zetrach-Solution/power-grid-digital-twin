"""accuracy_panel: the register-basis mapping, the below-five rule, the blocks kept apart, and the manifest. Synthetic inputs; no database."""
import json

import pandas as pd
import pytest

from dt.validate import accuracy_panel as P


def reg(tier, *engine_ids):
    return {"tier_code": tier, "engine_ids": list(engine_ids)}


def score(area, key, mq, r, cv):
    return {"area": area, "station_key": key, "mq": mq, "r": r, "cv_rmse": cv}


STATIONS = {
    "TEPCO/a": reg(P.T1, "a"), "TEPCO/b": reg(P.T1, "b"), "TEPCO/c": reg(P.T1, "c"), "TEPCO/d": reg(P.T1, "d"), "TEPCO/e": reg(P.T1, "e"), "TEPCO/f": reg(P.T1, "f"),
    "KANSAI/1": reg(P.T1, "k"),                       # a norm2 collision: engine id k belongs to a T1 station and to a station with no tier
    "KANSAI/2": reg(None, "k"),
    "KANSAI/3": reg("T3_proxy", "p"),
    "CHUBU/x": reg("T3_proxy", "x"), "CHUBU/y": reg("T3_proxy", "y"),
}


def scores():
    rows = [score("TEPCO", k, "station", r, cv) for k, r, cv in
            (("a", 0.9, 10.0), ("b", 0.8, 20.0), ("c", 0.7, 30.0), ("d", 0.6, 40.0), ("e", 0.5, 50.0), ("f", 0.4, 60.0))]
    rows += [score("KANSAI", "k", "station", 0.5, 70.0),
             score("KANSAI", "p", "partial", 0.2, 200.0),
             score("KANSAI", "gone", "partial", 0.9, 1.0),          # an engine id no register station owns: drops out
             score("CHUBU", "x", "partial", 0.3, 100.0), score("CHUBU", "y", "partial", 0.5, 300.0),
             score("TEPCO", "unowned", "station", 0.1, 999.0)]
    return pd.DataFrame(rows)


def monthly_blind():
    return pd.DataFrame([{"utility": u, "ratio_med": m, "ratio_min": lo, "ratio_max": hi, "n_months": 12}
                         for u, m, lo, hi in (("TEPCO", 1.071, 0.905, 1.28), ("KANSAI", 1.045, 0.917, 1.359), ("CHUBU", 1.039, 0.873, 1.328), ("HOKKAIDO", 0.958, 0.852, 1.057))])


def test_a_scored_engine_id_no_register_station_owns_drops_out_of_both_blocks():
    whole = P.expand(scores(), STATIONS, True)
    partial = P.expand(scores(), STATIONS, False)
    assert "unowned" not in set(whole.station_key) and "gone" not in set(partial.station_key)


def test_a_collision_counts_once_in_the_whole_station_block_as_its_t1_station():
    whole = P.expand(scores(), STATIONS, True)
    k = whole[whole.station_key == "k"]
    assert list(k.register_key) == ["KANSAI/1"]


def test_the_partial_block_counts_every_register_station_an_engine_id_reaches_and_ignores_the_tier():
    partial = P.expand(scores(), STATIONS, False)
    assert sorted(partial.register_key) == ["CHUBU/x", "CHUBU/y", "KANSAI/3"]


def test_an_area_with_five_or_more_comparisons_shows_medians_and_no_values():
    out = P.panel(scores(), STATIONS, monthly_blind(), ["TEPCO"])["TEPCO"]
    w = out["whole_station"]
    assert (w["n"], w["r_median"], w["cv_rmse_median"], w["values"]) == (6, 0.65, 35.0, [])
    assert out["calibration_area"] is True


def test_an_area_below_five_shows_the_station_values_and_no_median():
    out = P.panel(scores(), STATIONS, monthly_blind(), ["KANSAI"])["KANSAI"]
    w = out["whole_station"]
    assert w["n"] == 1 and w["r_median"] is None and w["cv_rmse_median"] is None
    assert w["values"] == [{"register_key": "KANSAI/1", "r": 0.5, "cv_rmse": 70.0}]
    assert out["calibration_area"] is False


def test_the_threshold_is_exactly_five():
    rows = pd.DataFrame([{"register_key": f"A/{i}", "r": 0.5, "cv_rmse": 10.0} for i in range(5)])
    assert P.summarise(rows)["r_median"] == 0.5
    assert P.summarise(rows.iloc[:4])["r_median"] is None and len(P.summarise(rows.iloc[:4])["values"]) == 4


def test_an_area_with_truth_but_no_t1_station_has_zero_whole_station_comparisons_and_its_partial_block():
    out = P.panel(scores(), STATIONS, monthly_blind(), ["CHUBU"])["CHUBU"]
    assert out["whole_station"]["n"] == 0 and out["partial"]["n"] == 2 and out["partial"]["r_median"] is None


def test_an_area_with_no_station_level_truth_is_named_so_and_keeps_its_monthly_ratio():
    out = P.panel(scores(), STATIONS, monthly_blind(), ["HOKKAIDO"])["HOKKAIDO"]
    assert out["station_level_truth"] is False and out["whole_station"] is None and out["partial"] is None
    assert out["monthly_ratio"] == {"median": 0.958, "min": 0.852, "max": 1.057, "n_months": 12}


def test_there_is_no_pooled_national_entry():
    out = P.panel(scores(), STATIONS, monthly_blind(), ["TEPCO", "KANSAI", "CHUBU", "HOKKAIDO"])
    assert sorted(out) == ["CHUBU", "HOKKAIDO", "KANSAI", "TEPCO"]


def test_build_writes_two_files_with_input_hashes_and_the_counts(tmp_path):
    d = tmp_path / "in"
    d.mkdir()
    scores().to_csv(d / "station_scores.csv", index=False)
    monthly_blind().to_csv(d / "monthly_blind.csv", index=False)
    (d / "run_info.json").write_text(json.dumps({"container": "c", "code_commit": "abc", "runs": {"TEPCO": "r1", "KANSAI": "r2", "CHUBU": "r3", "HOKKAIDO": "r4"}}), encoding="utf-8")
    (d / "tier_notes.json").write_text(json.dumps({"stations": STATIONS}), encoding="utf-8")
    out = tmp_path / "out"
    P.build(d / "station_scores.csv", d / "monthly_blind.csv", d / "run_info.json", d / "tier_notes.json", out, "cmd")
    assert sorted(p.name for p in out.iterdir()) == sorted(P.OUT_FILES)
    m = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert m["counts"] == {"whole_station_register_basis": 7, "partial_register_basis": 3, "scored_rows_engine_id_basis": 12}
    assert set(m["inputs"]) == {"station_scores.csv", "monthly_blind.csv", "run_info.json", "tier_notes.json"} and m["run_ids"]["TEPCO"] == "r1"
    first = (out / "accuracy_panel.json").read_bytes()
    P.build(d / "station_scores.csv", d / "monthly_blind.csv", d / "run_info.json", d / "tier_notes.json", out, "cmd")
    assert (out / "accuracy_panel.json").read_bytes() == first             # deterministic


def test_the_hash_is_of_the_bytes_as_they_are(tmp_path):
    import hashlib
    raw = bytes([120, 13, 10, 121, 13, 10])                      # x CR LF y CR LF
    a = tmp_path / "a"
    a.write_bytes(raw)
    assert P.sha256_of(a) == hashlib.sha256(raw).hexdigest()


def test_it_refuses_to_write_into_the_h0_folder(tmp_path):
    with pytest.raises(SystemExit):
        P.build("s", "m", "r", "t", tmp_path / "artifacts" / "validation" / "h0", "cmd")
