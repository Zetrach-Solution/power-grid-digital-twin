"""dt/publish/legend_scale.py and db/pub/record_legend_scale.py: the map's fixed colour scale, derived from the run's series and recorded with it."""
import math
import pathlib
import sys

import numpy as np
import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "db" / "pub"))
import record_legend_scale as rec  # noqa: E402

from dt.publish import legend_scale as ls  # noqa: E402


def cap95(values):
    """The web fixture's rule, written out independently: sort the absolute values ascending, take index floor(n * 0.95), at least 1."""
    a = sorted(abs(float(x)) for x in values)
    return max(1.0, a[math.floor(len(a) * 0.95)])


def test_the_scale_is_the_fixtures_rule_over_the_pooled_values():
    rng = np.random.default_rng(3)
    arrays = [rng.normal(0, s, 8760).astype("<f2") for s in (2.0, 5.0, 11.0)]
    pooled = np.concatenate([a.astype(np.float32) for a in arrays])
    assert float(ls.legend_scale(arrays)) == pytest.approx(cap95(pooled), abs=1e-4)


def test_the_floor_is_one_megawatt_and_the_value_is_text_with_four_decimals():
    quiet = [np.full(8760, 0.01, dtype="<f2")]
    assert ls.legend_scale(quiet) == "1.0000"
    assert ls.legend_scale([np.full(8760, -7.5, dtype="<f2")]) == "7.5000"


def test_the_order_statistic_has_no_interpolation():
    values = np.arange(100, dtype="<f2")                                   # n = 100: index 95 holds the value 95
    assert ls.legend_scale([values]) == "95.0000"


def test_nothing_or_a_gap_stops_it():
    with pytest.raises(ValueError):
        ls.legend_scale([])
    with pytest.raises(ValueError):
        ls.legend_scale([np.array([1.0, np.nan], dtype="<f2")])


def test_the_series_are_read_in_chunks_in_key_order_and_the_last_short_chunk_ends_it():
    stations = [np.full(8760, float(i), dtype="<f2") for i in range(5)]
    seen = []

    def reader(sql):
        seen.append(sql)
        offset = int(sql.rsplit("OFFSET ", 1)[1])
        return "\n".join(a.tobytes().hex() for a in stations[offset:offset + 2])
    got = list(rec.eligible_series("pgdt_pub", "r1", chunk=2, reader=reader))
    assert [float(a[0]) for a in got] == [0, 1, 2, 3, 4] and len(seen) == 3
    assert all("s.rank_eligible_member" in s and "ORDER BY s.station_key" in s for s in seen)


def test_the_recorded_row_is_one_insert_in_one_transaction_and_a_malformed_value_stops():
    assert rec.script("r1", "12.5000") == ("BEGIN;\nINSERT INTO metadata.build_definition (run_id, name, value, unit) VALUES ('r1', 'legend_scale_mw', '12.5000', 'MW');\nCOMMIT;\n")
    for bad in ("12.5", "-1.0000", "1e3", "x"):
        with pytest.raises(SystemExit):
            rec.script("r1", bad)


def test_the_script_refuses_a_container_that_is_not_the_publication_database(monkeypatch):
    assert ls.NAME == "legend_scale_mw"
    monkeypatch.setenv("DT_PUB_CONTAINER", "pgdt-db")
    with pytest.raises(SystemExit, match="refusing container"):
        rec.apply_pub.container()
