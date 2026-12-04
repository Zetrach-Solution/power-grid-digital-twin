"""Tests for the role checker (governance/check_role_grants.py): what its agent side refuses before it touches anything (IWA-74), and the
row-visibility checks of both sides (IWA-86).

The agent side refuses a session with no DT_DSN, a DSN with a password in it, and a DSN naming a role it does not know. The live probes need a
role that exists, so they run in the agent's own session, as RUNBOOK.md describes.

A grant without a row-level policy shows a role no rows and raises no error. On 2026-09-11 both agent roles read lab_data.estimation_run and
lab_data.substation_master as empty that way, while every grant check passed. The live proof, with rows in the tables and a dropped policy as
the negative control, is the rehearsal recorded on IWA-86.
"""
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "governance"))
import check_role_grants as c  # noqa: E402
from role_probes import EST, PLAT, READS  # noqa: E402

KV = "host=localhost port=5432 dbname=lab_database user=pgdt_estimation"


@pytest.mark.parametrize("dsn", [
    KV + " password=secret", "password=x " + KV, KV + " PASSWORD = x",
    "postgresql://pgdt_estimation:secret@localhost:5432/lab_database",
    "postgres://u:p@h/db",
])
def test_a_password_in_the_dsn_is_found(dsn):
    assert c.dsn_has_password(dsn)


@pytest.mark.parametrize("dsn", [KV, "postgresql://pgdt_estimation@localhost:5432/lab_database"])
def test_a_dsn_without_a_password_passes(dsn):
    assert not c.dsn_has_password(dsn)


@pytest.mark.parametrize("dsn,user", [
    (KV, "pgdt_estimation"), ("user=pgdt_platform host=localhost", "pgdt_platform"),
    ("postgresql://pgdt_platform@localhost/lab_database", "pgdt_platform"), ("host=x", None),
])
def test_the_role_is_read_from_the_dsn(dsn, user):
    assert c.dsn_user(dsn) == user


def test_no_dsn_means_not_an_agent_role_and_is_refused():
    with pytest.raises(SystemExit):
        c.preflight(env={})


def test_a_password_in_the_dsn_is_refused_before_anything_connects():
    with pytest.raises(SystemExit) as e:
        c.preflight(env={"DT_DSN": KV + " password=secret"})
    assert "pgpass" in str(e.value.code)


def test_an_unknown_role_is_refused():
    with pytest.raises(SystemExit):
        c.preflight(env={"DT_DSN": "host=localhost user=postgres"})


def test_a_good_setup_names_its_role():
    assert c.preflight(env={"DT_DSN": KV}) == "pgdt_estimation"


def test_the_two_sides_are_one_choice_of_the_command_line():
    for argv in ([], ["--agent", "--container", "x"]):
        with pytest.raises(SystemExit):
            c.main(argv)


def test_the_japanese_query_is_the_text_it_expects():
    assert c.JA == "\u914d\u5909" and c.JA in c.JA_SQL and c.JA_SQL.endswith(";")


def test_estimation_probes_follow_decision_0003():
    # Estimation reads validation truth; proprietary and writes outside
    # exp_estimation stay refused. A probe expecting a validation read to be
    # refused would contradict docs/decisions/0003-truth-for-analysis.md.
    probes = c.ROLE_PROBES["pgdt_estimation"]
    reads = [(e, sql) for _, e, sql in probes if sql.startswith("SELECT")]
    assert all(e == "ok" for e, sql in reads if "validation." in sql)
    assert any(e == "denied" and "proprietary." in sql for e, sql in reads)
    assert any(e == "denied" and sql.startswith("DELETE FROM validation.") for _, e, sql in probes)


@pytest.mark.parametrize("expect,rc,out,ok", [
    ("ok", 0, "", True), ("ok", 1, "ERROR:  syntax error", False),
    ("denied", 1, "ERROR:  permission denied for table t", True), ("denied", 0, "", False),
    ("denied", 1, "ERROR:  relation does not exist", False), ("denied", 1, "", False),
])
def test_a_probe_is_judged_by_its_expectation(expect, rc, out, ok):
    seen = []
    c.judge(lambda passed, what, detail="": seen.append(passed), "p", expect, rc, out)
    assert seen == [ok]


def _fake_run(tables, total, visible):
    """A stand-in for the superuser's run(sql): a table list, then counts per table."""
    def run(sql):
        if "relrowsecurity" in sql:
            return 0, " ".join(tables)
        t = sql.rstrip(";").split(" FROM ")[-1]
        return 0, str(visible[t] if sql.startswith("SET ROLE") else total[t])
    return run


def test_a_table_the_role_sees_empty_is_reported():
    run = _fake_run(["lab_data.estimation_run", "lab_data.substation_master"],
                    {"lab_data.estimation_run": 12, "lab_data.substation_master": 6378},
                    {"lab_data.estimation_run": 0, "lab_data.substation_master": 6378})
    bad, n = c.hidden_rows(run, EST, READS[EST])
    assert n == 2
    assert bad == [("lab_data.estimation_run", "0", "12")]


def test_every_row_visible_is_clean():
    run = _fake_run(["lab_data.estimation_run"], {"lab_data.estimation_run": 12},
                    {"lab_data.estimation_run": 12})
    assert c.hidden_rows(run, PLAT, READS[PLAT]) == ([], 1)


def test_a_count_that_errors_is_reported_not_skipped():
    def run(sql):
        if "relrowsecurity" in sql:
            return 0, "lab_data.estimation_run"
        return (1, "ERROR:  permission denied") if sql.startswith("SET ROLE") else (0, "12")
    bad, _ = c.hidden_rows(run, EST, READS[EST])
    assert bad == [("lab_data.estimation_run", "error", "12")]


def test_the_table_list_is_limited_to_the_schemas_the_role_reads():
    seen = []
    c.hidden_rows(lambda sql: (seen.append(sql), (0, ""))[1], EST, READS[EST])
    assert "relrowsecurity" in seen[0]
    for s in READS[EST]:
        assert f"'{s}'" in seen[0]
    assert "'proprietary'" not in seen[0]


def test_the_policy_query_accepts_membership_and_public_and_binds_its_schemas():
    sql = c.UNPOLICED_SQL
    assert "relrowsecurity" in sql
    assert "pg_has_role(current_user, r, 'MEMBER')" in sql
    assert "r = 'public'" in sql
    assert "p.cmd IN ('SELECT', 'ALL')" in sql
    assert sql.count("%s") == 1 and "ANY(%s::text[])" in sql          # the schemas are a bound value, never text put into the statement


def test_estimation_reads_the_four_schemas_of_decision_0003_and_the_grid_of_0019():
    assert set(READS[EST]) == {"canonical", "grid", "lab_data", "public_data", "validation"}


def test_neither_role_is_checked_as_a_reader_of_proprietary():
    assert all("proprietary" not in READS[r] for r in (EST, PLAT))


def test_the_superuser_check_reads_the_same_schemas():
    assert c.READ_SCHEMAS == READS[EST]


@pytest.mark.parametrize("sql", [c.GRID_PRESENT_SQL, "SELECT 1;", "SELECT 1 ;  \n"])
def test_the_statement_is_closed_before_rollback(sql):
    """A probe with no trailing semicolon (GRID_PRESENT_SQL) used to run as `... NOT NULL ROLLBACK;`.

    That is a syntax error, so the superuser side always read the grid as absent and skipped its probes.
    """
    text = c.wrapped(sql)
    assert text.startswith("BEGIN; ") and text.endswith("; ROLLBACK;")
    body = text[len("BEGIN; "):-len(" ROLLBACK;")]
    assert body.endswith(";") and not body.endswith(";;") and body.count(";") == 1
