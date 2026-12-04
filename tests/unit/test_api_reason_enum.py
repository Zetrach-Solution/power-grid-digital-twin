"""The headroom reasons the API can serve are the reasons the contract lists.

The API reads `reason` straight from pub.headroom_flags (dt/api/store.py), so the words the contract promises must be the words the table's CHECK allows and the words the
build writes. migrate_pub_005 added `no-covariates` to the table and the build; the contract still omitted it, so a client generated from the contract could not type a
reason the API serves. These tests tie the three lists together.
"""
import pathlib
import re

import yaml

from dt.publish import headroom

REPO = pathlib.Path(__file__).resolve().parents[2]
SPEC = yaml.safe_load((REPO / "dt" / "api" / "openapi.yaml").read_text(encoding="utf-8"))


def table_reasons():
    """The words of the newest CHECK on pub_internal.headroom_flags.reason in the migrations (the last migration that sets one wins)."""
    found = None
    for path in sorted((REPO / "db" / "pub").glob("migrate_pub_*.sql")):
        for m in re.finditer(r"reason\s+IN\s*\(([^)]*)\)", path.read_text(encoding="utf-8")):
            if "no-capacity" in m.group(1):
                found = re.findall(r"'([a-z-]+)'", m.group(1))
    assert found, "no migration sets a CHECK on headroom_flags.reason"
    return found


def build_reasons():
    return [headroom.NO_CAPACITY, headroom.SERIES_SHARED, headroom.NO_COVARIATES, headroom.NEGATIVE_DEMAND, headroom.NO_PUBLISHED_FLOW]


def contract_enums():
    out = []

    def walk(node):
        if isinstance(node, dict):
            if "enum" in node and "no-capacity" in node["enum"]:
                out.append([v for v in node["enum"] if v is not None])
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
    walk(SPEC)
    return out


def test_the_build_writes_exactly_the_reasons_the_table_allows():
    assert sorted(table_reasons()) == sorted(build_reasons())


def test_every_place_the_contract_lists_a_reason_lists_exactly_those_words():
    enums = contract_enums()
    assert len(enums) == 2                                      # the 404 body's `reason` and the map's `reasons`
    for e in enums:
        assert sorted(e) == sorted(table_reasons()), e
