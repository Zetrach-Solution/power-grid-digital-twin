"""apply_pub.psql: the read-only session. The command line is what is tested here; that the server then refuses a write is PostgreSQL's own behaviour once default_transaction_read_only
is on, shown on a real session by the check in the pull request."""
import pathlib
import subprocess
import sys

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "db" / "pub"))
import apply_pub  # noqa: E402


@pytest.fixture
def seen(monkeypatch):
    commands = []

    def fake(cmd, **kw):
        commands.append(list(cmd))
        return subprocess.CompletedProcess(cmd, 0, stdout=b"ok\n", stderr=b"")
    monkeypatch.setattr(apply_pub.subprocess, "run", fake)
    monkeypatch.delenv(apply_pub.READ_ONLY_ENV, raising=False)
    return commands


def options(cmd):
    """The -e arguments given to docker exec (before the container name)."""
    return [cmd[i + 1] for i, a in enumerate(cmd[:cmd.index("pgdt_pub")]) if a == "-e"]


def test_a_session_is_read_write_unless_it_is_asked_to_be_read_only(seen):
    apply_pub.psql("pgdt_pub", "SELECT 1")
    assert options(seen[0]) == [] and seen[0][:4] == ["docker", "exec", "-i", "pgdt_pub"]


def test_read_only_gives_the_container_the_option_before_the_container_name_and_keeps_the_rest_of_the_command(seen):
    apply_pub.psql("pgdt_pub", "SELECT 1", read_only=True)
    cmd = seen[0]
    assert options(cmd) == [apply_pub.READ_ONLY_OPTIONS] and "default_transaction_read_only=on" in apply_pub.READ_ONLY_OPTIONS
    assert cmd[:3] == ["docker", "exec", "-i"] and cmd[cmd.index("pgdt_pub") + 1] == "psql" and cmd[-2:] == ["-c", "SELECT 1"]
    assert "-v" in cmd and "ON_ERROR_STOP=1" in cmd


@pytest.mark.parametrize("data, single", [(b"SELECT 1;", False), (b"SELECT 1;", True)])
def test_a_script_sent_on_stdin_is_read_only_too(seen, data, single):
    apply_pub.psql("pgdt_pub", data=data, single_transaction=single, read_only=True)
    assert options(seen[0]) == [apply_pub.READ_ONLY_OPTIONS] and seen[0][-2:] == ["-f", "-"] and ("-1" in seen[0]) == single


def test_the_environment_switches_every_call_to_read_only_and_an_explicit_false_overrides_it(seen, monkeypatch):
    monkeypatch.setenv(apply_pub.READ_ONLY_ENV, "1")
    apply_pub.psql("pgdt_pub", "SELECT 1")
    apply_pub.psql("pgdt_pub", "SELECT 1", read_only=False)
    assert options(seen[0]) == [apply_pub.READ_ONLY_OPTIONS] and options(seen[1]) == []
    monkeypatch.setenv(apply_pub.READ_ONLY_ENV, "0")
    apply_pub.psql("pgdt_pub", "SELECT 1")
    assert options(seen[2]) == []


def test_params_are_bound_by_dt_db_and_a_hostile_value_stays_one_literal(seen):
    from dt import db
    sql = "SELECT count(*) FROM metadata.check_result WHERE result_id = ANY(%s::uuid[]) AND check_id = %s"
    params = [["00000000-0000-0000-0000-000000000001"], "x'; DROP TABLE t; --"]
    apply_pub.psql("pgdt_pub", sql, params=params, read_only=True)
    sent = seen[0][-1]
    assert seen[0][-2] == "-c" and sent == db.bind(sql, params)
    assert "'{00000000-0000-0000-0000-000000000001}'::uuid[]" in sent and "'x''; DROP TABLE t; --'" in sent and "%s" not in sent
    apply_pub.psql("pgdt_pub", "SELECT 100 %% 7")                                 # with no params the statement is sent as written
    assert seen[1][-1] == "SELECT 100 %% 7"


def test_params_with_a_script_on_stdin_are_refused_before_anything_runs(seen):
    with pytest.raises(ValueError, match="-c statement"):
        apply_pub.psql("pgdt_pub", data=b"SELECT %s;", params=[1])
    assert seen == []


def test_a_failed_statement_in_a_read_only_session_stops_with_the_servers_message(monkeypatch):
    message = b"ERROR:  cannot execute INSERT in a read-only transaction"
    monkeypatch.setattr(apply_pub.subprocess, "run", lambda cmd, **kw: subprocess.CompletedProcess(cmd, 3, stdout=b"", stderr=message))
    with pytest.raises(SystemExit, match="cannot execute INSERT in a read-only transaction"):
        apply_pub.psql("pgdt_pub", "INSERT INTO t VALUES (1)", read_only=True)
