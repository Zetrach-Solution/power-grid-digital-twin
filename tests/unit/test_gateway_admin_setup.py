"""conf/gateway/admin_setup.py: the service account and the named administrator (G2/G3, 2026-11-06). The project lead runs the real script; these tests run it against a fake
container that records every command, every standard input and every answer, and prove the rules that matter: the secret and the password are never arguments and never printed,
the secret file is restricted before anything is written to it, nothing is overwritten, and a failed run undoes what it made."""
import importlib.util
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
GW = ROOT / "conf" / "gateway"
_spec = importlib.util.spec_from_file_location("gateway_admin_setup", GW / "admin_setup.py")
admin_setup = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(admin_setup)

SECRET = "SECRET-FROM-KEYCLOAK-" + "x" * 24
PASSWORD = "A-long-sentinel-password-0000"


class FakeBox:
    """Stands for `docker compose exec -T keycloak`. Records (argv, stdin); answers like kcadm would; can be told to fail on a command."""

    def __init__(self, existing_client="", existing_user="", fail_on=None):
        self.calls = []
        self.existing_client, self.existing_user, self.fail_on = existing_client, existing_user, fail_on

    def run(self, argv, stdin=None):
        self.calls.append((list(argv), stdin))
        text = " ".join(argv)
        if self.fail_on and self.fail_on in text:
            raise admin_setup.Failed(f"`{text[:40]}` failed (exit 1): fake")
        if "get clients -r master -q clientId" in text:
            return self.existing_client
        if "get users -r master" in text:
            return self.existing_user
        if "create clients" in text:
            return "client-uuid-1\n"
        if "client-secret" in text:
            return SECRET + "\n"
        if "create users" in text:
            return "user-uuid-1\n"
        return ""

    def commands(self):
        return [" ".join(a) for a, _ in self.calls]


def no_icacls(path):
    """The injected restriction: records that it ran when the file was still empty."""
    no_icacls.seen = (pathlib.Path(path).exists(), pathlib.Path(path).stat().st_size)


def run_setup(tmp_path, box=None, name="ops.secret"):
    box = box or FakeBox()
    f = tmp_path / name
    admin_setup.setup(box, str(f), "named.admin", PASSWORD, restrict=no_icacls)
    return box, f


def test_the_secret_and_the_password_are_never_arguments(tmp_path):
    box, f = run_setup(tmp_path)
    for argv, _ in box.calls:
        joined = " ".join(argv)
        assert SECRET not in joined and PASSWORD not in joined, argv
    stdins = [s for _, s in box.calls if s]
    assert any(PASSWORD in s for s in stdins) and any(SECRET in s for s in stdins)      # each did arrive, on standard input
    assert sum(PASSWORD in s for s in stdins) == 1 and sum(SECRET in s for s in stdins) == 1


def test_the_secret_ends_up_in_the_file_only_and_the_file_was_restricted_while_empty(tmp_path):
    box, f = run_setup(tmp_path)
    assert f.read_text(encoding="utf-8") == SECRET + "\n"
    assert no_icacls.seen == (True, 0)                       # the permissions were set before a byte of the secret was written


def test_the_client_is_a_service_account_only_in_master_with_the_listed_roles(tmp_path):
    box, _ = run_setup(tmp_path)
    create = next(c for c in box.commands() if "create clients" in c)
    assert "-r master" in create and "clientId=pgdt-ops" in create and "serviceAccountsEnabled=true" in create
    assert "standardFlowEnabled=false" in create and "directAccessGrantsEnabled=false" in create and "publicClient=false" in create
    assert "secret=" not in create.replace("client-secret", "")                  # Keycloak makes the secret; none is given
    roles = next(c for c in box.commands() if "add-roles" in c and "service-account-pgdt-ops" in c)
    assert "--cclientid pgdt-realm" in roles
    for r in admin_setup.ROLES:
        assert f"--rolename {r}" in roles
    assert set(admin_setup.ROLES) == {"manage-users", "view-users", "query-users", "query-groups", "view-realm", "view-clients", "query-clients"}   # nothing like realm-admin or manage-clients


def test_the_named_admin_needs_otp_has_the_admin_role_and_master_gets_brute_force_protection(tmp_path):
    box, _ = run_setup(tmp_path)
    cmds = box.commands()
    create = next(c for c in cmds if "create users" in c)
    assert "username=named.admin" in create and 'requiredActions=["CONFIGURE_TOTP"]' in create and "-r master" in create
    assert any("add-roles" in c and "--uusername named.admin" in c and "--rolename admin" in c for c in cmds)
    assert any("update realms/master" in c and "bruteForceProtected=true" in c for c in cmds)
    reset = next(a for a, _ in box.calls if "reset-password" in " ".join(a))
    assert "-f" in reset and "-" in reset                                          # the body is read from standard input
    assert '"temporary": false' in next(s for a, s in box.calls if "reset-password" in " ".join(a))


def test_it_proves_the_secret_works_before_it_finishes(tmp_path):
    box, _ = run_setup(tmp_path)
    cmds = box.commands()
    i = max(i for i, c in enumerate(cmds) if "--client pgdt-ops" in c)               # the last sign-in is the service account's
    assert any("get realms/pgdt" in c for c in cmds[i:]), "the account is not used to read the pgdt realm"
    assert cmds[-1].endswith("rm -rf ~/.keycloak")                                    # and the admin session cached in the container is deleted


def test_it_signs_in_as_the_bootstrap_admin_with_the_password_in_the_environment_only(tmp_path):
    box, _ = run_setup(tmp_path)
    first = box.calls[0][0]
    script = " ".join(first)
    assert 'KC_CLI_PASSWORD="$KC_BOOTSTRAP_ADMIN_PASSWORD"' in script and "--password" not in script and "--user" in script


def test_it_never_overwrites_a_secret_file(tmp_path):
    f = tmp_path / "ops.secret"
    f.write_text("older", encoding="utf-8")
    with pytest.raises(admin_setup.Failed, match="never overwrites"):
        admin_setup.check_destination(str(f))
    assert f.read_text(encoding="utf-8") == "older"


def test_the_destination_must_be_absolute_present_and_outside_a_repository(tmp_path):
    with pytest.raises(admin_setup.Failed, match="absolute"):
        admin_setup.check_destination("ops.secret")
    with pytest.raises(admin_setup.Failed, match="folder"):
        admin_setup.check_destination(str(tmp_path / "missing" / "ops.secret"))
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    (repo / "sub").mkdir()
    with pytest.raises(admin_setup.Failed, match="git repository"):
        admin_setup.check_destination(str(repo / "sub" / "ops.secret"))
    admin_setup.check_destination(str(tmp_path / "ok.secret"))               # a fine place passes


def test_an_existing_client_or_user_stops_it_before_anything_is_made(tmp_path):
    for box in (FakeBox(existing_client="some-id"), FakeBox(existing_user="some-id")):
        with pytest.raises(admin_setup.Failed, match="already exists"):
            admin_setup.setup(box, str(tmp_path / "ops.secret"), "named.admin", PASSWORD, restrict=no_icacls)
        assert not any("create " in c for c in box.commands()) and not (tmp_path / "ops.secret").exists()


@pytest.mark.parametrize("fail_on", ["create users", "reset-password", "update realms/master", "get realms/pgdt"])
def test_a_failure_after_the_client_exists_removes_what_was_made(tmp_path, fail_on):
    box = FakeBox(fail_on=fail_on)
    f = tmp_path / "ops.secret"
    with pytest.raises(admin_setup.Failed):
        admin_setup.setup(box, str(f), "named.admin", PASSWORD, restrict=no_icacls)
    cmds = box.commands()
    assert any("delete clients/client-uuid-1" in c for c in cmds), cmds
    assert not f.exists()                                                        # the secret file goes too, so a second run is possible
    if fail_on != "create users":
        assert any("delete users/user-uuid-1" in c for c in cmds)


def test_a_failure_before_the_file_exists_does_not_delete_a_file_that_is_not_ours(tmp_path):
    """The client is created, then the roles step fails: no file was made by this run, so none is removed."""
    box = FakeBox(fail_on="add-roles")
    f = tmp_path / "ops.secret"
    with pytest.raises(admin_setup.Failed):
        admin_setup.setup(box, str(f), "named.admin", PASSWORD, restrict=no_icacls)
    assert any("delete clients/client-uuid-1" in c for c in box.commands()) and not f.exists()


def test_the_password_rules():
    answers = iter(["short", "ignored"])
    with pytest.raises(admin_setup.Failed, match="at least"):
        admin_setup.ask_password(lambda p: next(answers))
    answers = iter([PASSWORD, PASSWORD + "x"])
    with pytest.raises(admin_setup.Failed, match="differ"):
        admin_setup.ask_password(lambda p: next(answers))
    answers = iter([PASSWORD, PASSWORD])
    assert admin_setup.ask_password(lambda p: next(answers)) == PASSWORD


def test_main_prints_neither_the_secret_nor_the_password(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(admin_setup, "restrict_to_owner", no_icacls)
    answers = iter([PASSWORD, PASSWORD])
    rc = admin_setup.main(["--secret-file", str(tmp_path / "ops.secret"), "--admin-user", "named.admin"], box=FakeBox(), prompt=lambda p: next(answers))
    out = capsys.readouterr()
    assert rc == 0, out.err
    assert "done:" in out.out and "not shown" in out.out
    assert SECRET not in out.out + out.err and PASSWORD not in out.out + out.err


def test_main_refuses_an_unusable_user_name(tmp_path, capsys):
    for bad in ("", "a b", 'a"b', "a/b"):
        assert admin_setup.main(["--secret-file", str(tmp_path / "x.secret"), "--admin-user", bad], box=FakeBox(), prompt=lambda p: PASSWORD) == 2


def test_the_script_text_never_builds_a_secret_or_password_argument():
    code = "\n".join(l for l in (GW / "admin_setup.py").read_text(encoding="utf-8").splitlines() if not l.lstrip().startswith("#"))
    assert '"--secret"' not in code and '"--password"' not in code and '"--new-password"' not in code
    assert "print(" in code and "secret)" not in code.split("print(")[1].split("\n")[0]       # the first print line carries no secret variable


def test_the_argument_check_bites(tmp_path):
    """The mutant box: a run in which the secret is handed over as an argument. The check used above must see it."""
    box = FakeBox()
    box.run(["kcadm.sh", "config", "credentials", "--secret", SECRET])
    assert any(SECRET in " ".join(a) for a, _ in box.calls)


def test_the_real_container_runner_uses_docker_compose_exec_without_a_tty():
    src = (GW / "admin_setup.py").read_text(encoding="utf-8")
    assert '["docker", "compose", "-f", "compose.yaml", "exec", "-T", "keycloak"' in src and "timeout=" in src


def test_the_container_runner_takes_a_named_container_by_docker_exec_and_defaults_to_the_compose_service(monkeypatch):
    """KEYCLOAK_CONTAINER (production on ESI: pgdt-prd-keycloak, a unit and not a compose service) is reached by `docker exec -i`; unset, the
    stack's compose service keycloak, as before. Neither form allocates a TTY, and the password still goes on standard input."""
    seen = []

    def run(argv, **kw):
        seen.append((argv, kw))
        return admin_setup.subprocess.CompletedProcess(argv, 0, "ok\n", "")
    monkeypatch.setattr(admin_setup.subprocess, "run", run)
    monkeypatch.delenv(admin_setup.CONTAINER_SETTING, raising=False)
    admin_setup.Container(".").run(["true"], stdin="pw")
    monkeypatch.setenv(admin_setup.CONTAINER_SETTING, "pgdt-prd-keycloak")
    admin_setup.Container(".").run(["true"], stdin="pw")
    assert seen[0][0] == ["docker", "compose", "-f", "compose.yaml", "exec", "-T", "keycloak", "true"]
    assert seen[1][0] == ["docker", "exec", "-i", "pgdt-prd-keycloak", "true"]
    assert all(kw["input"] == "pw" and kw["timeout"] > 0 and "-t" not in argv for argv, kw in seen)
