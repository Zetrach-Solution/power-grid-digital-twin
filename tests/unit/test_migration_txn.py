"""db/migration_txn.py: whether a migration file can run in one transaction, as Flyway runs it with its history row.

No database here. The rule is a pure function of the file's text, so it is proved on planted files and then read over every real migration.
"""
import pathlib
import sys

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "db"))
import migration_txn as mt  # noqa: E402

FILES = sorted((REPO / "db").glob("migrate_*.sql"))


def test_a_bare_file_runs_in_one_transaction():
    assert mt.plan("CREATE TABLE t(a int);\nINSERT INTO t VALUES (1)") == "single"


@pytest.mark.parametrize("sql", ["BEGIN;\nCREATE TABLE t(a int);\nCOMMIT;\n", "  start transaction;\nSELECT 1;\ncommit;", "SELECT 1;\nEND;"])
def test_a_file_with_its_own_transaction_is_named_so(sql):
    assert mt.plan(sql) == "own"


@pytest.mark.parametrize("sql", ["CREATE INDEX CONCURRENTLY i ON t(a);", "VACUUM t;", "ALTER SYSTEM SET work_mem = '1GB';", "ALTER TYPE mood ADD VALUE 'ok';",
                                 "CREATE DATABASE d;", "\x5cconnect other\nSELECT 1;"])
def test_a_file_that_cannot_sit_in_a_transaction_is_named_so(sql):
    assert mt.plan(sql) == "plain"


def test_words_in_comments_and_plpgsql_blocks_decide_nothing():
    sql = ("-- BEGIN; and COMMIT; in a line comment, and CONCURRENTLY too\n/* VACUUM; BEGIN;\nCOMMIT; */\n"
           "DO $$ BEGIN PERFORM 1; END $$;\nCREATE TABLE t(a int);\n")
    assert mt.plan(sql) == "single"
    plpgsql = "DO $$\nBEGIN\n  PERFORM 1;\nEND\n$$;\n"
    assert mt.plan(plpgsql) == "single"


def test_every_real_migration_is_planned_and_none_is_left_unrecognised():
    # Reads the repository, so a new file with a statement that cannot run in a transaction shows up here as 'plain' and is a decision, not an accident.
    plans = {f.name: mt.plan(f.read_text(encoding="utf-8")) for f in FILES}
    assert len(plans) >= 30 and set(plans.values()) <= {"single", "own", "plain"}
    assert "plain" not in plans.values(), [n for n, p in plans.items() if p == "plain"]
    assert "single" in plans.values() and "own" in plans.values()


def test_the_hand_written_runner_and_its_ledgers_are_gone():
    # Flyway is the only route that applies a migration (decision 0064, #553): no runner, seal ledger or repair ledger comes back beside it.
    for rel in ("db/apply_migrations.py", "db/SEALED.txt", "db/checksum_repairs.txt"):
        assert not (REPO / rel).exists(), rel
    assert not any(hasattr(mt, name) for name in ("stream_for", "ledger_sql", "parse_repairs", "checksum_state", "repair_plan", "repair_stream"))
