"""The lens loader (db/pub/load_lens.py): what it prepares from the inputs, and the statements of its one transaction. The database is not involved."""
import hashlib
import json
import pathlib
import sys

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "db" / "pub"))
import load_lens  # noqa: E402

from dt.publish import lens  # noqa: E402


def run_of(values):
    return np.asarray(values, dtype="<f2").tobytes()


def series_row(key, scale):
    gross = np.full(lens.HOURS, scale)
    pv = np.full(lens.HOURS, scale / 4)
    return {"key": key, "gross": run_of(gross), "pv": run_of(pv), "net": run_of(gross - pv)}


def square(x0):
    return {"type": "Polygon", "coordinates": [[[x0, 35.0], [x0 + 0.1, 35.0], [x0 + 0.1, 35.1], [x0, 35.1], [x0, 35.0]]]}


def world():
    inputs = {"version": 1, "meshes": 3, "units": [{"key": "Aken1", "pref_code": "01", "name_ja": "n1", "city_codes": 1, "meshes": 2}, {"key": "Aken2", "pref_code": "01", "name_ja": "n2", "city_codes": 1, "meshes": 1},
                                                   {"key": "Bken1", "pref_code": "02", "name_ja": "n3", "city_codes": 1, "meshes": 0}],
              "prefectures": [{"code": "01", "name_ja": "A"}, {"code": "02", "name_ja": "B"}],
              "pairs": [["U/1", "Aken1", 2, 3.0, 3.0], ["U/1", "Aken2", 1, 1.0, 1.0]]}
    geometry = {"version": 1, "municipality": {"Aken1": square(139.0), "Aken2": square(139.1)}, "prefecture": {"01": square(139.0), "02": square(140.0)}}
    return inputs, geometry, [series_row("U/1", 8.0)], {"U/1"}


def test_prepare_builds_units_frames_and_the_definitions_the_rollback_removes():
    prepared = load_lens.prepare(*world())
    units = prepared["units"]
    assert [(u["lens"], u["unit_key"], u["grain"]) for u in units] == [("municipality", "Aken1", "hourly"), ("municipality", "Aken2", "hourly"), ("municipality", "Bken1", None),
                                                                        ("prefecture", "01", "hourly"), ("prefecture", "02", None)]
    assert units[2]["geometry"] is None and units[2]["centre_lon"] is None, "a unit with no polygon has a null geometry and no label point"
    assert units[0]["geometry"] and json.loads(units[0]["geometry"])["type"] in ("Polygon", "MultiPolygon")
    assert sorted(prepared["frames"]) == sorted((n, v) for n in lens.LENSES for v in lens.VARIABLES)
    assert len(prepared["frames"][("municipality", "net")]) == lens.HOURS * 3 * 2 and len(prepared["frames"][("prefecture", "pv")]) == lens.HOURS * 2 * 2
    assert set(prepared["definitions"]) | {"lens_inputs_sha256"} == set(load_lens.definition_names())


def test_an_allocated_station_the_register_does_not_hold_is_loaded_as_a_station_with_no_series_and_counted_in_neither_served_count():
    """The allocation is on the grid crosswalk's basis, not the published one (224 of its 6,105 keys are not register keys, the Lead's ruling of 2026-11-14): such a station carries no value, its
    weight lowers the coverage of its unit and counts in the unserved weight share, and it is recorded apart (lens_unregistered_*, internal) and never as a station of the register."""
    inputs, geometry, series, register = world()
    inputs["pairs"] = inputs["pairs"] + [["U/ghost", "Aken1", 2, 4.0, 4.0]]                     # a key the register does not hold, with weight in Aken1
    prepared = load_lens.prepare(inputs, geometry, series, register)
    d = prepared["definitions"]
    assert d["lens_unregistered_stations"] == ("1", "stations, allocation basis, internal, not published") and d["lens_unregistered_meshes"] == ("2", "meshes")
    assert d["lens_unregistered_weight_share_demand"][0] == f"{4.0 / 8.0:.4f}" and d["lens_unserved_weight_share_demand"][0] == f"{4.0 / 8.0:.4f}"
    assert d["lens_unserved_stations"] == ("0", "stations") and d["lens_residual_stations"] == ("0", "stations"), "neither served station count holds the unregistered station"
    assert prepared["report"]["unregistered"]["stations"] == ["U/ghost"] and prepared["report"]["unserved"]["stations"] == []
    units = {u["unit_key"]: u for u in prepared["units"] if u["lens"] == "municipality"}
    assert units["Aken1"]["coverage_demand"] == round(3.0 / 7.0, 4), "its weight is in the denominator of the unit's coverage and has no value in the numerator"
    assert set(d) | {"lens_inputs_sha256"} == set(load_lens.definition_names())


def test_no_route_reads_an_unregistered_definition():
    """The member-visible station counts are residual.stations and residual.unservedStations; the unregistered counts are stored for the build record and read by no route."""
    from dt.api import store as pubstore
    served = list(pubstore.PubStore.LENS_RESIDUAL) + [f"lens_residual_energy_mwh_{v}" for v in ("net", "pv", "demand")] + [f"lens_unserved_weight_share_{v}" for v in ("pv", "demand")]
    assert not [n for n in served if "unregistered" in n]
    source = (ROOT / "dt" / "api" / "store.py").read_text(encoding="utf-8") + (ROOT / "dt" / "api" / "app.py").read_text(encoding="utf-8")
    assert "unregistered" not in source


def test_the_script_is_one_transaction_that_compares_every_frame_inside_the_database_and_rolls_back_unless_told():
    prepared = load_lens.prepare(*world())
    prepared["definitions"]["lens_inputs_sha256"] = ("x", "sha256")
    sql = load_lens.script("R1", prepared, commit=False)
    assert sql.startswith("BEGIN;") and sql.rstrip().endswith("ROLLBACK;") and sql.count("BEGIN;") == 1
    frame = prepared["frames"][("prefecture", "net")]
    assert hashlib.md5(frame).hexdigest() in sql and f"'prefecture', 'net', {len(frame)}" in sql
    assert "RAISE EXCEPTION 'a lens frame read back differs from the build'" in sql
    assert load_lens.script("R1", prepared, commit=True).rstrip().endswith("COMMIT;")
    assert "INSERT INTO pub.lens_unit" in sql and "INSERT INTO pub.lens_frame" in sql and "proprietary" not in sql and "validation" not in sql


def test_loaded_reads_the_report_line_only():
    assert load_lens.loaded("x\nloaded\t5\t6\n") == (5, 6) and load_lens.loaded("loaded\t5\n") is None
