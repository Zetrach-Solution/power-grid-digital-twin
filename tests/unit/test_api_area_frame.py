"""GET /v1/areas/frame: one value per area at an hour on the one counted set. No rank is served.

Both views read the member flag from pub (decision 0038, Lead 2026-10-28): the strict flag and its ranking stay internal for the opening finding and are no
longer an input to any area sum. A fake `query` answers the SQL by its shape.
"""
import json
import pathlib
import sys

import numpy as np
import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "tests" / "unit"))
from test_api_disclosure import call, resolve  # noqa: E402

from dt.api import app as api  # noqa: E402
from dt.api import store as pubstore  # noqa: E402


def f16(x):
    return np.array([x], dtype="<f2").tobytes()


class FrameDB:
    """The counted set (member flag): A has two stations (1.5 and 2.5), B has one (-4), C has none. The strict set is no longer read."""

    def __init__(self):
        self.calls = []

    def __call__(self, view, sql, params=()):
        self.calls.append((view, sql, params))
        if sql == pubstore.LATEST_RUN:
            return [{"run_id": "r1"}]
        if "FROM pub.area" in sql:
            return [{"utility": "B"}, {"utility": "A"}, {"utility": "C"}]
        if "FROM pub.station s" in sql:
            assert params[1] == "r1" and params[0] % 2 == 1
            assert "pub_internal" not in sql and "rank_eligible_strict" not in sql and "s.rank_eligible_member" in sql
            return [{"utility": "A", "v": f16(1.5)}, {"utility": "A", "v": f16(2.5)}, {"utility": "B", "v": f16(-4)}]
        raise AssertionError(sql)


def offset(db):
    """The byte offset the station query asked for."""
    return next(params[0] for _, sql, params in db.calls if "FROM pub.station s" in sql)


def make():
    db = FrameDB()
    return db, api.create_app(pubstore.PubStore(db, "0.4.1"), resolve=resolve)


def frame(app, audience, query):
    got = call(app, "/v1/areas/frame", audience=audience, query=query)
    return got["status"], (json.loads(got["body"]) if got["body"] else None)


def test_a_member_gets_the_member_set_sum_per_area_in_the_fixed_order_with_counts_and_no_rank():
    db, app = make()
    status, body = frame(app, "partner", "hour=100&variable=net")
    assert status == 200 and body["hour"] == 100 and body["variable"] == "net" and "runId" not in body
    assert body["areas"] == [{"area": "B", "value": -4.0, "stations": 1, "shareBelowZero": 1.0}, {"area": "A", "value": 4.0, "stations": 2, "shareBelowZero": 0.0},
                             {"area": "C", "value": None, "stations": 0, "shareBelowZero": None}]
    assert all(view == "member" and "pub_internal" not in sql for view, sql, _ in db.calls)
    assert offset(db) == 201                                         # byte offset of hour 100: two bytes each, 1-based


def test_internal_reads_the_same_counted_set_as_a_member_so_the_same_hour_gives_the_same_values_and_counts():
    db, app = make()
    status, body = frame(app, "internal", "hour=100&variable=net")
    member = frame(app, "partner", "hour=100&variable=net")[1]
    assert status == 200 and [(a["area"], a["value"], a["stations"]) for a in body["areas"]] == [("B", -4.0, 1), ("A", 4.0, 2), ("C", None, 0)]
    assert body["areas"] == member["areas"]
    assert not [sql for _, sql, _ in db.calls if "pub_internal" in sql]


def test_equal_values_carry_no_rank_and_the_variables_map_to_the_series_columns():
    class Ties(FrameDB):
        def __call__(self, view, sql, params=()):
            self.calls.append((view, sql, params))
            if "FROM pub.station s" in sql:
                return [{"utility": u, "v": f16(2)} for u in ("A", "B")]
            return super().__call__(view, sql, params)

    db = Ties()
    app = api.create_app(pubstore.PubStore(db, "0.4.1"), resolve=resolve)
    _, body = frame(app, "authenticated", "hour=5&variable=demand")
    assert all("rank" not in a for a in body["areas"]) and "rank" not in json.dumps(body)           # equal sums: nothing orders the areas on the wire
    assert any("ss.gross" in sql for _, sql, _ in db.calls)
    for variable, column in (("net", "ss.net"), ("pv", "ss.pv")):
        db.calls.clear()
        frame(app, "partner", f"hour=1&variable={variable}")
        assert any(column in sql for _, sql, _ in db.calls)


@pytest.mark.parametrize("query", ["", "hour=1", "variable=net", "hour=-1&variable=net", "hour=8760&variable=net", "hour=x&variable=net", "hour=1&variable=gross",
                                   "hour=1&variable=NET", "hour=1.5&variable=net"])
def test_a_bad_hour_or_variable_is_400_before_any_query_runs(query):
    db, app = make()
    status, body = frame(app, "partner", query)
    assert status == 400 and body["code"] == "bad-request" and db.calls == []


def test_the_last_hour_is_served_and_no_audience_is_401_and_an_unknown_run_is_404():
    db, app = make()
    assert frame(app, "partner", "hour=8759&variable=net")[0] == 200 and offset(db) == 2 * 8759 + 1
    assert call(app, "/v1/areas/frame", query="hour=1&variable=net")["status"] == 401

    class NoRun(FrameDB):
        def __call__(self, view, sql, params=()):
            return [] if "run_id FROM" in sql else super().__call__(view, sql, params)

    assert frame(api.create_app(pubstore.PubStore(NoRun(), "0.4.1"), resolve=resolve), "partner", "hour=1&variable=net")[0] == 404


def test_a_member_frame_holds_the_run_id_nowhere_as_a_value():
    from test_api_disclosure import strings_of
    _, app = make()
    member = frame(app, "partner", "hour=100&variable=net")[1]
    internal = frame(app, "internal", "hour=100&variable=net")[1]
    assert "r1" in set(strings_of(internal)) and "r1" not in set(strings_of(member))


def test_the_share_below_zero_is_over_the_counted_set_for_net_only():
    class Mixed(FrameDB):
        def __call__(self, view, sql, params=()):
            if "FROM pub.station s" in sql:
                return [{"utility": "A", "v": f16(x)} for x in (-1.0, -2.0, 3.0, 0.0)] + [{"utility": "B", "v": f16(5.0)}]
            return super().__call__(view, sql, params)

    app = api.create_app(pubstore.PubStore(Mixed(), "0.4.1"), resolve=resolve)
    net = {a["area"]: a for a in frame(app, "partner", "hour=1&variable=net")[1]["areas"]}
    assert net["A"]["shareBelowZero"] == 0.5 and net["B"]["shareBelowZero"] == 0.0 and net["C"]["shareBelowZero"] is None      # zero is not below zero
    pv = frame(app, "partner", "hour=1&variable=pv")[1]["areas"]
    assert all(a["shareBelowZero"] is None for a in pv)
