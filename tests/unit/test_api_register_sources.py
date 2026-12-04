"""GET /v1/register-sources: the register of public sources, served only behind the token. The 28 rows are the copy file's (dt/api/register_sources.json, held to the copy file by
test_register_sources_json.py); here the route itself is held: no token is refused, both signed-in audiences get the file, it is not an open route and the gateway does not open it,
and nothing of the catalogue's consent field rides in the body."""
import json
import pathlib
import re
import sys

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "tests" / "unit"))
import test_api_store as store  # noqa: E402
from test_api_disclosure import call, resolve  # noqa: E402

from dt.api import app as api  # noqa: E402

FILE = json.loads((REPO / "dt" / "api" / "register_sources.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def app():
    return api.create_app(store.make_store()[1], resolve=resolve)


def test_no_token_is_refused_before_anything_is_read(app):
    got = call(app, "/v1/register-sources")
    assert got["status"] == 401 and b"source" not in got["body"][:40] and got["headers"][b"cache-control"] == b"no-store"
    assert call(app, "/v1/register-sources", audience="nobody")["status"] in (401, 403)


@pytest.mark.parametrize("audience", ["partner", "internal"])
def test_a_signed_in_member_and_an_internal_caller_get_the_28_rows_as_the_file_holds_them(app, audience):
    got = call(app, "/v1/register-sources", audience=audience)
    assert got["status"] == 200 and got["headers"][b"cache-control"] == b"no-store"
    body = json.loads(got["body"])
    assert body == FILE and len(body["rows"]) == 28
    assert [r["key"] for r in body["rows"]][:2] == ["Hokkaido", "Tohoku"] and {r["group"] for r in body["rows"]} == {"utility", "other"}


def test_the_route_is_not_open_and_the_gateway_does_not_open_it():
    assert "/v1/register-sources" not in api.PUBLIC_PATHS and api.PUBLIC_PATHS == frozenset({"/v1/copy", "/v1/key-numbers"})
    caddy = (REPO / "conf" / "gateway" / "Caddyfile").read_text(encoding="utf-8")
    opened = re.search(r"@public_api \{.*?path ([^\n]+)\n", caddy, re.S).group(1).split()
    assert opened == ["/api/v1/copy", "/api/v1/key-numbers"]


def test_nothing_of_the_catalogue_is_in_the_body_and_a_row_without_a_link_carries_no_address(app):
    body = json.loads(call(app, "/v1/register-sources", audience="partner")["body"])
    text = json.dumps(body, ensure_ascii=False)
    assert '"consent"' not in text and "Not requested" not in text and "catalogue" not in text.lower()
    by = {r["key"]: r for r in body["rows"]}
    assert all(by[k]["pageUrl"] is None and by[k]["termsUrl"] is None for k in ("Curtailment", "Lab list", "Third-party map"))
    assert set(by["FIT per facility"]["vintage"]) == {"en", "ja"} and "vintage" not in by["Hokkaido"]


def test_the_route_reads_no_database(app):
    """It answers from the generated file beside the module: a store whose every statement fails still serves it."""
    class Dead:
        def __call__(self, *a, **k):
            raise AssertionError("the register route must not query the database")
    from dt.api import store as pubstore
    dead = api.create_app(pubstore.PubStore(Dead(), "0.4.1"), resolve=resolve)
    assert call(dead, "/v1/register-sources", audience="partner")["status"] == 200
