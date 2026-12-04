"""GET /v1/stations/{key}/headroom/series (checklist item 3: the card's hourly curve) and the arithmetic it shares with the build."""
import json
import pathlib
import sys

import numpy as np
import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "tests" / "unit"))
from test_api_series import HOURS, RAMP, body, get, make  # noqa: E402

from dt.publish import headroom  # noqa: E402


def expected(kind, capacity=40.0):
    net = RAMP.astype(np.float32).astype(np.float64)
    return np.maximum(((capacity - net) if kind == "load" else (capacity + net)).astype(np.float32), np.float32(0))


@pytest.mark.parametrize("kind", ["reverse", "load"])
def test_the_hourly_headroom_is_capacity_plus_or_minus_net_floored_at_zero(kind):
    got = body(get("partner", "/v1/stations/A/1/headroom/series", f"kind={kind}"))
    assert len(got["values"]) == HOURS and "runId" not in got
    assert np.allclose(got["values"], expected(kind), atol=1e-3)


def test_the_series_reads_back_to_the_stored_reached_value_at_the_ninetieth_percent_position():
    for kind in ("reverse", "load"):
        values = np.array(body(get("partner", "/v1/stations/A/1/headroom/series", f"kind={kind}"))["values"], dtype=np.float32)
        built = headroom.headroom_of(40.0, "z1", RAMP, kind)["reached90"]
        assert np.sort(values)[int(HOURS * 0.1)] == pytest.approx(built, abs=1e-3)


def test_internal_gets_the_run_id_and_nothing_else_differs():
    member, internal = body(get("partner", "/v1/stations/A/1/headroom/series", "kind=reverse")), body(get("internal", "/v1/stations/A/1/headroom/series", "kind=reverse"))
    assert internal == member | {"runId": "r1"}


def test_the_route_is_not_taken_by_the_series_route_whose_key_is_greedy():
    plain = body(get("partner", "/v1/stations/A/1/series"))
    hr = body(get("partner", "/v1/stations/A/1/headroom/series", "kind=reverse"))
    assert "net" in plain and "values" in hr and "net" not in hr


def test_a_station_with_no_value_for_the_kind_is_404_and_a_small_station_is_served():
    assert get("partner", "/v1/stations/N/1/headroom/series", "kind=reverse")["status"] == 404
    assert get("partner", "/v1/stations/NOPE/headroom/series", "kind=reverse")["status"] == 404
    assert get("partner", "/v1/stations/A/2/headroom/series", "kind=reverse")["status"] == 200
    assert get("internal", "/v1/stations/A/2/headroom/series", "kind=reverse")["status"] == 200


@pytest.mark.parametrize("query", ["", "kind=Load", "kind=load&kind=reverse", "kind=other"])
def test_the_kind_is_the_allow_list_of_the_other_headroom_paths(query):
    reply = get("partner", "/v1/stations/A/1/headroom/series", query)
    assert reply["status"] == 404 and json.loads(reply["body"]) == {"code": "not-found", "message": "not found"}


def test_the_shared_arithmetic_floors_at_zero_and_refuses_what_the_build_refuses():
    flow = np.full(HOURS, -30.0, dtype=np.float32)
    assert (headroom.hourly(10.0, flow, "reverse") == 0).all() and (headroom.hourly(10.0, flow, "load") == 40).all()
    assert headroom.hourly(10.0, flow, "load").dtype == np.float32
    for bad in (lambda: headroom.hourly(0, flow, "load"), lambda: headroom.hourly(None, flow, "load"), lambda: headroom.hourly(10.0, flow[:5], "load"),
                lambda: headroom.hourly(10.0, np.full(HOURS, np.nan), "load"), lambda: headroom.hourly(10.0, flow, "other")):
        with pytest.raises(ValueError):
            bad()


def test_the_member_statements_read_only_tables_the_member_role_may_select():
    db, app = make()
    get("partner", "/v1/stations/A/1/headroom/series", "kind=load", app=app)
    assert db.calls and all(view == "member" for view, _ in db.calls) and not [s for _, s in db.calls if "pub_internal." in s]
