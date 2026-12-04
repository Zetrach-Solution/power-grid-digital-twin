"""migrate_042 (public_data.national_holiday): what needs no database. The SQL itself is rehearsed in an Operator window."""
import pathlib
import re
import sys

REPO = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "governance"))
import migration_engine_reads as mer  # noqa: E402

SQL = (REPO / "db" / "migrate_042_national_holiday.sql").read_text(encoding="utf-8")
CODE = re.sub(r"--[^\n]*", "", SQL)


def test_it_can_be_rehearsed_in_a_rolled_back_transaction():
    assert mer.refusals(SQL) == []


def test_it_only_creates_and_grants_nothing():
    assert not re.search(r"\b(GRANT|UPDATE|DELETE|DROP|ALTER)\b", CODE)
    assert "REVOKE ALL ON public_data.national_holiday FROM PUBLIC" in SQL


def test_the_four_kinds_and_the_key_and_the_hash_format_are_constrained():
    assert "holiday_date   date    PRIMARY KEY" in SQL
    assert "CHECK (kind IN ('national_holiday', 'substitute_holiday', 'citizens_holiday', 'special_by_act'))" in SQL
    assert "source_sha256 ~ '^[0-9a-f]{64}$'" in SQL


def test_it_is_a_reference_table_with_a_public_catalogue_row_so_the_firewall_list_is_unchanged():
    row = SQL[SQL.index("INSERT INTO metadata.table_catalog"):SQL.index("ON CONFLICT")]
    assert "'public', 'platform', 'reference'" in row and "evaluation_only" not in SQL and "'source'" not in row


def test_no_load_batch_foreign_key_and_no_cjk_in_the_file():
    assert "REFERENCES" not in CODE
    assert not [c for c in SQL if ord(c) > 127]
