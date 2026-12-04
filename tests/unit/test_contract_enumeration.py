"""C13 and C28 enumerate tables through pg_class, so the count does not depend on the role that runs them.

information_schema.tables lists only what the current role can use. As pgdt_platform (the default role since Zetrach-Solution/power-grid-dt-history#183) it
saw 0 of the NDA tables the owner sees, and C13 passed with its "frozen bundle excluded" message: a check that quietly
looked at nothing. The static tests hold the source to pg_class; the throwaway test proves the counts agree between the
owner and the default role (skipped unless PGDT_THROWAWAY_CONTAINER names a pgdt_ throwaway; it creates its tables
inside a transaction and rolls back).
"""
import os
import pathlib
import re
import subprocess
import uuid

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
SRC = (REPO / "governance" / "check_contracts.py").read_text(encoding="utf-8")


def _code_lines(src):
    return [l for l in src.splitlines() if not l.lstrip().startswith("#")]


def test_no_contract_enumerates_tables_through_the_information_schema():
    hits = [l.strip() for l in _code_lines(SRC) if "information_schema.tables" in l]
    assert hits == [], hits


def test_c13_and_c28_use_pg_class_with_the_relkinds_the_old_query_covered():
    c13 = SRC[SRC.index("# C13"):SRC.index("# C14")]
    assert "FROM pg_class c JOIN pg_namespace n" in c13 and "n.nspname='proprietary'" in c13
    assert "c.relkind IN ('r', 'p', 'v', 'f')" in c13                    # tables, partitioned tables, views, foreign tables
    c28 = SRC[SRC.index("r = q(\"\"\"SELECT n.nspname, t.relname FROM pg_class t"):SRC.index("_unclassified = ")]
    assert "t.relkind IN ('r', 'p')" in c28 and "n.nspname IN ('canonical','release')" in c28


def _psql(container, sql):
    p = subprocess.run(["docker", "exec", "-i", container, "psql", "-U", "postgres", "-d", "lab_database", "-v", "ON_ERROR_STOP=1", "-q", "-At"],
                       input=sql.encode("utf-8"), capture_output=True, timeout=120)
    assert p.returncode == 0, p.stderr.decode("utf-8", "replace")
    return p.stdout.decode("utf-8").split()


@pytest.mark.skipif(not re.fullmatch(r"pgdt_[a-z0-9_]+", os.environ.get("PGDT_THROWAWAY_CONTAINER", "")),
                    reason="needs PGDT_THROWAWAY_CONTAINER=<a pgdt_ throwaway>")
def test_the_count_is_the_same_for_the_owner_and_for_the_default_role():
    c = os.environ["PGDT_THROWAWAY_CONTAINER"]
    q13 = "SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='proprietary' AND c.relname LIKE 'sm" + chr(92) + "_%' AND c.relkind IN ('r','p','v','f');"
    q28 = "SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='canonical' AND c.relkind IN ('r','p');"
    tok = uuid.uuid4().hex[:8]                  # two copies of this test must not share a name (test_db_test_isolation)
    plant = (f"BEGIN; CREATE TABLE proprietary.sm_planted_{tok} (x int); CREATE TABLE canonical.zz_planted_{tok} (x int); "
             f"REVOKE ALL ON proprietary.sm_planted_{tok}, canonical.zz_planted_{tok} FROM PUBLIC; ")
    owner = _psql(c, plant + q13 + q28 + "ROLLBACK;")
    default = _psql(c, plant + "SET LOCAL ROLE pgdt_platform; " + q13 + q28 + "ROLLBACK;")
    assert owner == default and int(owner[0]) >= 1, (owner, default)
    # and the old query is what hid it: the information schema, run as the default role, sees none of the NDA tables
    old = _psql(c, plant + "SET LOCAL ROLE pgdt_platform; SELECT count(*) FROM information_schema.tables "
                "WHERE table_schema='proprietary' AND table_name LIKE 'sm" + chr(92) + "_%'; ROLLBACK;")
    assert old == ["0"], old
