"""dt/validate/coverage_reconcile.py reaches the database through dt.db only (issue Zetrach-Solution/power-grid-dt-history#1775, F1): no docker, no subprocess, no superuser, and it has left both debt ledgers.

It runs its queries when imported, so it is read as text here, not imported. The byte-for-byte equivalence of its output with the old route was checked on the live database
(`--json` before and after, `cmp`).
"""
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
SRC = (ROOT / "dt" / "validate" / "coverage_reconcile.py").read_text(encoding="utf-8")
CODE = "\n".join(l for l in SRC.splitlines() if not l.lstrip().startswith("#"))


def test_it_uses_dt_db_and_no_process_of_its_own():
    assert "from dt import db as _db" in CODE and "_db.text(" in CODE
    assert "subprocess" not in CODE and "docker" not in CODE.lower() and "-U" not in CODE and "postgres" not in CODE.lower().replace("postgresql", "")


def test_a_failing_query_is_not_turned_into_zero():
    body = CODE[CODE.index("def q1("):CODE.index("out = {")]
    assert "float(_db.text(sql) or d)" in body and "except" not in body        # dt.db.text raises on a failed statement; the old route returned the default


def test_it_has_left_both_ledgers_of_files_that_reach_the_database_themselves():
    for name in ("superuser_literal_debt.txt", "db_migration_debt.txt"):
        lines = [l.strip() for l in (ROOT / "governance" / name).read_text(encoding="utf-8").splitlines()]
        assert "dt/validate/coverage_reconcile.py" not in lines, name
