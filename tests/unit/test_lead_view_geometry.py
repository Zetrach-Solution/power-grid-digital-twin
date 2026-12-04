"""The geometry extraction: read-only SQL, one shape per register key, and a bad row stops."""
import json

import pytest

from dt.publish import lead_view_geometry as lg

POLY = json.dumps({"type": "MultiPolygon", "coordinates": [[[[0, 0], [1, 0], [1, 1], [0, 0]]]]})


def test_the_query_is_read_only_and_keys_each_polygon_by_utility_and_station_id_the_register_key():
    assert "default_transaction_read_only = on" in lg.SQL and "v.utility || '/' || v.station_id AS key" in lg.SQL
    assert "station_key_map" not in lg.SQL                                      # that table's key is the engine id, not the register key
    assert not any(w in lg.SQL.upper() for w in ("INSERT", "UPDATE", "DELETE", "CREATE", "DROP", "ALTER"))


def test_rows_become_one_shape_and_a_label_point_per_key_and_the_set_line_is_skipped():
    out = lg.parse([["SET"], ["A/x", POLY, "139.5", "35.7"], ["B/y", POLY, "135.1", "34.6"]])
    assert list(out) == ["A/x", "B/y"] and out["A/x"]["c"] == [139.5, 35.7] and out["A/x"]["g"]["type"] == "MultiPolygon"


def test_a_repeated_key_a_non_polygon_a_short_row_or_nothing_stops():
    with pytest.raises(SystemExit, match="twice"):
        lg.parse([["A/x", POLY, "1", "2"], ["A/x", POLY, "1", "2"]])
    with pytest.raises(SystemExit, match="no polygon"):
        lg.parse([["A/x", json.dumps({"type": "Point", "coordinates": [0, 0]}), "1", "2"]])
    with pytest.raises(SystemExit, match="expected 4"):
        lg.parse([["A/x", POLY]])
    with pytest.raises(SystemExit, match="no geometry"):
        lg.parse([["SET"]])


def test_an_existing_output_file_is_never_overwritten(tmp_path):
    f = tmp_path / "o.json"
    f.write_text("x")
    with pytest.raises(SystemExit, match="exists"):
        lg.main(["--out", str(f)])
