"""The UI copy and the published key numbers answer without a token; every other path still refuses one.

The sign-in page needs both before anyone has a token (the Lead's ruling, 2026-11-02: public by design). So exactly GET /v1/copy and GET /v1/key-numbers answer a request that
carries no credential, and always with the member view of schema pub, whatever credential the request carries. Both directions are held here: what is public is public and
clean of anything the member view hides, and nothing else is.
"""
import json
import pathlib
import sys

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "tests" / "unit"))
import test_api_store as store_tests  # noqa: E402
from test_api_disclosure import call, resolve  # noqa: E402

from dt.api import app as api  # noqa: E402
from dt.api import disclose  # noqa: E402

PUBLIC = ("/v1/copy", "/v1/key-numbers")


def make(log=None):
    db, store = store_tests.make_store()
    return db, api.create_app(store, resolve=resolve, log=log)


def get(app, path, query="", audience=None, **kw):
    return call(app, path, audience=audience, query=query, **kw)


def body(reply):
    return json.loads(reply["body"])


def test_the_public_paths_are_exactly_these_two():
    assert api.PUBLIC_PATHS == frozenset(PUBLIC)


@pytest.mark.parametrize("path", PUBLIC)
def test_a_request_with_no_credential_is_answered(path):
    _, app = make()
    assert get(app, path)["status"] == 200


def test_the_copy_is_nested_by_file_stem_and_language_and_a_row_name_keeps_its_dots():
    _, app = make()
    got = body(get(app, "/v1/copy"))
    assert got == {"shell": {"en": {"Title": "Grid"}, "ja": {"Title": "G"}}, "grid-web": {"en": {"Opening, short": "Opened at the hour"}, "ja": {"Opening, short": "O"}},
                   "headroom": {"en": {"Note. Long": "A note."}, "ja": {}}}


def test_one_language_returns_only_that_language_and_a_bad_or_repeated_one_is_refused():
    _, app = make()
    only = body(get(app, "/v1/copy", "lang=ja"))
    assert all(set(v) == {"ja"} for v in only.values())
    for q in ("lang=fr", "lang=EN", "lang=", "lang=en&lang=ja", "other=1", "lang=en&other=1"):
        assert get(app, "/v1/copy", q)["status"] == 400, q


def test_the_key_numbers_come_back_nested_and_typed_with_the_files_sha_and_without_a_run_id_or_provenance():
    _, app = make()
    got = body(get(app, "/v1/key-numbers"))
    assert got == {"values": {"capture": {"tolerance_lower_pct": -8.5}, "hours_fy2024": 8760, "regions": 10, "stations": {"headline": 5968}, "tiers": {"register": {"flag": True}}},
                   "fileSha256": "s" * 64}
    assert "runId" not in got and "_provenance" not in json.dumps(got)


@pytest.mark.parametrize("path", PUBLIC)
def test_nothing_the_member_view_hides_is_in_either_answer(path):
    _, app = make()
    for audience in (None, "partner", "internal"):
        assert disclose.hidden_paths(body(get(app, path, audience=audience))) == []


@pytest.mark.parametrize("path", PUBLIC)
def test_a_credential_changes_nothing_not_a_member_one_nor_an_internal_one_nor_a_bad_one(path):
    _, app = make()
    anonymous = get(app, path)
    for audience in ("partner", "authenticated", "internal"):
        assert get(app, path, audience=audience)["body"] == anonymous["body"]
    assert get(app, path, headers={"Authorization": "Bearer not-a-token"})["body"] == anonymous["body"]


@pytest.mark.parametrize("path", PUBLIC)
def test_both_are_read_as_the_member_role_only(path):
    db, app = make()
    for audience in (None, "internal"):
        get(app, path, audience=audience)
    assert db.calls and all(view == "member" for view, _ in db.calls)


@pytest.mark.parametrize("path", PUBLIC)
def test_a_run_may_not_be_named_here_either_and_only_get_and_head_are_served(path):
    _, app = make()
    assert get(app, path, "run_id=r1")["status"] == 400
    assert get(app, path, method="HEAD")["body"] == b"" and get(app, path, method="HEAD")["status"] == 200
    for method in ("POST", "PUT", "DELETE", "PATCH"):
        assert get(app, path, method=method)["status"] == 405


def test_the_access_log_records_these_requests_as_public():
    rows = []
    _, app = make(log=rows.append)
    get(app, "/v1/copy")
    get(app, "/v1/key-numbers", audience="internal")
    assert [(r["audience"], r["path"], r["status"]) for r in rows] == [("public", "/v1/copy", 200), ("public", "/v1/key-numbers", 200)]


# ---- the other direction: nothing else is public -------------------------------------------------------------------------------------------------
def sample_url(path):
    return path.replace("{key:path}", "A/1").replace("{key}", "A").replace("{buildHash}", "h")


def every_other_path():
    doc = api.create_app(object()).openapi()["paths"]
    return sorted(p for p in doc if p not in PUBLIC and p not in api.OPEN_PATHS)


def test_every_other_route_still_refuses_a_request_with_no_credential():
    _, app = make()
    paths = every_other_path()
    assert "/v1/version" in paths and "/v1/headroom/map" in paths and len(paths) >= 8
    for path in paths:
        got = get(app, sample_url(path))
        assert got["status"] == 401, (path, got["status"])


@pytest.mark.parametrize("path", ["/v1/copy/", "/v1/copy/x", "/v1/key-numbers/", "/v1/key-numbers/x", "/V1/copy", "/v1//copy", "/v1/copy%2f", "/v1/copy.json", "/v1/copyx", "/v1/key-numbers2", "/copy"])
def test_a_path_that_only_looks_like_a_public_one_is_refused(path):
    _, app = make()
    assert get(app, path)["status"] == 401


def test_an_internal_key_is_never_in_what_a_caller_with_no_credential_can_reach():
    _, app = make()
    seen = [body(get(app, p)) for p in PUBLIC]
    assert all(disclose.hidden_paths(b) == [] for b in seen)
    assert get(app, "/v1/stations/A/1/headroom", "kind=reverse")["status"] == 401
