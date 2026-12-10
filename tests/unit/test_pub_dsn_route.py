"""The publication database's DSN route (db/pub/apply_pub.py target()): with the host setting PGDT_PUB_DSN set, the loader of check results and the restore
check connect over it with the account's own client; unset, they use docker exec in DT_PUB_CONTAINER as before. Command lines only; nothing connects."""
import pathlib
import subprocess
import sys

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "db" / "pub"))
import apply_pub  # noqa: E402
import load_check_results  # noqa: E402
import restore_check  # noqa: E402

DSN = "host=127.0.0.1 port=55400 dbname=pgdt_pub user=postgres"
CLIENT = "/usr/bin"


@pytest.fixture
def env(monkeypatch, tmp_path):
    """No host env file, no inherited setting, no read-only switch, and a local client on PATH for each program."""
    monkeypatch.setenv("PGDT_HOST_ENV", str(tmp_path / "no_host.env"))
    for name in ("PGDT_PUB_DSN", "PGDT_PUB_RESTORE_IMAGE", "DT_PUB_CONTAINER", apply_pub.READ_ONLY_ENV):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(apply_pub.shutil, "which", lambda program: f"{CLIENT}/{program}")
    return monkeypatch


@pytest.fixture
def seen(env):
    calls = []

    def fake(cmd, **kw):
        calls.append((list(cmd), kw.get("env")))
        return subprocess.CompletedProcess(cmd, 0, stdout=b"1\n", stderr=b"")
    env.setattr(subprocess, "run", fake)
    return calls


def test_unset_the_target_is_the_container_and_psql_is_docker_exec(seen):
    assert apply_pub.target() == "pgdt_pub"
    apply_pub.psql(apply_pub.target(), "SELECT 1")
    cmd, environ = seen[0]
    assert cmd[:4] == ["docker", "exec", "-i", "pgdt_pub"] and cmd[4:9] == ["psql", "-U", apply_pub.ADMIN, "-d", "pgdt_pub"] and environ is None
    assert restore_check.pg_dump_argv("pgdt_pub") == ["docker", "exec", "pgdt_pub", "pg_dump", "-U", apply_pub.ADMIN, "-d", "pgdt_pub"]


@pytest.mark.parametrize("where", ["environment", "host env file"])
def test_set_the_target_is_the_dsn_and_psql_is_the_local_client(seen, env, tmp_path, where):
    if where == "environment":
        env.setenv("PGDT_PUB_DSN", DSN)
    else:
        (tmp_path / "no_host.env").write_text(f"PGDT_PUB_DSN={DSN}\n", encoding="utf-8")
    assert apply_pub.target() == apply_pub.DSN_ROUTE
    apply_pub.psql(apply_pub.target(), "SELECT 1")
    cmd, environ = seen[0]
    assert cmd[:3] == [f"{CLIENT}/psql", "-d", DSN] and "docker" not in cmd and "-U" not in cmd and cmd[-2:] == ["-c", "SELECT 1"]
    assert "ON_ERROR_STOP=1" in cmd and environ is None
    assert restore_check.pg_dump_argv(apply_pub.DSN_ROUTE) ==[f"{CLIENT}/pg_dump", "-d", DSN]


def test_a_read_only_session_over_the_dsn_sets_pgoptions_in_the_clients_environment(seen, env):
    env.setenv("PGDT_PUB_DSN", DSN)
    apply_pub.psql(apply_pub.DSN_ROUTE, data=b"SELECT 1;", read_only=True)
    cmd, environ = seen[0]
    assert "-e" not in cmd and environ["PGOPTIONS"] == "-c default_transaction_read_only=on" and cmd[-2:] == ["-f", "-"]


def test_a_container_name_stays_on_docker_exec_when_the_dsn_is_set(seen, env):
    env.setenv("PGDT_PUB_DSN", DSN)                                              # the restore check's throwaway is always a container
    apply_pub.psql(restore_check.THROWAWAY, "SELECT 1")
    assert seen[0][0][:4] == ["docker", "exec", "-i", restore_check.THROWAWAY]


@pytest.mark.parametrize("value, why", [
    ("host=h dbname=pgdt_pub user=postgres password=secret", "carries a password"),
    ("postgresql://postgres:secret@h/pgdt_pub", "carries a password"),
    ("host=h dbname=lab_database user=postgres", "not pgdt_pub"),
    ("this is = not a dsn ' ", "not a libpq connection string"),
])
def test_a_wrong_dsn_is_refused_and_never_printed(env, value, why):
    env.setenv("PGDT_PUB_DSN", value)
    with pytest.raises(SystemExit) as e:
        apply_pub.target()
    assert why in str(e.value.code) and "secret" not in str(e.value.code)


def test_no_local_client_stops_and_never_falls_back_to_docker(seen, env):
    env.setenv("PGDT_PUB_DSN", DSN)
    env.setattr(apply_pub.shutil, "which", lambda program: None)
    with pytest.raises(SystemExit, match="no psql client is on PATH"):
        apply_pub.psql(apply_pub.DSN_ROUTE, "SELECT 1")
    assert seen == []


@pytest.mark.parametrize("dsn_set", [False, True])
def test_the_check_result_loader_takes_the_route_target_gives(env, dsn_set):
    if dsn_set:
        env.setenv("PGDT_PUB_DSN", DSN)
    names = []
    env.setattr(load_check_results, "read_rows", lambda paths: [{"result_id": "r1"}])
    env.setattr(load_check_results, "sql_text", lambda rows, commit: "")
    env.setattr(apply_pub, "psql", lambda name, *a, **kw: names.append(name) or "added\t1\npresent\t1\n")
    assert load_check_results.main(["rows.jsonl"]) == 0
    assert names == [apply_pub.DSN_ROUTE if dsn_set else "pgdt_pub"]


def test_the_restore_check_reads_the_source_over_the_dsn_read_only_and_its_image_from_the_setting(seen, env):
    env.setenv("PGDT_PUB_DSN", DSN)
    restore_check.psql_in(apply_pub.DSN_ROUTE, "SELECT 1")
    cmd, environ = seen[0]
    assert cmd[:3] == [f"{CLIENT}/psql", "-d", DSN] and environ["PGOPTIONS"] == "-c default_transaction_read_only=on"
    with pytest.raises(SystemExit, match="PGDT_PUB_RESTORE_IMAGE is not set"):
        restore_check.image_of(apply_pub.DSN_ROUTE)
    env.setenv("PGDT_PUB_RESTORE_IMAGE", "pgdt-pubdb@sha256:" + "0" * 64)
    assert restore_check.image_of(apply_pub.DSN_ROUTE) == "pgdt-pubdb@sha256:" + "0" * 64
    assert len(seen) == 1                                                        # no docker inspect of another account's container


def test_the_restore_check_on_docker_exec_is_unchanged(seen):
    restore_check.psql_in(restore_check.THROWAWAY, "SELECT 1")
    cmd, environ = seen[0]
    assert cmd == ["docker", "exec", "-i", restore_check.THROWAWAY, "psql", "-U", apply_pub.ADMIN, "-d", "pgdt_pub", "-X", "-At", "-v", "ON_ERROR_STOP=1", "-f", "-"]
    assert environ is None


def test_a_failed_command_over_the_dsn_does_not_print_the_dsn(env):
    env.setattr(subprocess, "run", lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, stdout=b"", stderr=b"connection refused"))
    with pytest.raises(SystemExit) as e:
        restore_check.run([f"{CLIENT}/pg_dump", "-d", DSN, "-Fc"])
    assert DSN not in str(e.value.code) and apply_pub.DSN_ROUTE in str(e.value.code) and "connection refused" in str(e.value.code)
