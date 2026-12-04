"""The application's OpenAPI document and its route table, pinned against a checked-in snapshot (tests/unit/snapshots/api_routes.json).

The routes live in feature routers (dt/api/routes/), and create_app includes them in a fixed order. Moving a route between modules must change nothing a
client or the router sees, so two things are held here:
  1. the document `app.openapi()` serialised with json.dumps(sort_keys=True) is byte-identical to the snapshot's;
  2. the list of (path, methods, endpoint name) from `app.routes` is identical in content and in order, because Starlette matches the first route that
     fits (a greedy `{key:path}` route registered too early would take another route's requests).
A change that means to alter a route updates the snapshot in the same pull request, by running this file as a script, so the diff shows what moved.
"""

import json
import pathlib
import sys

REPO = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from dt.api import app as api  # noqa: E402

SNAPSHOT = pathlib.Path(__file__).resolve().parent / "snapshots" / "api_routes.json"


def current():
    """The document and the route table of an application built with a store that is never called."""
    app = api.create_app(object())
    routes = [[r.path, sorted(getattr(r, "methods", None) or []), r.name] for r in app.routes]
    return {"openapi": app.openapi(), "routes": routes}


def pinned():
    return json.loads(SNAPSHOT.read_text(encoding="utf-8"))


def test_the_openapi_document_is_byte_identical_to_the_snapshot():
    assert json.dumps(current()["openapi"], sort_keys=True) == json.dumps(
        pinned()["openapi"], sort_keys=True
    )


def test_the_route_table_is_the_snapshot_in_content_and_order():
    assert current()["routes"] == pinned()["routes"]


def test_the_snapshot_bites_on_a_reordered_or_renamed_route():
    routes = pinned()["routes"]
    assert routes[1:] + routes[:1] != routes
    renamed = [r[:2] + [r[2] + "_x"] if i == 0 else r for i, r in enumerate(routes)]
    assert renamed != current()["routes"]


if __name__ == "__main__":
    SNAPSHOT.parent.mkdir(exist_ok=True)
    SNAPSHOT.write_text(
        json.dumps(current(), sort_keys=True, indent=1) + "\n", encoding="utf-8", newline="\n"
    )
    print(f"wrote {SNAPSHOT.relative_to(REPO).as_posix()}")
