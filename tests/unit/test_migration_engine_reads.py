"""governance/migration_engine_reads.py without a database (IWA-138).

The live half, a planted change caught and an unrelated one passing, is its --self-test.
What is pinned here: the recording covers every query the engine makes, the migration
is refused when it could escape the rollback, a migration that did escape is reported as
ESCAPED, and the session commits nothing.
"""
import importlib.util
import os
import pathlib
import re

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("mer", REPO / "governance" / "migration_engine_reads.py")
mer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mer)

ENGINE_TABLES = {"canonical.haihen_roster", "canonical.mesh_substation_allocation", "canonical.substation_pv",
                 "lab_data.substation_master", "lab_data.pv_regional_gen", "public_data.census_mesh_1km",
                 "public_data.econ_census_mesh_1km", "public_data.flow_estimation_input",
                 "public_data.pv_curtailment_fy2024"}


@pytest.fixture(scope="module")
def queries():
    return mer.engine_queries()


def test_every_area_and_every_engine_query_is_recorded(queries):
    from dt.engine.estimate.v6_5 import engine as E
    calls = len(re.findall(r"\bqdf\(", mer.ENGINE.read_text(encoding="utf-8"))) - 1
    assert calls >= 5
    assert {a for a, _, _ in queries} == set(E.REGIONS)
    assert len(queries) == calls * len(E.REGIONS)


def test_the_recorded_queries_read_what_the_engine_reads(queries):
    read = {o for _, _, s in queries for o in mer.objects(s)}
    assert read == ENGINE_TABLES


def test_each_query_is_for_its_own_area(queries):
    assert all(f"'{a}'" in s for a, _, s in queries)


def test_a_missing_reader_stops_the_tool(monkeypatch):
    monkeypatch.setattr(mer, "READERS", ("covariates", "roster_levels", "residuals"))
    with pytest.raises(mer.CannotRehearse, match="check less"):
        mer.engine_queries(["TEPCO"])


@pytest.mark.parametrize("sql", [
    "BEGIN;\nUPDATE t SET x = 1;\nCOMMIT;",
    "UPDATE t SET x = 1; COMMIT;",                         # on one line (review of Zetrach-Solution/power-grid-dt-history#72, M1)
    "UPDATE t SET x = 1;\nCOMMIT",                         # a final COMMIT with no ;
    "UPDATE t SET x = 1;\ncommit and chain;",              # AND CHAIN: commits, then goes on
    "UPDATE t SET x = 1;\nEND AND NO CHAIN;",
    "UPDATE t SET x = 1;\nEND",
    "SELECT '/*'; COMMIT; SELECT '*/';",                   # a comment opener inside a string
    "START TRANSACTION;",
    "SAVEPOINT a;",
    "ROLLBACK TO a;",
    "\\i other.sql",
    "SELECT 1 \\gexec",                                    # meta-commands mid-line (M2)
    "SELECT 1; \\c other_db",
    "UPDATE t SET x = 1; \\! rm -rf /tmp/x",
    "COPY t TO '/tmp/out.csv';",                           # COPY (S2)
    "COPY t FROM STDIN;",
    "CREATE INDEX CONCURRENTLY i ON t (x);",
    "VACUUM t;",
    "ALTER SYSTEM SET work_mem = '1GB';",
])
def test_a_migration_that_could_escape_the_rollback_is_refused(sql):
    assert mer.refusals(sql)
    with pytest.raises(mer.CannotRehearse, match="^refused before connecting"):
        mer.rehearse(sql, db=object())


@pytest.mark.parametrize("sql", [
    "DO $$\nBEGIN\n  IF true THEN\n    RAISE NOTICE 'x';\n  END IF;\nEND $$;",
    "DO $body$ BEGIN PERFORM 1; END $body$;",
    "-- COMMIT; in a comment\nCREATE VIEW v AS SELECT 1;",
    "/* BEGIN; /* nested COMMIT */ */ ALTER TABLE t ADD COLUMN y int;",
    "CREATE VIEW v AS SELECT CASE WHEN x > 0 THEN 1 ELSE 0 END AS pos FROM t;",
    "CREATE VIEW v AS SELECT CASE WHEN x > 0 THEN 1 END FROM t;",
    "COMMENT ON TABLE t IS 'we COMMIT to this; see \\\\docs';",
    "SELECT E'a \\' COMMIT; b';",
])
def test_ordinary_migrations_are_not_refused(sql):
    assert mer.refusals(sql) == []


def test_existing_migrations_are_refused_only_for_their_own_transaction_control():
    for p in sorted((REPO / "db").glob("migrate_*.sql")):
        why = mer.refusals(p.read_text(encoding="utf-8"))
        assert all(w.startswith("transaction control") for w in why), (p.name, why)


def test_the_session_commits_nothing_and_carries_the_tripwire():
    q = [("TEPCO", "covariates", "SELECT 1"), ("TEPCO", "residuals", "SELECT 2")]
    s = mer.script(q, "UPDATE t SET x = 1")
    statements = [l.strip() for l in s.splitlines() if l.strip()]
    assert statements[0] == "BEGIN;" and statements[-1] == "ROLLBACK;"
    assert "COMMIT" not in s.upper()
    assert "statement_timeout" in s and "current_user" in s
    assert s.count("'before'") == 2 and s.count("'after'") == 2
    assert s.index("'before'") < s.index("'txid', 0") < s.index("UPDATE t SET x = 1") \
        < s.index("'txid', 1") < s.index("'after'")


def test_the_frozen_database_is_refused(monkeypatch):
    monkeypatch.setenv("DT_DSN", "host=localhost port=55432 dbname=lab_database")
    with pytest.raises(mer.CannotRehearse, match="frozen"):
        mer.refuse_frozen()
    monkeypatch.delenv("DT_DSN")
    monkeypatch.setenv("DT_DB_CONTAINER", "frozen_baseline")
    with pytest.raises(mer.CannotRehearse, match="frozen"):
        mer.refuse_frozen()


Q = [("TEPCO", "covariates", "SELECT * FROM public_data.census_mesh_1km"),
     ("TEPCO", "residuals", "SELECT * FROM public_data.flow_estimation_input")]
SAME = ("role|0|0|postgres\nbefore|0|10|5\nbefore|1|20|7\ntxid|0|0|900\nUPDATE 1\n"
        "txid|1|0|900\nafter|0|10|5\nafter|1|20|7\n")


def test_a_moved_result_is_named_and_a_short_answer_is_not_a_pass():
    assert mer.moved(Q, mer.parse(SAME)) == []
    m = mer.moved(Q, mer.parse(SAME.replace("after|0|10|5", "after|0|10|6")))
    assert len(m) == 1 and m[0][:3] == ("TEPCO", "covariates", ["public_data.census_mesh_1km"])
    with pytest.raises(mer.CannotRehearse, match="after"):
        mer.moved(Q, mer.parse(SAME.replace("after|1|20|7\n", "")))
    with pytest.raises(mer.Escaped, match="unknown"):                  # the migration began
        mer.moved(Q, mer.parse(SAME.replace("txid|1|0|900\n", "")))
    with pytest.raises(mer.CannotRehearse, match="tripwire"):          # it never began
        mer.moved(Q, mer.parse(SAME.replace("txid|0|0|900\n", "").replace("txid|1|0|900\n", "")))


def test_a_new_transaction_after_the_migration_is_escaped_even_when_results_agree():
    with pytest.raises(mer.Escaped, match="may be committed"):
        mer.moved(Q, mer.parse(SAME.replace("txid|1|0|900", "txid|1|0|901")))


class _Db:
    def __init__(self, rc, out, err=b""):
        self.P = type("P", (), {"returncode": rc, "stdout": out, "stderr": err})

    def psql(self, *a, **k):
        return self.P()


@pytest.fixture
def plain_env(monkeypatch):
    monkeypatch.delenv("DT_DSN", raising=False)
    monkeypatch.delenv("DT_DB_CONTAINER", raising=False)


def test_a_migration_the_role_cannot_run_is_not_a_pass(plain_env):
    with pytest.raises(mer.CannotRehearse, match="permission denied"):
        mer.rehearse("UPDATE x SET y = 1", areas=["TEPCO"],
                     db=_Db(3, b"role|0|0|pgdt_platform\n", b"ERROR:  permission denied for table x"))


def test_an_escape_wins_over_an_error(plain_env):
    out = b"role|0|0|postgres\ntxid|0|0|900\ntxid|1|0|901\n"
    with pytest.raises(mer.Escaped):
        mer.rehearse("UPDATE x SET y = 1", areas=["TEPCO"], db=_Db(3, out, b"ERROR:  later"))


def test_a_failure_between_the_tripwires_is_not_called_rolled_back(plain_env):
    """psql failed after the first txid and before the second: the migration began and nothing
    here can say it was rolled back (review of Zetrach-Solution/power-grid-dt-history#72 at 3321711)."""
    out = b"role|0|0|postgres\nbefore|0|1|1\ntxid|0|0|900\n"
    with pytest.raises(mer.Escaped, match="unknown") as e:
        mer.rehearse("UPDATE x SET y = 1", areas=["TEPCO"], db=_Db(3, out, b"ERROR:  server closed the connection"))
    assert "nothing was committed" not in str(e.value)


def test_a_failure_before_the_migration_began_is_could_not_rehearse(plain_env):
    with pytest.raises(mer.CannotRehearse, match="before the migration began; nothing was committed"):
        mer.rehearse("UPDATE x SET y = 1", areas=["TEPCO"], db=_Db(3, b"role|0|0|postgres\n", b"ERROR:  x"))


@pytest.mark.parametrize("sql", [
    "UPDATE t SET x = 'unterminated;\nROLLBACK;",
    "UPDATE t SET x = 1; /* never closed",
    "DO $$ BEGIN PERFORM 1;",
    'SELECT "never closed',
])
def test_an_unterminated_literal_or_comment_is_refused(sql):
    assert any("unterminated" in w for w in mer.refusals(sql))


def test_the_role_is_reported(plain_env, queries):
    n = sum(1 for a, _, _ in queries if a == "TEPCO")
    out = "role|0|0|postgres\n" + "".join(f"before|{i}|1|1\n" for i in range(n)) + "txid|0|0|5\ntxid|1|0|5\n" \
        + "".join(f"after|{i}|1|1\n" for i in range(n))
    q, m, role = mer.rehearse("UPDATE x SET y = 1", areas=["TEPCO"], db=_Db(0, out.encode()))
    assert role == "postgres" and m == []


# ---- the Reviewer's follow-ups on Zetrach-Solution/power-grid-dt-history#275 (2026-10-16): it runs the migration on a live database, and says so ---------------------

@pytest.mark.parametrize("err", [b"ERROR:  permission denied to create role", b"psql:<stdin>:40: ERROR:  relation \"x\" does not exist"])
def test_an_error_inside_the_migration_is_could_not_rehearse_not_escaped(plain_env, err):
    out = b"role|0|0|pgdt_platform\nbefore|0|1|1\ntxid|0|0|900\n"                    # the first tripwire came back, the second did not
    with pytest.raises(mer.CannotRehearse, match="stopped on its own error") as e:
        mer.rehearse("CREATE ROLE r", areas=["TEPCO"], db=_Db(3, out, err))
    assert not isinstance(e.value, mer.Escaped)


@pytest.mark.parametrize("err", [b"ERROR:  server closed the connection unexpectedly", b"psql: error: connection to server was lost",
                                 b"ERROR:  canceling statement due to statement timeout", b""])
def test_a_lost_connection_a_cancel_or_silence_between_the_tripwires_is_still_escaped(plain_env, err):
    out = b"role|0|0|postgres\nbefore|0|1|1\ntxid|0|0|900\n"
    with pytest.raises(mer.Escaped, match="unknown"):
        mer.rehearse("UPDATE x SET y = 1", areas=["TEPCO"], db=_Db(3, out, err))


def test_the_usage_and_the_docstring_say_up_front_that_it_runs_on_a_live_database(capsys):
    assert "EXECUTES THE MIGRATION ON A LIVE DATABASE" in mer.__doc__.split("Why this exists")[0]
    with pytest.raises(SystemExit):
        mer.main(["--help"])
    helptext = " ".join(capsys.readouterr().out.split())
    assert "EXECUTES the migration on a live" in helptext and "--execute" in helptext


def test_without_execute_nothing_runs_and_the_exit_is_2(monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("DT_DB_CONTAINER", "some_db")
    monkeypatch.setattr(mer, "rehearse", lambda *a, **k: pytest.fail("it connected without --execute"))
    sql = tmp_path / "m.sql"
    sql.write_text("SELECT 1;", encoding="utf-8")
    assert mer.main([str(sql)]) == 2 and "--execute" in capsys.readouterr().out
    assert mer.main(["--self-test"]) == 2                                   # the self-test runs changes too


def test_without_a_named_target_there_is_no_default_database(plain_env, monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(mer, "rehearse", lambda *a, **k: pytest.fail("it connected with no target"))
    sql = tmp_path / "m.sql"
    sql.write_text("SELECT 1;", encoding="utf-8")
    assert mer.main(["--execute", str(sql)]) == 2 and "no default database" in capsys.readouterr().out


def test_a_named_target_lets_it_through_and_the_target_flag_names_one(plain_env, monkeypatch, tmp_path):
    seen = []
    monkeypatch.setattr(mer, "rehearse", lambda sql, areas=None, db=None: (seen.append(os.environ.get("DT_DB_CONTAINER")) or ([], [], "r")))
    sql = tmp_path / "m.sql"
    sql.write_text("SELECT 1;", encoding="utf-8")
    monkeypatch.setenv("DT_DB_CONTAINER", "named_db")
    assert mer.main(["--execute", str(sql)]) == 0 and seen == ["named_db"]
    monkeypatch.delenv("DT_DB_CONTAINER")
    assert mer.main(["--execute", "--target", "other_db", str(sql)]) == 0 and seen[-1] == "other_db"
    monkeypatch.delenv("DT_DB_CONTAINER", raising=False)                    # the flag set it for this process; do not leak it


def test_queries_listing_needs_no_flag_and_no_database(plain_env, capsys):
    assert mer.main(["--queries"]) == 0 and "queries" in capsys.readouterr().out
