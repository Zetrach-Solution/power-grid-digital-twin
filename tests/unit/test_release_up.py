"""conf/gateway/release_up.sh, env_check.py and keycloak_users.py (Zetrach-Solution/power-grid-dt-history#1649): two environments that share nothing, an env file that is checked before anything starts,
and an account-by-account check after an import. Each rule is shown to bite on a broken variant."""
import importlib.util
import json
import os
import pathlib
import re
import subprocess
import sys

import pytest
from bash_support import usable_bash

GW = pathlib.Path(__file__).resolve().parents[2] / "conf" / "gateway"


def load(name):
    spec = importlib.util.spec_from_file_location(name, GW / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


env_check = load("env_check")
users = load("keycloak_users")

STAGING = env_check.parse((GW / "env" / "staging.env").read_text(encoding="utf-8"))
MEMBERS = env_check.parse((GW / "env" / "members.env").read_text(encoding="utf-8"))
DRILL = env_check.parse((GW / "env" / "drill.env").read_text(encoding="utf-8"))
LAN = env_check.parse((GW / "env" / "lan.env").read_text(encoding="utf-8"))
# Production on ESI: an identity of host units (conf/deploy/host_tasks.yaml prd_host_services), never started by release_up.sh, so not one of
# env_check.ENVIRONMENTS; db/archive_keycloak.py reads it as it reads the others.
PRD = env_check.parse((GW / "env" / "prd.env").read_text(encoding="utf-8"))
# The admitted IIS-network address is a fact of the host, not of these tests: they stand in a documentation address (RFC 5737) for it.
LAN_ADDR = "192.0.2.53"


def secrets(tag):
    """A complete secrets file for one environment; every credential is its own value, and the tag makes the two environments' values differ."""
    s = {n: f"{n.lower()}-{tag}-0123456789" for n in env_check.SECRETS}
    s.update(PGDT_IMAGE_TAG="release-1", GATEWAY_HOST="host.example", GATEWAY_ORIGIN="https://host.example:8443", GATEWAY_TLS="internal", KEYCLOAK_ADMIN="admin",
             PGDT_ISSUER="https://host.example:8443/auth/realms/pgdt", PGDT_PUB_DSN_RO=f"ro-{tag}", PGDT_PUB_DSN_INTERNAL=f"internal-{tag}", PGDT_PUB_DSN_LOG=f"log-{tag}")
    return s


def test_the_committed_identities_share_no_value_and_name_only_known_settings():
    assert set(MEMBERS) == set(DRILL) == set(env_check.IDENTITY)
    assert set(STAGING) == set(env_check.IDENTITY) - {"PUB_DB_VOLUME", "KEYCLOAK_ADMIN_PORT"} | {"GATEWAY_COMPOSE_FILE", "GATEWAY_BIND"}   # prod's compose file, the loopback committed
    assert set(LAN) == set(env_check.IDENTITY) - {"PUB_DB_VOLUME", "KEYCLOAK_ADMIN_PORT"} | {"GATEWAY_COMPOSE_FILE"}          # no publication database, no published console
    assert set(PRD) == {"GATEWAY_PROJECT", "KEYCLOAK_VOLUME", "GATEWAY_COMPOSE_FILE"} and PRD["GATEWAY_COMPOSE_FILE"] == "compose.yaml"   # Keycloak on PostgreSQL
    for name in env_check.IDENTITY:
        values = [e[name] for e in (STAGING, MEMBERS, DRILL, LAN, PRD) if name in e]
        if name == "GATEWAY_PORT":
            values = [e[name] for e in (STAGING, MEMBERS, DRILL)]                       # the LAN stack's 8443 is the members stack's: never started on one address
        assert len(set(values)) == len(values), name          # pairwise distinct in every value
    assert sorted(p.stem for p in (GW / "env").glob("*.env")) == sorted((*env_check.ENVIRONMENTS, "prd"))
    template = (GW / "env.template").read_text(encoding="utf-8")
    assert all(re.search(rf"^{n}=", template, re.M) for n in env_check.REQUIRED)
    assert not any(re.search(rf"^{n}=", template, re.M) for n in env_check.IDENTITY), "the identity is committed in env/<env>.env, not asked for again in the secrets file"


def test_a_complete_stack_has_no_problem_and_the_message_never_holds_a_value():
    assert env_check.problems("members", MEMBERS, secrets("a"), secrets("b"), DRILL) == []
    bad = secrets("a")
    bad["PGDT_PUB_DSN_RO"] = bad["PGDT_PUB_DSN_INTERNAL"] = "postgresql://hunter2hunter2"
    assert "hunter2" not in " ".join(env_check.problems("members", MEMBERS, bad, None, DRILL))


def test_each_defect_is_named():
    def got(mutate_secrets=None, ident=None, other=None, other_ident=DRILL):
        s = secrets("a")
        if mutate_secrets:
            mutate_secrets(s)
        return " | ".join(env_check.problems("members", ident or MEMBERS, s, other, other_ident))
    assert "GATEWAY_TLS is internal" in got(lambda s: s.update(GATEWAY_HOST="192.0.2.10", GATEWAY_TLS="internal"))
    assert "PGDT_JWKS_URL" in got(lambda s: s.update(GATEWAY_HOST="localhost"))
    assert "PGDT_JWKS_URL" in got(lambda s: s.update(GATEWAY_HOST="127.0.0.1", GATEWAY_TLS="/certs/a.crt /certs/a.key"))
    assert "PGDT_JWKS_URL" not in got(lambda s: s.update(GATEWAY_HOST="localhost", PGDT_JWKS_URL="http://keycloak:8080/auth/realms/pgdt/protocol/openid-connect/certs"))
    assert got(lambda s: s.update(GATEWAY_HOST="192.0.2.10", GATEWAY_TLS="/certs/a.crt /certs/a.key")) == ""          # an address with a real certificate is allowed
    assert "KEYCLOAK_DB_PASSWORD is not set" in got(lambda s: s.pop("KEYCLOAK_DB_PASSWORD"))
    assert "GATEWAY_BIND" in got(lambda s: s.update(GATEWAY_BIND="0.0.0.0"))
    assert "GATEWAY_BIND" not in got(lambda s: s.update(GATEWAY_BIND="127.0.0.1"))
    for bad in ("0.0.0.0", "", "192.168.1.5", "::", "localhost"):
        assert "KEYCLOAK_ADMIN_BIND" in got(lambda s, bad=bad: s.update(KEYCLOAK_ADMIN_BIND=bad)), bad
    assert "KEYCLOAK_ADMIN_BIND" not in got(lambda s: s.update(KEYCLOAK_ADMIN_BIND="100.64.0.7"))
    assert "KEYCLOAK_ADMIN_BIND" not in got()
    assert "PGDT_ISSUER" in got(lambda s: s.update(PGDT_ISSUER="https://other.example/auth/realms/pgdt"))
    assert "same connection string" in got(lambda s: s.update(PGDT_PUB_DSN_INTERNAL=s["PGDT_PUB_DSN_RO"]))
    assert "same value" in got(lambda s: s.update(PUB_LOG_W_PASSWORD=s["PUB_DB_PASSWORD"]))
    assert "shorter than 16" in got(lambda s: s.update(PUB_DB_PASSWORD="short"))
    assert "other than letters" in got(lambda s: s.update(KEYCLOAK_DB_PASSWORD="abc'; drop table x;--0123456789"))
    assert "identity of a stack is committed" in got(lambda s: s.update(KEYCLOAK_VOLUME="pgdt_drill_keycloak_pg"))
    assert "share no credential" in got(other=secrets("a"))              # the other environment uses the same passwords
    assert "would share" in got(ident=DRILL)                              # an environment run on the other's identity
    assert "would share" in " | ".join(env_check.problems("drill", DRILL, secrets("d"), None, [STAGING, DRILL]))      # a drill run on another environment's identity
    assert "share no credential" in " | ".join(env_check.problems("drill", DRILL, secrets("a"), [secrets("b"), secrets("a")], [STAGING, MEMBERS]))
    assert "KEYCLOAK_ADMIN_PORT" in " | ".join(env_check.problems("members", {k: v for k, v in MEMBERS.items() if k != "KEYCLOAK_ADMIN_PORT"}, secrets("a")))


def test_no_stack_is_started_from_the_retired_tailnet_stack():
    """The tailnet stack (project pgdt_gateway, compose.host-api.yaml) retired on 2026-11-25: its files left for archive/, and nothing that starts or checks a stack names them."""
    assert not (GW / "compose.host-api.yaml").exists() and "tailnet" not in env_check.ENVIRONMENTS
    for f in ("release_up.sh", "env_check.py", "env.template", "compose.yaml", "compose.lan.yaml", *(p.relative_to(GW).as_posix() for p in (GW / "env").glob("*.env"))):
        assert "host-api" not in (GW / f).read_text(encoding="utf-8"), f
    assert "tailnet" not in (GW / "release_up.sh").read_text(encoding="utf-8")


def test_the_lan_stack_is_the_running_one_and_gets_the_release_images_without_touching_keycloak(monkeypatch):
    """2026-11-24: the LAN stack (the members' site, 8443) runs as project pgdt_gateway_lan with Keycloak's own file store on the external volume pgdt_keycloak_data."""
    assert (LAN["GATEWAY_PROJECT"], LAN["KEYCLOAK_VOLUME"], LAN["GATEWAY_PORT"]) == ("pgdt_gateway_lan", "pgdt_keycloak_data", "8443")
    ok = {k: v for k, v in secrets("l").items() if k not in env_check.PUB_DB and k != "KEYCLOAK_DB_PASSWORD"}
    monkeypatch.setenv(env_check.preflight.MEMBERS_SITE_SETTING, LAN_ADDR)        # the members' site address is a host setting
    ok.update(GATEWAY_BIND=LAN_ADDR, GATEWAY_TLS="/certs/leaf.crt /certs/leaf.key", PGDT_JWKS_CA_FILE="/ca/lan_ca.crt")
    others = [STAGING, MEMBERS, DRILL]

    def got(**changes):
        s = {**ok, **changes}
        for k in [k for k, v in s.items() if v is None]:
            del s[k]
        return " | ".join(env_check.problems("lan", LAN, s, None, others))
    assert got(GATEWAY_BIND="127.0.0.1") == ""                                       # (the bind rule's own cases are tested for every stack above)
    assert "PGDT_JWKS_CA_FILE is not set" in got(PGDT_JWKS_CA_FILE=None)             # the API trusts the LAN CA: its file is asked for
    assert "PGDT_PUB_DSN_RO is not set" in got(PGDT_PUB_DSN_RO=None)                 # and still reads a publication database
    assert "PUB_DB_VOLUME" in got(PUB_DB_VOLUME="pgdt_x_pub_pg")                     # no publication database of its own
    assert "identity of a stack is committed" in got(GATEWAY_COMPOSE_FILE="compose.yaml")
    assert "not a compose file" in " | ".join(env_check.problems("lan", {**LAN, "GATEWAY_COMPOSE_FILE": "compose.nothing.yaml"}, ok, None, others))
    assert "would share" in " | ".join(env_check.problems("lan", LAN, ok, None, [{**STAGING, "KEYCLOAK_VOLUME": LAN["KEYCLOAK_VOLUME"]}]))


def test_the_lan_compose_file_keeps_keycloak_as_it_runs_and_adds_the_api_to_the_same_project():
    import yaml
    base = yaml.safe_load((GW / "compose.yaml").read_text(encoding="utf-8"))
    lan = yaml.safe_load((GW / "compose.lan.yaml").read_text(encoding="utf-8"))
    assert sorted(lan["services"]) == ["api", "caddy", "keycloak"]                                               # the names the running stack and the Operator's rollback use
    kc = lan["services"]["keycloak"]
    assert kc["environment"]["KC_DB"] == "dev-file" and "keycloak_data:/opt/keycloak/data" in kc["volumes"]           # the store the accounts live in
    assert lan["volumes"]["keycloak_data"]["external"] is True and "pub_pg" not in lan["volumes"]
    caddy_lan, caddy_base = dict(lan["services"]["caddy"]), dict(base["services"]["caddy"])
    assert caddy_lan.pop("depends_on") == {"api": {"condition": "service_healthy"}, "keycloak": {"condition": "service_healthy"}} and caddy_base.pop("depends_on")
    vol_lan, vol_base = caddy_lan.pop("volumes"), caddy_base.pop("volumes")
    assert vol_lan[0] == "${GATEWAY_BASEMAP_DIR:-basemap}:/srv/basemap:ro" and vol_base[0] == "basemap:/srv/basemap:ro"      # a word is the volume, a path is a folder
    assert vol_lan[1:] == vol_base[1:] and caddy_lan == caddy_base                                                # otherwise the release stack's proxy: drift fails here
    assert lan["volumes"]["basemap"] == {}
    api_lan, api_base = dict(lan["services"]["api"]), dict(base["services"]["api"])
    for k in ("depends_on", "volumes", "extra_hosts"):
        api_lan.pop(k, None)
        api_base.pop(k, None)
    for k in ("PGDT_JWKS_CA", "PGDT_JWKS_URL"):                                                                   # the two the LAN stack sets for itself (next test)
        api_lan["environment"].pop(k, None)
        api_base["environment"].pop(k, None)
    assert api_lan == api_base                                                                                     # the API is the release API, exports and audit included
    assert {"audit:/audit", "exports:/exports"} <= set(lan["services"]["api"]["volumes"]) & set(base["services"]["api"]["volumes"])
    assert lan["volumes"]["exports"] == base["volumes"]["exports"] == {} and lan["volumes"]["audit"] == base["volumes"]["audit"] == {}
    assert any(v.endswith(":/jwks-ca.crt:ro") for v in lan["services"]["api"]["volumes"]) and lan["services"]["api"]["extra_hosts"]
    script = (GW / "release_up.sh").read_text(encoding="utf-8")
    assert 'grep -h "^GATEWAY_COMPOSE_FILE=" "env/$env.env"' in script and 'compose="${compose:-compose.yaml}"' in script
    assert LAN["GATEWAY_COMPOSE_FILE"] == "compose.lan.yaml"
    assert not [l for l in script.splitlines() if "compose.yaml" in l and not l.lstrip().startswith("#") and "${compose:-compose.yaml}" not in l]       # one place chooses the file


def test_the_lan_api_fetches_keys_from_its_own_keycloak_and_keeps_its_audit_in_the_audit_volume(monkeypatch):
    """2026-11-25 review of Zetrach-Solution/power-grid-dt-history#1832: a JWKS fetch through the origin's own address fails inside the container (every member token refused, every anonymous probe fine).
    2026-12-08, the project lead's decision: the members' site and staging serve the dataset downloads, so their audit path is compose.yaml's, inside the audit volume."""
    import yaml
    env = yaml.safe_load((GW / "compose.lan.yaml").read_text(encoding="utf-8"))["services"]["api"]["environment"]
    assert env["PGDT_JWKS_URL"] == "${PGDT_JWKS_URL:-http://keycloak:8080/auth/realms/pgdt/protocol/openid-connect/certs}"
    assert env["PGDT_AUDIT_PATH"] == "${PGDT_AUDIT_PATH:-/audit/series_export.jsonl}"            # an empty value in the secrets file cannot switch the downloads off
    assert env["PGDT_EXPORT_DIR"] == "/exports"                                                  # the exports volume; no env file moves it
    ok = {k: v for k, v in secrets("l").items() if k not in env_check.PUB_DB and k != "KEYCLOAK_DB_PASSWORD"}
    monkeypatch.setenv(env_check.preflight.MEMBERS_SITE_SETTING, LAN_ADDR)        # the members' site address is a host setting
    ok.update(GATEWAY_BIND=LAN_ADDR, GATEWAY_TLS="/certs/leaf.crt /certs/leaf.key", PGDT_JWKS_CA_FILE="/ca/lan_ca.crt")
    others = [STAGING, MEMBERS, DRILL]
    got = lambda **c: " | ".join(env_check.problems("lan", LAN, {**ok, **c}, None, others))
    assert got() == "" and got(PGDT_JWKS_URL="http://keycloak:8080/auth/realms/pgdt/protocol/openid-connect/certs") == ""
    origin_host = env_check.urllib.parse.urlsplit(ok["GATEWAY_ORIGIN"]).hostname
    for bad in ("https://" + origin_host + ":8443/auth/realms/pgdt/protocol/openid-connect/certs", "https://localhost/x", "http://127.0.0.1:8080/x", "http://host.docker.internal:8080/x"):
        assert "PGDT_JWKS_URL is on this machine" in got(PGDT_JWKS_URL=bad), bad
    assert got(PGDT_AUDIT_PATH="/audit/series_export.jsonl") == "" and got(PGDT_AUDIT_PATH="/audit/other.jsonl") == ""
    for bad in ("/tmp/series_export.jsonl", "audit/series_export.jsonl", "/audit/", "/audit/..", "/audit/../etc/x", "/audit/sub/x.jsonl", "C:/audit/x.jsonl"):
        msg = got(PGDT_AUDIT_PATH=bad)
        assert "PGDT_AUDIT_PATH is not a file directly inside /audit" in msg and bad not in msg, bad
    assert "PGDT_AUDIT_PATH is not" in " | ".join(env_check.problems("members", MEMBERS, {**secrets("a"), "PGDT_AUDIT_PATH": "/tmp/x"}, None, DRILL))   # the same rule on every stack
    assert "GATEWAY_API_UPSTREAM is set" in got(GATEWAY_API_UPSTREAM="host.docker.internal:8001") and got(GATEWAY_API_UPSTREAM="api:8000") == ""


def test_a_basemap_folder_of_the_host_must_hold_the_file_the_bundle_asks_for(tmp_path):
    """The web image requests /basemap/basemap.pmtiles; a folder that holds only a dated name serves a 404 for the map."""
    assert "VITE_BASEMAP_PMTILES_URL=/basemap/basemap.pmtiles" in (GW / "Dockerfile.web").read_text(encoding="utf-8")
    assert env_check.basemap_problems({}) == [] and env_check.basemap_problems({"GATEWAY_BASEMAP_DIR": "basemap"}) == []       # the empty named volume is not a folder
    (tmp_path / "japan_20261112_z13.pmtiles").write_bytes(b"x")
    assert "basemap.pmtiles" in " ".join(env_check.basemap_problems({"GATEWAY_BASEMAP_DIR": str(tmp_path)}))
    (tmp_path / "basemap.pmtiles").write_bytes(b"x")
    assert env_check.basemap_problems({"GATEWAY_BASEMAP_DIR": str(tmp_path)}) == []


def test_a_pin_names_its_own_image_by_digest_and_nothing_else():
    """Decision 0051, slice 2: PGDT_API_IMAGE, PGDT_WEB_IMAGE and PGDT_PUBDB_IMAGE are optional; set, each is `<its image>@sha256:<64 hex>`, and the message names no value."""
    digest = "sha256:" + "ab" * 32

    def got(**c):
        return " | ".join(env_check.problems("members", MEMBERS, {**secrets("a"), **c}, secrets("b"), DRILL))
    assert got() == "" and got(PGDT_API_IMAGE="", PGDT_WEB_IMAGE="") == ""
    assert got(PGDT_API_IMAGE="pgdt-api@" + digest, PGDT_WEB_IMAGE="pgdt-web@" + digest, PGDT_PUBDB_IMAGE="pgdt-pubdb@" + digest) == ""
    for var, bad in (("PGDT_API_IMAGE", "pgdt-api:grid-0.6.0"), ("PGDT_API_IMAGE", "pgdt-web@" + digest), ("PGDT_WEB_IMAGE", digest),
                     ("PGDT_PUBDB_IMAGE", "pgdt-pubdb@sha256:" + "ab" * 31), ("PGDT_WEB_IMAGE", "evil/pgdt-web@" + digest)):
        msg = got(**{var: bad})
        assert f"{var} is not" in msg and bad not in msg, (var, bad)


STAGING_DIGEST = "sha256:" + "cd" * 32
STAGING_RELEASE = {"PGDT_IMAGE_TAG": "a" * 40, "PGDT_API_IMAGE": "pgdt-api@" + STAGING_DIGEST, "PGDT_WEB_IMAGE": "pgdt-web@" + STAGING_DIGEST}


def staging_secrets():
    """What the operator's staging.secrets.env holds: no image, the localhost origin, and DSNs that connect as prod's roles (URL and keyword forms both)."""
    s = {k: v for k, v in secrets("s").items() if k not in env_check.PUB_DB and k not in ("KEYCLOAK_DB_PASSWORD", "PGDT_IMAGE_TAG")}
    s.update(GATEWAY_HOST="localhost", GATEWAY_ORIGIN="https://localhost:18443", PGDT_ISSUER="https://localhost:18443/auth/realms/pgdt", PGDT_JWKS_CA_FILE="/ca/lan_ca.crt",
             PGDT_PUB_DSN_RO="postgresql://pub_api_ro:x0@host.docker.internal:55433/pgdt_pub",
             PGDT_PUB_DSN_INTERNAL="postgresql://pub_api_internal:x1@host.docker.internal:55433/pgdt_pub",
             PGDT_PUB_DSN_LOG="host=host.docker.internal port=55433 dbname=pgdt_pub user=pub_log_w password=x2")
    return s


def test_staging_is_the_members_sites_stack_definition_on_the_loopback_run_only_by_the_digest_its_deploy_hands_over():
    """Decision 0051, slice 3: staging names compose.lan.yaml, binds 127.0.0.1:18443 in its committed identity, runs only by digest (the pins come from the deploy's
    environment, never the secrets file) and reads the shared publication database only as pub_api_ro, pub_api_internal and pub_log_w, the roles prod uses."""
    assert STAGING["GATEWAY_COMPOSE_FILE"] == LAN["GATEWAY_COMPOSE_FILE"] == "compose.lan.yaml"
    assert (STAGING["GATEWAY_BIND"], STAGING["GATEWAY_PORT"]) == ("127.0.0.1", "18443")
    assert "PASSWORD" not in (GW / "env" / "staging.env").read_text(encoding="utf-8")
    others = [MEMBERS, DRILL, LAN]

    def got(env=STAGING_RELEASE, **c):
        s = {**staging_secrets(), **c}
        return " | ".join(env_check.problems("staging", STAGING, s, secrets("l"), others, env))
    assert got() == ""
    assert "PGDT_API_IMAGE is not set" in got(env={"PGDT_IMAGE_TAG": "a" * 40})                       # by tag alone: refused
    assert "PGDT_IMAGE_TAG is not set" in got(env={})
    assert "set in the secrets file" in got(PGDT_WEB_IMAGE="pgdt-web@" + STAGING_DIGEST)             # the host never chooses staging's image
    assert "set in the secrets file" in got(PGDT_IMAGE_TAG="grid-0.6.0")
    assert "identity of a stack is committed" in got(GATEWAY_BIND=LAN_ADDR)                          # nor its bind
    assert got(PGDT_AUDIT_PATH="/audit/x") == "" and "PGDT_AUDIT_PATH is not" in got(PGDT_AUDIT_PATH="/x")   # the members' site's rules hold here as well
    for var, wrong in (("PGDT_PUB_DSN_RO", "postgresql://postgres:x9@h/pgdt_pub"), ("PGDT_PUB_DSN_INTERNAL", "user=pub_api_ro password=x9"),
                       ("PGDT_PUB_DSN_LOG", "postgresql://h/pgdt_pub")):
        msg = got(**{var: wrong})
        assert f"{var} does not connect as {env_check.PUB_ROLES[var]}" in msg and "x9" not in msg, var
    assert env_check.problems("members", MEMBERS, secrets("a"), None, DRILL, STAGING_RELEASE) == []          # the staging rules are staging's alone
    assert env_check.dsn_user("postgresql://pub%5Fapi_ro:p@h/db") == "pub_api_ro" and env_check.dsn_user("dbname=x") == ""


def test_the_check_reads_the_release_values_from_the_process_environment_as_compose_does(tmp_path):
    f = tmp_path / "staging.secrets.env"
    f.write_text("".join(f"{k}={v}\n" for k, v in staging_secrets().items()), encoding="utf-8")
    base = {k: v for k, v in os.environ.items() if k not in env_check.RELEASE}
    argv = [sys.executable, str(GW / "env_check.py"), "staging", str(GW / "env" / "staging.env"), str(f)]
    r = subprocess.run(argv, capture_output=True, text=True, env={**base, **STAGING_RELEASE}, timeout=30)
    assert r.returncode == 0, r.stderr
    r = subprocess.run(argv, capture_output=True, text=True, env=base, timeout=30)
    assert r.returncode == 2 and "PGDT_API_IMAGE is not set" in r.stderr and "x0" not in r.stderr


def test_the_lan_keycloak_keeps_what_it_shares_with_the_base_keycloak():
    """Only the store differs (dev-file on an external volume, no Keycloak database): image, command, hostname and proxy settings and restart policy are the base's."""
    import yaml
    base = yaml.safe_load((GW / "compose.yaml").read_text(encoding="utf-8"))["services"]["keycloak"]
    lan = yaml.safe_load((GW / "compose.lan.yaml").read_text(encoding="utf-8"))["services"]["keycloak"]
    bare = lambda v: __import__("re").sub(r":\?[^}]*\}", "}", str(v))                                        # the message of a required setting may differ
    for k in ("image", "command", "restart", "expose"):
        assert lan[k] == base[k], k
    for k in ("KC_BOOTSTRAP_ADMIN_USERNAME", "KC_BOOTSTRAP_ADMIN_PASSWORD", "KC_HTTP_ENABLED", "KC_HTTP_RELATIVE_PATH", "KC_HOSTNAME", "KC_PROXY_HEADERS", "KC_HEALTH_ENABLED", "GATEWAY_ORIGIN"):
        assert bare(lan["environment"][k]) == bare(base["environment"][k]), k
    assert "./realm-pgdt.json:/opt/keycloak/data/import/realm-pgdt.json:ro" in lan["volumes"]


def test_an_export_folder_inside_the_repository_is_refused():
    assert env_check.main(["--outside-repo", str(GW)]) == 2
    assert env_check.main(["--outside-repo", str(GW.parents[1] / "artifacts" / "x")]) == 2
    assert env_check.main(["--outside-repo", ""]) == 2                  # an empty path is refused, not read as the working directory
    other_drive = "Z:\\keys" if os.name == "nt" else "/nonexistent/keys"
    assert env_check.main(["--outside-repo", other_drive]) == 0


def test_the_accounts_are_compared_one_by_one():
    export = {"users": [{"username": "a", "enabled": True, "credentials": [{}]}, {"username": "b", "credentials": [{}, {}]}, {"username": "c", "enabled": False}]}
    exp = users.export_users(export)
    ok = "a|t|1\nb|t|2\nc|f|0\n"
    assert users.compare(exp, users.live_users(ok)) == []
    assert any(d.startswith("a: not") for d in users.compare(exp, users.live_users("b|t|2\nc|f|0\n")))
    assert any(d.startswith("d: in the new realm") for d in users.compare(exp, users.live_users(ok + "d|t|1\n")))
    assert any(d.startswith("b:") and "differ" in d for d in users.compare(exp, users.live_users("a|t|1\nb|t|1\nc|f|0\n")))
    assert any(d.startswith("c:") for d in users.compare(exp, users.live_users("a|t|1\nb|t|2\nc|t|0\n")))


def test_the_users_check_exits_1_on_a_difference_and_prints_no_credential(tmp_path):
    f = tmp_path / "export.json"
    f.write_text(json.dumps({"users": [{"username": "a", "credentials": [{"secretData": "hunter2hunter2"}]}]}), encoding="utf-8")
    r = subprocess.run([sys.executable, str(GW / "keycloak_users.py"), str(f)], input="", capture_output=True, text=True, timeout=30)
    assert r.returncode == 1 and "hunter2" not in r.stdout + r.stderr and "a: not in the new realm" in r.stdout
    r = subprocess.run([sys.executable, str(GW / "keycloak_users.py"), str(f)], input="a|t|1\n", capture_output=True, text=True, timeout=30)
    assert r.returncode == 0 and "0 differences" in r.stdout


def test_an_export_without_users_is_a_difference(tmp_path):
    f = tmp_path / "export.json"
    f.write_text(json.dumps({"realm": "pgdt"}), encoding="utf-8")
    r = subprocess.run([sys.executable, str(GW / "keycloak_users.py"), str(f)], input="a|t|1\n", capture_output=True, text=True, timeout=30)
    assert r.returncode == 1 and "holds no users" in r.stdout and "a: in the new realm but not in the export" in r.stdout


def test_the_import_guard_names_every_live_account_the_backup_does_not_hold(tmp_path):
    backup = tmp_path / "backup.json"
    backup.write_text(json.dumps({"users": [{"username": "a", "credentials": [{}]}, {"username": "b"}]}), encoding="utf-8")
    run = lambda rows: subprocess.run([sys.executable, str(GW / "keycloak_users.py"), "--covered-by", str(backup)], input=rows, capture_output=True, text=True, timeout=30)
    assert run("a|t|1\nb|t|0\n").returncode == 0 and run("").returncode == 0           # every live account is in the backup; an empty realm has nothing to lose
    r = run("a|t|1\nc|t|1\nd|t|0\n")
    assert r.returncode == 1 and "LOST: c " in r.stdout and "LOST: d " in r.stdout and "LOST: a" not in r.stdout
    assert users.missing_from(users.export_users(json.loads(backup.read_text(encoding="utf-8"))), users.live_users("a|t|1\nc|t|1\n")) == ["c"]


def test_the_import_refuses_a_realm_that_holds_accounts_unless_a_covering_backup_is_named():
    t = (GW / "release_up.sh").read_text(encoding="utf-8")
    code = re.sub(r"(?m)^\s*#.*$|\s#.*$", "", t)
    body = re.search(r"users-import\)(.*?);;\s*users-verify\)", code, re.S).group(1)
    assert body.index("keycloak_users.py --covered-by") < body.index("dc stop keycloak") < body.index("kc_run"), "the guard runs before the realm is touched"
    assert body.index("need_outside") < body.index("--covered-by") and "exit 3" in body


def test_the_release_script_checks_first_never_removes_volumes_and_keeps_the_hashes_out_of_the_repository():
    t = (GW / "release_up.sh").read_text(encoding="utf-8")
    code = re.sub(r"(?m)^\s*#.*$|\s#.*$", "", t)
    assert code.index("env_check.py") < code.index("dc up"), "the env files are checked before anything starts"
    assert not re.search(r"dc down\b[^;\n]*\s-v\b", code) and "--volumes" not in code, "never -v: the volumes are external and stay"
    assert code.count("need_outside") >= 3, "export, import and the helper's own definition each name the rule"
    assert "docker.sock" not in code
    assert "KC_DB_PASSWORD" not in code and "echo \"$new\"" not in code, "a secret is never printed"
    assert re.search(r"env_check\.py --rotate-sql \"\$secrets\" \| dc exec -T", code), "the new password goes in on standard input, in SQL the server quotes"


@pytest.mark.skipif(not usable_bash(), reason="no usable bash")
def test_the_release_script_refuses_without_an_environment_folder_and_with_an_unknown_environment():
    bash = usable_bash()
    env = {k: v for k, v in os.environ.items() if k != "PGDT_ENV_DIR"}
    r = subprocess.run([bash, str(GW / "release_up.sh"), "staging", "up"], capture_output=True, text=True, env=env, timeout=60)
    assert r.returncode != 0 and "PGDT_ENV_DIR" in r.stderr
    r = subprocess.run([bash, str(GW / "release_up.sh"), "production", "up"], capture_output=True, text=True, env={**env, "PGDT_ENV_DIR": str(GW)}, timeout=60)
    assert r.returncode == 2 and "usage" in r.stderr


def test_keycloak_is_healthy_only_when_the_realm_is_served():
    """Keycloak answers 503 (Bootstrap in progress) for a few seconds after its readiness probe passes; the proxy and the API must not start in that gap, and an import needs a migrated database."""
    import yaml
    hc = yaml.safe_load((GW / "compose.yaml").read_text(encoding="utf-8"))["services"]["keycloak"]["healthcheck"]["test"][1]
    assert "/auth/realms/pgdt/.well-known/openid-configuration" in hc and "grep -q 200" in hc and "health/ready" not in hc


PASSWORDS = ["plain-Password_0123456789", "it's a \"quote\"", "back\\slash'; DROP ROLE keycloak;--", "$HOME `id` $(id) \\n %s %L", "p" + chr(228) + "ssw" + chr(246) + "rd" + chr(12354), "x" * 200]


@pytest.mark.parametrize("password", PASSWORDS)
def test_the_rotation_sql_carries_any_password_without_quoting_it(password):
    import base64
    sql = env_check.rotate_sql(password)
    assert password not in sql                      # only its base64 form is in the statement
    b64 = re.search(r"decode\('([^']*)', 'base64'\)", sql).group(1)
    assert re.fullmatch(r"[A-Za-z0-9+/=]+", b64) and base64.b64decode(b64).decode("utf-8") == password
    assert sql.count("'") == 8 and sql.endswith(chr(92) + "gexec\n")          # the four literals of the template: no quote came from the password


def test_the_rotation_command_reads_the_password_from_the_file_and_refuses_without_one(tmp_path):
    f = tmp_path / "s.env"
    f.write_text("KEYCLOAK_DB_PASSWORD=abc-DEF_0123456789\n", encoding="utf-8")
    r = subprocess.run([sys.executable, str(GW / "env_check.py"), "--rotate-sql", str(f)], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0 and "YWJjLURFRl8wMTIzNDU2Nzg5" in r.stdout and "abc-DEF" not in r.stdout
    f.write_text("OTHER=1\n", encoding="utf-8")
    r = subprocess.run([sys.executable, str(GW / "env_check.py"), "--rotate-sql", str(f)], capture_output=True, text=True, timeout=30)
    assert r.returncode == 2 and r.stdout == ""
