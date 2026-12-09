"""The staging-only dev client `pgdt-web-dev`: the members' realm (what `lan` imports) holds no localhost address, no compose file mounts the staging file, the client is
as the issue asks, and conf/gateway/staging_client.py refuses other identities, prints no secret and is idempotent."""
import importlib.util
import json
import pathlib
import re
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
GW = ROOT / "conf" / "gateway"
sys.path.insert(0, str(GW))
_spec = importlib.util.spec_from_file_location("gateway_staging_client", GW / "staging_client.py")
sc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sc)

LOCAL = re.compile(r"localhost|127\.\d+\.\d+\.\d+|\[::1\]|0\.0\.0\.0", re.I)


def imported_by(identity):
    """The realm files the identity's compose file mounts into Keycloak's import folder."""
    env = (GW / "env" / f"{identity}.env").read_text(encoding="utf-8")
    compose = re.search(r"^GATEWAY_COMPOSE_FILE=(\S+)", env, re.M).group(1)
    text = (GW / compose).read_text(encoding="utf-8")
    return [GW / m for m in re.findall(r"-\s*\./(\S+\.json):/opt/keycloak/data/import/", text)]


def test_lan_imports_a_realm_without_any_localhost_address():
    files = imported_by("lan")
    assert files, "lan mounts no realm file: the test would prove nothing"
    for f in files:
        assert not LOCAL.search(f.read_text(encoding="utf-8")), f"{f.name} holds a localhost address"


def test_no_compose_file_mounts_the_staging_file():
    for compose in GW.glob("compose*.yaml"):
        assert "realm-pgdt.staging.json" not in compose.read_text(encoding="utf-8")


def test_the_dev_client_is_as_the_issue_asks_and_carries_the_same_audience_mapper():
    partial = json.loads(sc.PARTIAL.read_text(encoding="utf-8"))
    assert partial["ifResourceExists"] == "SKIP"
    (dev,) = partial["clients"]
    web = next(c for c in json.loads((GW / "realm-pgdt.json").read_text(encoding="utf-8"))["clients"] if c["clientId"] == "pgdt-web")
    assert dev["clientId"] == "pgdt-web-dev" and dev["publicClient"] is True and dev["standardFlowEnabled"] is True
    assert dev["implicitFlowEnabled"] is False and dev["directAccessGrantsEnabled"] is False and dev["serviceAccountsEnabled"] is False
    assert dev["redirectUris"] == ["http://127.0.0.1:18950/oidc/callback"]
    assert dev["webOrigins"] == ["http://127.0.0.1:18950"]
    assert dev["attributes"]["post.logout.redirect.uris"] == "http://127.0.0.1:18950/"
    assert dev["attributes"]["pkce.code.challenge.method"] == "S256"
    assert dev["protocolMappers"] == web["protocolMappers"]


class FakeBox:
    def __init__(self, existing=False):
        self.have, self.calls, self.stdin = existing, [], []

    def run(self, script, stdin=None):
        self.calls.append(script)
        if stdin is not None:
            self.stdin.append(stdin)
        if "create partialImport" in script:
            self.have = True
        if " get clients" in script:
            return "pgdt-web-dev\n" if self.have else ""
        return ""


ENV = {"KEYCLOAK_ADMIN": "admin-name", "KEYCLOAK_ADMIN_PASSWORD": "s3cret-value"}


def test_it_refuses_every_identity_but_staging(capsys):
    for ident in ("lan", "members", "prd", "drill"):
        box = FakeBox()
        assert sc.main([ident], box=box, env=ENV) == 2
        assert box.calls == []


def test_it_creates_once_and_a_second_run_changes_nothing(capsys):
    box = FakeBox()
    assert sc.main(["staging"], box=box, env=ENV) == 0
    assert len([c for c in box.calls if "create partialImport" in c]) == 1
    assert json.loads(box.stdin[0])["ifResourceExists"] == "SKIP"
    assert sc.main(["staging"], box=box, env=ENV) == 0
    assert len([c for c in box.calls if "create partialImport" in c]) == 1
    assert box.calls[-1] == "rm -rf ~/.keycloak"


def test_check_changes_nothing_and_no_secret_is_printed_or_passed(capsys):
    box = FakeBox()
    assert sc.main(["staging", "--check"], box=box, env=ENV) == 1
    assert not any("create partialImport" in c for c in box.calls)
    out = capsys.readouterr()
    assert not any(v in out.out + out.err + " ".join(box.calls) for v in ENV.values())


def test_it_needs_the_admin_pair_in_the_environment(capsys):
    assert sc.main(["staging"], box=FakeBox(), env={}) == 2


def test_the_container_is_the_staging_projects_keycloak():
    assert sc.container_name("staging") == "pgdt_staging-keycloak-1"
    with pytest.raises(OSError):
        sc.container_name("nonexistent")
