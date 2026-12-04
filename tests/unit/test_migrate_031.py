"""migrate_031 is a comparison table: it writes only inside the grid schema and changes nothing the engine reads.

The Lead's ruling for the grid's first variable: canonical.substation_pv stays as it is and the new roll-up feeds
nothing. This reads the migration's text and holds it to that, and holds the contract that checks the result
(C35) to its PENDING shape until the migration is applied.
"""
import pathlib
import re

REPO = pathlib.Path(__file__).resolve().parents[2]
SQL = (REPO / "db" / "migrate_031_grid_pv_capacity.sql").read_text(encoding="utf-8")
CONTRACTS = (REPO / "governance" / "check_contracts.py").read_text(encoding="utf-8")


def _code(sql):
    """The statements without comments or string literals (so a comment saying 'canonical' is not a write)."""
    sql = re.sub(r"--[^\n]*", "", sql)
    return re.sub(r"'(?:[^']|'')*'", "''", sql)


def test_every_table_it_creates_or_fills_is_in_the_grid_schema():
    code = _code(SQL)
    targets = re.findall(r"(?:CREATE TABLE|INSERT INTO|UPDATE|DELETE FROM|DROP TABLE|TRUNCATE(?: TABLE)?)\s+(?:IF NOT EXISTS\s+)?([a-z_\.]+)", code, re.I)
    persistent = [t for t in targets if not t.startswith("_")]
    assert persistent, "found no statements"
    assert all(t.startswith("grid.") for t in persistent), persistent


def test_nothing_the_engine_reads_is_written():
    code = _code(SQL)
    for schema in ("canonical", "public_data", "lab_data", "validation", "release", "proprietary", "metadata"):
        assert not re.search(rf"(INSERT INTO|UPDATE|DELETE FROM|TRUNCATE|ALTER TABLE|DROP TABLE|CREATE TABLE)\s+{schema}\.", code, re.I), schema


def test_it_is_one_transaction_and_read_only_for_the_agent_roles():
    code = _code(SQL)
    assert len(re.findall(r"^BEGIN;", code, re.M)) == 1 and len(re.findall(r"^COMMIT;", code, re.M)) == 1
    assert "REVOKE ALL ON" in code and "FROM PUBLIC" in code
    grants = re.findall(r"GRANT\s+([A-Z, ]+?)\s+ON", code)
    assert grants == ["SELECT"], grants


def test_it_stops_when_the_grid_is_missing_and_says_why():
    assert "needs migrate_026 and migrate_027" in SQL


def test_the_contract_is_pending_until_the_migration_is_applied():
    assert "version = '031'" in CONTRACTS
    assert "migrate_031 is not applied yet: PENDING" in CONTRACTS
