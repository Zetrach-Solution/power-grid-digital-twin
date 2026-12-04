"""db/pub/set_api_passwords.py: the API's three roles get a password, idempotently, and no password reaches argv, stdout or the SQL.

The verifier vector below was made by PostgreSQL 16 itself (CREATE ROLE ... PASSWORD with scram-sha-256, read back from pg_authid in a throw-away container),
so `verifier_matches` is checked against the server's own format and not only against this module's writer.
"""
import importlib.util
import os
import pathlib
import subprocess

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("set_api_passwords", REPO / "db" / "pub" / "set_api_passwords.py")
sap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sap)

SERVER_PASSWORD = "correct-horse_battery-STAPLE-0123456789abcd"
SERVER_VERIFIER = "SCRAM-SHA-256$4096:RhmnIIXFz6llGVkTx/fAag==$0Y+TfDkw1JUkYidOTjK5kMRz0B8PAKoUTwUFBSjGiJM=:H6VWhrRT0lI4+Q9zKOh9YJXMUKzUiO3SfcNh+kmrkb8="


def test_the_servers_own_verifier_is_recognised():
    assert sap.verifier_matches(SERVER_VERIFIER, SERVER_PASSWORD)
    assert not sap.verifier_matches(SERVER_VERIFIER, SERVER_PASSWORD + "x")


def test_our_verifier_has_the_servers_exact_layout_for_the_same_salt():
    salt = __import__("base64").b64decode("RhmnIIXFz6llGVkTx/fAag==")
    assert sap.scram_verifier(SERVER_PASSWORD, salt) == SERVER_VERIFIER


@pytest.mark.parametrize("stored", ["", None, "md5" + "0" * 32, "SCRAM-SHA-256$garbage"])
def test_no_password_or_another_scheme_never_matches(stored):
    assert not sap.verifier_matches(stored, SERVER_PASSWORD)


def test_password_in_reads_only_a_safe_password():
    assert sap.password_in("postgresql://pub_api_ro:abcdefghijklmnopqrstuvwxyz0123_-@127.0.0.1:55433/pgdt_pub") == "abcdefghijklmnopqrstuvwxyz0123_-"
    assert sap.password_in("postgresql://pub_api_ro:short@127.0.0.1:55433/pgdt_pub") is None
    assert sap.password_in("postgresql://pub_api_ro:has'quote_and_more_than_twenty@h/pgdt_pub") is None
    assert sap.password_in(None) is None


def test_container_refuses_the_development_databases(monkeypatch):
    for bad in ("pgdt-db", "frozen_baseline", "postgres"):
        monkeypatch.setenv("DT_PUB_CONTAINER", bad)
        with pytest.raises(SystemExit):
            sap.container()
    monkeypatch.setenv("DT_PUB_CONTAINER", "pgdt_pub")
    assert sap.container() == "pgdt_pub"


@pytest.mark.skipif(os.name != "nt", reason="the ACL check reads icacls output")
def test_the_secrets_file_is_owner_only(tmp_path):
    path = tmp_path / "s.env"
    sap.write_secrets(path, {"A": "1"})
    acl = subprocess.run(["icacls", str(path)], capture_output=True, text=True).stdout
    principals = [ln.split(":(")[0].strip().split("\\")[-1] for ln in acl.splitlines() if ":(" in ln]
    assert [p.lower() for p in principals] == [os.environ["USERNAME"].lower()], acl


@pytest.mark.skipif(os.name == "nt", reason="POSIX mode bits")
def test_the_secrets_file_is_mode_600(tmp_path):
    path = tmp_path / "s.env"
    sap.write_secrets(path, {"A": "1"})
    assert (path.stat().st_mode & 0o777) == 0o600


class FakeDatabase:
    """Stands in for the pgdt_pub container: a catalogue of verifiers, and the SQL it was sent."""

    def __init__(self):
        self.verifiers = {"pub_api_ro": "", "pub_api_internal": "", "pub_log_w": ""}
        self.sent = []

    def psql(self, name, admin, sql=None, data=None):
        if data is not None:
            self.sent.append(data.decode("ascii"))
            for line in data.decode("ascii").splitlines():
                role, verifier = line.split(" ")[2], line.split("'")[1]
                self.verifiers[role] = verifier
            return ""
        return "".join(f"{r}|{v}\n" for r, v in self.verifiers.items())


@pytest.fixture
def run(monkeypatch, tmp_path, capsys):
    db = FakeDatabase()
    monkeypatch.setattr(sap, "docker_psql", db.psql)
    monkeypatch.setattr(sap, "published_port", lambda name: "55433")
    secrets_file = tmp_path / "secrets" / "pub_api_dryrun.env"

    def go(*extra):
        code = sap.main(["--secrets", str(secrets_file), *extra])
        return code, capsys.readouterr().out
    go.db, go.file = db, secrets_file
    return go


def passwords_of(path):
    env = sap.read_env(path)
    return {r: sap.password_in(env[v]) for r, v in sap.ROLES.items()}


def test_first_run_generates_two_different_passwords_and_applies_them(run):
    code, out = run()
    pw = passwords_of(run.file)
    assert code == 0 and all(pw[r] for r in sap.ROLES) and len(set(pw.values())) == 3
    assert all(sap.verifier_matches(run.db.verifiers[r], pw[r]) for r in sap.ROLES)
    assert "changed roles: pub_api_ro, pub_api_internal, pub_log_w" in out
    assert "@127.0.0.1:55433/pgdt_pub" in run.file.read_text(encoding="utf-8")


def test_nothing_the_script_prints_or_sends_holds_a_password(run):
    _, out = run()
    pw = passwords_of(run.file)
    for secret in pw.values():
        assert secret not in out
        assert not any(secret in sent for sent in run.db.sent)
    assert "SCRAM-SHA-256$" not in out and "postgresql://" not in out


def test_second_run_changes_nothing(run):
    run()
    before = run.file.read_bytes()
    sent = len(run.db.sent)
    code, out = run()
    assert code == 0 and "nothing to change" in out and run.file.read_bytes() == before and len(run.db.sent) == sent


def test_a_reset_database_gets_the_password_that_is_already_in_the_file(run):
    run()
    before = run.file.read_bytes()
    run.db.verifiers = {"pub_api_ro": "", "pub_api_internal": "", "pub_log_w": ""}
    _, out = run()
    assert run.file.read_bytes() == before and "changed roles: pub_api_ro, pub_api_internal, pub_log_w" in out
    pw = passwords_of(run.file)
    assert all(sap.verifier_matches(run.db.verifiers[r], pw[r]) for r in sap.ROLES)


def test_check_writes_no_file_and_changes_no_role(run):
    code, out = run("--check")
    assert code == 0 and "check only" in out and not run.file.exists() and run.db.sent == []


def test_a_missing_role_stops_the_run_before_anything_is_written(run, monkeypatch):
    run.db.verifiers.pop("pub_api_internal")
    with pytest.raises(SystemExit):
        run()
    assert not run.file.exists()
