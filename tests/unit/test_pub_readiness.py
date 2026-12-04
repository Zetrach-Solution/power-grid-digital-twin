"""db/pub/readiness.py: the read-only list of what the demo build still lacks in the publication database. A fake connection stands in for the database."""
import pathlib
import sys

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "db" / "pub"))
import readiness as rd  # noqa: E402

from dt.api import store as pubstore  # noqa: E402
from dt.core.seal import FILL_1_TABLES  # noqa: E402
from dt.publish import headroom  # noqa: E402


class Conn:
    """Answers the readiness statements from a dict: sealed run, counts per table, definitions, keys, copy languages."""

    def __init__(self, run="r1", sealed=True, counts=None, definitions=rd.DEFINITIONS, keys=rd.KEY_NUMBERS, langs=(("en", 5), ("ja", 5)), user="pub_api_ro"):
        self.run, self.sealed, self.counts, self.definitions, self.keys, self.langs, self.user = run, sealed, counts or {}, definitions, keys, langs, user
        self.sql = []

    def execute(self, sql, params=()):
        self.sql.append(sql)
        if sql.startswith("SELECT current_user"):
            rows = [(self.user,)]
        elif "d.name = %s" in sql:
            rows = [(self.run, "t")] if self.sealed else []
        elif sql.startswith("SELECT run_id FROM metadata.build_info"):
            rows = [(self.run,)] if self.run else []
        elif sql.startswith("SELECT count(*) FROM "):
            rows = [(self.counts.get(sql.split("FROM ")[1].split(" ")[0], 3),)]
        elif sql.startswith("SELECT name FROM metadata.build_definition"):
            rows = [(d,) for d in self.definitions]
        elif sql.startswith("SELECT key FROM pub.key_number"):
            rows = [(k,) for k in self.keys]
        elif sql.startswith("SELECT lang, count(*)"):
            rows = list(self.langs)
        else:
            raise AssertionError(sql)
        return type("R", (), {"fetchall": lambda s: rows, "fetchone": lambda s: rows[0]})()


ENV = {"PGDT_PUB_DSN_RO": "x", "PGDT_PUB_DSN_INTERNAL": "y", "PGDT_ISSUER": "z"}


def statuses(results):
    return {subject: status for status, subject, _ in results}


def test_a_complete_sealed_run_is_all_ok():
    got = rd.check(Conn(), Conn(user="pub_api_internal"), ENV)
    assert {s for s, _, _ in got} == {"OK"}
    assert len([1 for _, subject, _ in got if subject in FILL_1_TABLES]) == len(FILL_1_TABLES)


def test_an_unsealed_run_is_reported_and_its_tables_are_still_counted():
    got = rd.check(Conn(sealed=False), None, ENV)
    assert got[0][0] == "MISSING" and "unsealed" in got[0][2]
    assert statuses(got)["pub.station"] == "OK"


def test_an_empty_database_stops_at_the_run():
    got = rd.check(Conn(sealed=False, run=None), None, ENV)
    assert len(got) == 1 and got[0][0] == "MISSING" and "no run" in got[0][2]


def test_an_empty_table_a_missing_definition_a_missing_key_and_a_missing_language_are_each_named():
    conn = Conn(counts={"pub.headroom_load": 0}, definitions=[d for d in rd.DEFINITIONS if d != "opening_finding_agreed"],
                keys=[k for k in rd.KEY_NUMBERS if k != "headroom.n_no_value"], langs=(("en", 5),))
    got = statuses(rd.check(conn, Conn(user="pub_api_internal"), ENV))
    assert got["pub.headroom_load"] == "MISSING" and got["build definition opening_finding_agreed"] == "MISSING"
    assert got["key number headroom.n_no_value"] == "MISSING" and got["product text (ja)"] == "MISSING"
    assert got["pub.station"] == "OK" and got["key number headroom.share_of_hours"] == "OK"


def test_internal_tables_are_not_checked_without_the_internal_connection_and_that_is_not_ok():
    got = rd.check(Conn(), None, ENV)
    internal = [s for s, subject, _ in got if subject.startswith("pub_internal.")]
    assert internal and set(internal) == {"NOT CHECKED"}
    assert not any(s == "OK" for s, subject, _ in got if subject.startswith("pub_internal."))


def test_the_api_environment_is_checked_by_name_never_by_value():
    got = rd.check(Conn(), Conn(user="pub_api_internal"), {"PGDT_PUB_DSN_RO": "secret"})
    assert statuses(got)["API environment PGDT_PUB_DSN_RO"] == "OK" and statuses(got)["API environment PGDT_ISSUER"] == "MISSING"
    assert all("secret" not in detail for _, _, detail in got)


def test_a_dsn_that_connects_as_another_role_is_refused_and_an_unset_one_is_skipped():
    with pytest.raises(SystemExit, match="refusing"):
        rd.connect("PGDT_PUB_DSN_RO", {"PGDT_PUB_DSN_RO": "x"}, driver=lambda dsn, **kw: Conn(user="postgres"))
    assert rd.connect("PGDT_PUB_DSN_INTERNAL", {}, driver=lambda dsn, **kw: Conn()) is None
    seen = {}
    assert rd.connect("PGDT_PUB_DSN_RO", {"PGDT_PUB_DSN_RO": "x"}, driver=lambda dsn, **kw: seen.update(kw) or Conn()) is not None
    assert "default_transaction_read_only=on" in seen["options"]


def test_the_names_it_looks_for_are_the_names_the_builders_and_the_api_use():
    assert headroom.MAP_SCALE_NAME in rd.DEFINITIONS and headroom.GRIDLINES_NAME in rd.DEFINITIONS
    assert set(pubstore.PubStore.FRAME_DEFINITIONS) <= set(rd.DEFINITIONS)
    text = (REPO / "dt" / "publish" / "build_record.py").read_text(encoding="utf-8")
    assert "opening_finding_agreed" in text and "share_below_zero_rule_agreed" in text


def test_it_writes_nothing():
    conn = Conn()
    rd.check(conn, Conn(user="pub_api_internal"), ENV)
    assert all(s.lstrip().upper().startswith("SELECT") for s in conn.sql)
