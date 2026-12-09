"""The contracts' query helpers have two routes to the database: `docker exec psql` (unchanged when DT_DSN is not set) and dt.db's DSN route (a runner without Docker access,
over TCP). These tests pin which command each one builds, without a database: the subprocess call is replaced and its command line and environment are read."""
import pathlib
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "governance"))
sys.path.insert(0, str(ROOT))
import golden  # noqa: E402
import state_cache  # noqa: E402

from dt.db import client  # noqa: E402

DSN = "host=localhost port=5432 dbname=lab_database user=pgdt_ci_ro"


class Recorder:
    def __init__(self):
        self.calls = []

    def __call__(self, cmd, **kw):
        self.calls.append((list(cmd), kw))
        return subprocess.CompletedProcess(cmd, 0, stdout=b"a|b\nc|d\n", stderr=b"")


@pytest.fixture(autouse=True)
def _hermetic_environment(monkeypatch):
    """Whatever the runner holds (DT_DSN, DT_DB_ROLE, the PG* client variables), a test sees only what it sets itself."""
    for name in ("DT_DSN", "DT_DB_CONTAINER", "DT_DB_ROLE", "PGDT_CI_RO_DSN_FILE", "DT_DB_SUPERUSER", "DT_DB_FROZEN_READ", "ALLOW_DB_WRITE",
                 "PGHOST", "PGPORT", "PGDATABASE", "PGUSER", "PGPASSWORD", "PGSERVICE", "PGOPTIONS", "PGPASSFILE", "PGSSLMODE", "PGCONNECT_TIMEOUT"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def rec(monkeypatch):
    r = Recorder()
    monkeypatch.setattr(subprocess, "run", r)
    monkeypatch.setattr(client.shutil, "which", lambda name: "psql-for-test")
    monkeypatch.setattr(client, "refuse_frozen_target", lambda *a, **k: False)       # the frozen-baseline identity probe is its own tested layer: not asked here
    monkeypatch.setenv("DT_DB_CONTAINER", "some_db")
    return r


def test_without_a_dsn_golden_still_goes_through_docker_exec(rec, monkeypatch):
    monkeypatch.delenv("DT_DSN", raising=False)
    assert golden.q("select 1") == [["a", "b"], ["c", "d"]]
    cmd = rec.calls[0][0]
    assert cmd[:3] == ["docker", "exec", "-i"] and "some_db" in cmd and cmd[-2:] == ["-c", "select 1"]


def test_with_a_dsn_golden_uses_the_local_psql_and_no_docker(rec, monkeypatch):
    monkeypatch.setenv("DT_DSN", DSN)
    assert golden.q("select 1") == [["a", "b"], ["c", "d"]]
    cmd = rec.calls[0][0]
    assert cmd[0] == "psql-for-test" and "docker" not in cmd and DSN in cmd
    assert cmd[-5:] == ["-tA", "-F", "|", "-c", "select 1"]


def test_without_a_dsn_the_state_fingerprint_query_goes_through_docker_exec_read_only(rec, monkeypatch):
    monkeypatch.delenv("DT_DSN", raising=False)
    q = state_cache.docker_query("some_db", "pgdt_platform")
    assert q("select 1") == [["a", "b"], ["c", "d"]]
    cmd = rec.calls[0][0]
    assert cmd[:2] == ["docker", "exec"] and "PGOPTIONS=-c default_transaction_read_only=on" in cmd and "some_db" in cmd


def test_with_a_dsn_the_state_fingerprint_query_is_read_only_over_the_local_psql(rec, monkeypatch):
    monkeypatch.setenv("DT_DSN", DSN)
    q = state_cache.docker_query("some_db", "pgdt_platform")
    assert q("select 1") == [["a", "b"], ["c", "d"]]
    cmd, kw = rec.calls[0]
    assert cmd[0] == "psql-for-test" and "docker" not in cmd and DSN in cmd
    assert "default_transaction_read_only=on" in kw["env"]["PGOPTIONS"]


def test_a_failing_query_on_the_dsn_route_raises_with_the_server_message(monkeypatch):
    monkeypatch.setenv("DT_DSN", DSN)
    monkeypatch.setattr(client.shutil, "which", lambda name: "psql-for-test")
    monkeypatch.setattr(client, "refuse_frozen_target", lambda *a, **k: False)
    monkeypatch.setattr(subprocess, "run", lambda cmd, **kw: subprocess.CompletedProcess(cmd, 2, stdout=b"", stderr=b"permission denied for table x"))
    q = state_cache.docker_query("some_db", "pgdt_platform")
    with pytest.raises(RuntimeError, match="permission denied"):
        q("select 1")


def test_check_contracts_q_has_both_routes_and_the_session_options_on_each():
    """check_contracts.py runs its checks at import, so its q() is read as text: the DSN branch passes the read-only options, the docker branch is the old command."""
    src = (ROOT / "governance" / "check_contracts.py").read_text(encoding="utf-8")
    i = src.index("def q(sql, params=None):")
    body = src[i:i + 1400]
    assert "_dbc.dsn()" in body and "_dbc.psql(" in body and "options=_PGO" in body
    assert '"docker","exec","-e","PGOPTIONS="' in body and '"-U",_dbc.user(),"-d",_dbc.database(_DB_CONTAINER)' in body
