"""db/migration_txn.py: a migration file and its ledger row are one transaction, unless the file cannot be (lead audit 2026-11-03, finding 2).

No database here. The rule is a pure function of the file's text, so it is proved on planted files and then read over every real migration.
"""
import pathlib
import re
import sys

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "db"))
import migration_txn as mt  # noqa: E402

FILES = sorted((REPO / "db").glob("migrate_*.sql"))


def test_a_bare_file_runs_in_one_transaction_with_its_ledger_row():
    args, stream, recorded = mt.stream_for(b"CREATE TABLE t(a int);\nINSERT INTO t VALUES (1)", "044", "migrate_044_x.sql", "0123456789abcdef")
    assert args == ["-1", "-f", "-"] and recorded
    text = stream.decode("ascii")
    assert text.index("CREATE TABLE t") < text.index("INSERT INTO metadata.schema_migrations")
    assert "VALUES ('044','migrate_044_x.sql','0123456789abcdef','apply_migrations.py')" in text
    assert "\n;\n" in text          # a last statement with no semicolon cannot swallow the ledger insert


@pytest.mark.parametrize("sql", ["BEGIN;\nCREATE TABLE t(a int);\nCOMMIT;\n", "  start transaction;\nSELECT 1;\ncommit;", "SELECT 1;\nEND;"])
def test_a_file_with_its_own_transaction_is_left_alone(sql):
    assert mt.plan(sql) == "own"
    args, stream, recorded = mt.stream_for(sql.encode(), "044", "migrate_044_x.sql", "ab")
    assert (args, stream, recorded) == ([], sql.encode(), False)


@pytest.mark.parametrize("sql", ["CREATE INDEX CONCURRENTLY i ON t(a);", "VACUUM t;", "ALTER SYSTEM SET work_mem = '1GB';", "ALTER TYPE mood ADD VALUE 'ok';",
                                 "CREATE DATABASE d;", "\x5cconnect other\nSELECT 1;"])
def test_a_file_that_cannot_sit_in_a_transaction_is_run_as_before(sql):
    assert mt.plan(sql) == "plain"
    assert mt.stream_for(sql.encode(), "044", "migrate_044_x.sql", "ab")[2] is False


def test_words_in_comments_and_plpgsql_blocks_decide_nothing():
    sql = ("-- BEGIN; and COMMIT; in a line comment, and CONCURRENTLY too\n/* VACUUM; BEGIN;\nCOMMIT; */\n"
           "DO $$ BEGIN PERFORM 1; END $$;\nCREATE TABLE t(a int);\n")
    assert mt.plan(sql) == "single"
    plpgsql = "DO $$\nBEGIN\n  PERFORM 1;\nEND\n$$;\n"
    assert mt.plan(plpgsql) == "single"


def test_the_ledger_insert_accepts_only_the_forms_the_repository_produces():
    assert "VALUES ('009','migrate_009_msm_site.sql','deadbeef00000000'" in mt.ledger_sql("009", "migrate_009_msm_site.sql", "deadbeef00000000")
    for bad in (("9'; DROP TABLE x;--", "f.sql", "ab"), ("009", "a'b.sql", "ab"), ("009", "f.sql", "xyz"), ("", "f.sql", "ab")):
        with pytest.raises(ValueError):
            mt.ledger_sql(*bad)


def test_every_real_migration_is_planned_and_none_is_left_unrecognised():
    # Reads the repository, so a new file with a statement that cannot run in a transaction shows up here as 'plain' and is a decision, not an accident.
    plans = {f.name: mt.plan(f.read_text(encoding="utf-8")) for f in FILES}
    assert len(plans) >= 30 and set(plans.values()) <= {"single", "own", "plain"}
    assert "plain" not in plans.values(), [n for n, p in plans.items() if p == "plain"]
    assert "single" in plans.values() and "own" in plans.values()


def test_the_apply_loop_goes_through_the_planner_and_no_longer_records_after_a_bare_file():
    text = (REPO / "db" / "apply_migrations.py").read_text(encoding="utf-8")
    assert "migration_txn.stream_for(" in text and "if not recorded:" in text
    assert "VALUES ('{v}','{b}','{s}'" not in text       # the old second call, which a failure between the two statements could skip


# ---- checksum repair: db/checksum_repairs.txt, apply_migrations.py --repair, and what --verify and --status call each state ----------------------------------------

OLD, NEW, OTHER = "0123456789abcdef", "fedcba9876543210", "aaaaaaaaaaaaaaaa"
LEDGER = REPO / "db" / "checksum_repairs.txt"


def test_the_ledger_reads_one_line_per_version_and_skips_comments_and_blanks():
    text = f"# header\n\n018|{OLD}|{NEW}|comment text only\n  030|{OTHER}|{NEW}|message text only  \n"
    assert mt.parse_repairs(text) == {"018": (OLD, NEW, "comment text only"), "030": (OTHER, NEW, "message text only")}
    assert mt.parse_repairs("") == {}


@pytest.mark.parametrize("line", [f"18|{OLD}|{NEW}|r", f"018|{OLD}|{NEW}|", f"018|{OLD}|{NEW}", f"018|{OLD.upper()}|{NEW}|r", f"018|{OLD[:15]}|{NEW}|r",
                                  f"018|{OLD}|{OLD}|r", f"018 {OLD} {NEW} r", f"018|{OLD}|x{NEW[1:]}|r"])
def test_a_malformed_ledger_line_is_refused(line):
    with pytest.raises(ValueError):
        mt.parse_repairs(line)


def test_a_version_listed_twice_is_refused():
    with pytest.raises(ValueError, match="twice"):
        mt.parse_repairs(f"018|{OLD}|{NEW}|a\n018|{NEW}|{OTHER}|b\n")


@pytest.mark.parametrize("recorded, current, repair, want", [
    (OLD, OLD, None, mt.APPLIED),                        # the file is what was applied
    ("", OLD, None, mt.APPLIED),                         # a row registered without a digest (001 to 008): nothing to compare, as before
    (None, OLD, None, mt.APPLIED),
    (OLD, None, None, mt.APPLIED),                       # no file in this checkout: nothing to compare, as before
    (NEW, NEW, (OLD, NEW, "r"), mt.APPLIED),             # repaired: the line stays as the record and changes nothing
    (OLD, OLD, (OLD, NEW, "r"), mt.APPLIED),             # the ledger line landed before the edit: still clean
    (OLD, NEW, (OLD, NEW, "r"), mt.PENDING),             # the reviewed edit, waiting for --repair
    (OLD, NEW, None, mt.TAMPERED),                       # the same edit with no ledger line is tampering
    (OLD, OTHER, (OLD, NEW, "r"), mt.TAMPERED),          # the file changed beyond what the ledger explains
    (OTHER, NEW, (OLD, NEW, "r"), mt.TAMPERED),          # the database records something the ledger never saw
])
def test_each_checksum_state(recorded, current, repair, want):
    assert mt.checksum_state(recorded, current, repair) == want


def test_the_repair_plan_moves_only_old_to_new_and_skips_what_has_nothing_to_move():
    repairs = {"018": (OLD, NEW, "r"), "030": (OLD, NEW, "r"), "034": (OLD, NEW, "r")}
    recorded = {"018": OLD, "030": NEW}                  # 034 is not applied on this database
    current = {"018": NEW, "030": NEW, "034": NEW}
    updates, skipped, refusals = mt.repair_plan(repairs, recorded, current)
    assert updates == [("018", OLD, NEW)] and refusals == []
    assert [v for v, _ in skipped] == ["030", "034"] and "already repaired" in skipped[0][1] and "not applied" in skipped[1][1]


@pytest.mark.parametrize("recorded, current, sealed, why", [
    ({"018": OTHER}, {"018": NEW}, (), "the database records"),             # neither old nor new: never overwritten
    ({"018": ""}, {"018": NEW}, (), "no digest"),                           # a row with no digest is not realigned to one
    ({"018": OLD}, {"018": OTHER}, (), "the file hashes to"),               # the file changed again after its line was written
    ({"018": OLD}, {"018": OLD}, (), "the file hashes to"),                 # the line landed but the edit did not
    ({"018": OLD}, {}, (), "no db/migrate_018"),                            # no file for the version
    ({"018": OLD}, {"018": NEW}, {"018": "sealed"}, "sealed"),              # a sealed version is never repaired
])
def test_every_other_case_is_a_refusal(recorded, current, sealed, why):
    updates, skipped, refusals = mt.repair_plan({"018": (OLD, NEW, "r")}, recorded, current, sealed)
    assert updates == [] and skipped == [] and len(refusals) == 1 and why in refusals[0]


def test_one_refusal_is_reported_beside_the_updates_so_the_caller_can_change_nothing():
    repairs = {"018": (OLD, NEW, "r"), "030": (OLD, NEW, "r")}
    updates, _, refusals = mt.repair_plan(repairs, {"018": OLD, "030": OTHER}, {"018": NEW, "030": NEW})
    assert updates == [("018", OLD, NEW)] and len(refusals) == 1          # apply_migrations._repair exits on any refusal before it writes


def test_the_repair_runs_in_one_transaction_and_carries_the_values_as_a_psql_variable_only():
    args, stream = mt.repair_stream([("018", OLD, NEW), ("030", OTHER, NEW)])
    assert args[:3] == ["-1", "-f", "-"] and args[3:] == ["-v", f"repairs=018:{OLD}:{NEW},030:{OTHER}:{NEW}"]
    sql = stream.decode("ascii")
    assert sql == mt.REPAIR_SQL                                            # the statement never carries a value: the same text for any list
    assert ":'repairs'" in sql and "FOR UPDATE" in sql and "IS DISTINCT FROM old_sha" in sql and "RAISE EXCEPTION" in sql
    assert "BEGIN;" not in sql and "COMMIT;" not in sql                    # psql -1 owns the transaction, so a raise rolls every row back


@pytest.mark.parametrize("updates", [[], [("18", OLD, NEW)], [("018", OLD, "x" * 16)], [("018", OLD + "0", NEW)], [("018';--", OLD, NEW)]])
def test_the_repair_stream_refuses_anything_but_versions_and_digests(updates):
    with pytest.raises(ValueError):
        mt.repair_stream(updates)


def test_the_committed_ledger_parses_and_each_new_digest_is_the_file_as_committed_now():
    # A later edit of a listed file without a new line here fails this test, so the ledger cannot fall behind the files it explains.
    import hashlib
    repairs = mt.parse_repairs(LEDGER.read_text(encoding="utf-8"))
    assert repairs
    for v, (old, new, reason) in repairs.items():
        matches = [f for f in FILES if f.name.startswith(f"migrate_{v}_")]
        assert len(matches) == 1, v
        assert hashlib.sha256(matches[0].read_bytes().replace(b"\r\n", b"\n")).hexdigest()[:16] == new, v
        assert old != new and reason


def test_the_statement_edits_of_552_are_recorded_and_only_for_versions_applied_nowhere():
    # #552: 073 and 079 named the schema proprietary, which left the warehouse of record with the NDA data (#728), in a has_schema_privilege
    # call that raises on a missing schema. Their guard changes a statement, which the ledger admits only for a version no database records:
    # above Flyway's baseline (072), where every file pins the warehouse of record and none has been applied there yet.
    repairs = mt.parse_repairs(LEDGER.read_text(encoding="utf-8"))
    for v in ("073", "079"):
        assert v in repairs and "#552" in repairs[v][2] and repairs[v][2].startswith("statement of a version applied nowhere"), v
    baseline = int(re.search(r'^baselineVersion\s*=\s*"(\d+)"', (REPO / "db" / "flyway" / "warehouse.toml").read_text(encoding="utf-8"), re.M).group(1))
    statement_edits = [v for v, (_, _, reason) in repairs.items() if not reason.startswith("comment and message text only")]
    assert statement_edits and all(int(v) > baseline for v in statement_edits), statement_edits
    # the exception cites its approval, recorded by the Lead on #552 outside the pull request, in the ledger's header and in decision 0064
    approval = "Lead approval 2026-12-11, recorded on #552: https://github.com/Zetrach-Solution/power-grid-digital-twin/issues/552#issuecomment-7610185038"
    assert approval in LEDGER.read_text(encoding="utf-8")
    decision = next((REPO / "docs" / "decisions").glob("0064-*.md")).read_text(encoding="utf-8")
    assert "- 2026-12-11, Lead: a statement edit to an unapplied version above the baseline is admitted" in decision and approval in decision


def test_apply_migrations_wires_repair_behind_the_lock_and_verify_fails_on_pending():
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    from srcnorm import norm
    src = norm((REPO / "db" / "apply_migrations.py").read_text(encoding="utf-8"))
    lock = norm('_dblock.acquire_for_process("apply_migrations")')
    call = norm('if MODE == "--repair":') + norm("_repair()")
    assert src.count(lock) == 1 and src.count(call) == 1
    assert src.index(lock) < src.index(call) < src.index(norm("for v, f, s, b in todo:"))
    assert norm('if MODE in ("--apply", "--repair"):') in src                  # the same branch takes the lock for both modes
    assert norm("sys.exit(1 if bad or pending else 0)") in src                 # a pending repair is not clean
    assert norm("migration_txn.repair_plan(") in src and norm("migration_txn.repair_stream(") in src
    assert norm("if refusals:") in src and src.index(norm("if refusals:")) < src.index(norm("migration_txn.repair_stream("))
