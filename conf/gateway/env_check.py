"""What is wrong with the env files a stack is started from (Zetrach-Solution/power-grid-dt-history#1649). Names only: no value is ever put in a message.

    python env_check.py <staging|members|drill|lan> <identity file> <secrets file> [<another environment's secrets file> ...]
    python env_check.py --outside-repo <path>        # exit 2 if the path is inside the repository (an export of password hashes must not be)
    python env_check.py --rotate-sql <secrets file>  # the SQL that sets the Keycloak database role to the file's KEYCLOAK_DB_PASSWORD (the password is never quoted: it travels base64-encoded)

A stack is the committed identity file (`env/<env>.env`: project, volumes, ports) plus the operator's secrets file (passwords, DSNs, origin, TLS), kept outside the
repository. This checks that the two together are a stack that shares nothing with the other environment, binds where the rule allows and names every required
setting. The release values (PGDT_IMAGE_TAG and the digest pins) are read from the process environment too, as compose reads them there before any env file: the
staging deploy hands them over that way, and the staging secrets file may not set them. Exit 0 if nothing is wrong, 2 if anything is.
"""
import base64
import importlib.util
import ipaddress
import os
import re
import sys
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.realpath(os.path.join(HERE, "..", ".."))
_spec = importlib.util.spec_from_file_location("gateway_preflight", os.path.join(HERE, "preflight.py"))
preflight = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(preflight)

ENVIRONMENTS = ("staging", "members", "drill", "lan")
IDENTITY = ("GATEWAY_PROJECT", "KEYCLOAK_VOLUME", "PUB_DB_VOLUME", "GATEWAY_PORT", "KEYCLOAK_ADMIN_PORT")
OPTIONAL_IDENTITY = ("GATEWAY_COMPOSE_FILE", "GATEWAY_BIND")       # an identity file may give these (the compose file a stack is started from; staging's loopback bind); then the secrets file may not differ
# What the operator's file must give. Defaults the compose file has (bind, API upstream, snapshot folder, audit path) are not required.
REQUIRED = ("PGDT_IMAGE_TAG", "GATEWAY_HOST", "GATEWAY_ORIGIN", "GATEWAY_TLS", "KEYCLOAK_ADMIN", "KEYCLOAK_ADMIN_PASSWORD", "KEYCLOAK_DB_PASSWORD", "PUB_DB_PASSWORD",
            "PUB_API_RO_PASSWORD", "PUB_API_INTERNAL_PASSWORD", "PUB_LOG_W_PASSWORD", "PGDT_ISSUER", "PGDT_PUB_DSN_RO", "PGDT_PUB_DSN_INTERNAL", "PGDT_PUB_DSN_LOG")
# A stack started from its own compose file does not need what that file leaves out, and is asked for what it adds. compose.lan.yaml (lan and staging): Keycloak keeps its own
# file store, and the API reads the host's publication database, so no pub-db, no pub-restore and no Keycloak database; the API's own settings stay required, and so does the
# file of the LAN CA the API trusts.
PUB_DB = ("PUB_DB_VOLUME", "PUB_DB_PASSWORD", "PUB_API_RO_PASSWORD", "PUB_API_INTERNAL_PASSWORD", "PUB_LOG_W_PASSWORD")
NOT_ASKED = {"compose.lan.yaml": set(PUB_DB) | {"KEYCLOAK_DB_PASSWORD", "KEYCLOAK_ADMIN_PORT"}}
ASKED_ALSO = {"compose.lan.yaml": ("PGDT_JWKS_CA_FILE",)}
SECRETS = ("KEYCLOAK_ADMIN_PASSWORD", "KEYCLOAK_DB_PASSWORD", "PUB_DB_PASSWORD", "PUB_API_RO_PASSWORD", "PUB_API_INTERNAL_PASSWORD", "PUB_LOG_W_PASSWORD")


def parse(text):
    """KEY=VALUE lines of an env file; a trailing ` # comment` and blank or comment lines are dropped."""
    out = {}
    for line in text.splitlines():
        m = re.match(r"^\s*([A-Z][A-Z0-9_]*)=(.*?)\s*$", line)
        if m:
            out[m.group(1)] = re.sub(r"\s+#.*$", "", m.group(2)).strip().strip("\"'")
    return out


def inside_repository(path):
    try:
        return os.path.commonpath([os.path.realpath(path), REPO_ROOT]) == REPO_ROOT
    except ValueError:                      # another drive on Windows: not inside
        return False


def jwks_problems(merged, compose):
    """The API container fetches the token keys from the Keycloak of its own stack. A URL on the origin's own host name or address, or on the machine itself, is the hairpin
    a container cannot make: every member token would be refused while every anonymous probe still looked fine."""
    url = merged.get("PGDT_JWKS_URL", "")
    if not url:
        return []
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    own = {"localhost", "host.docker.internal", (urllib.parse.urlsplit(merged.get("GATEWAY_ORIGIN", "")).hostname or "").lower(), merged.get("GATEWAY_HOST", "").strip("[]").lower()}
    own.discard("")
    try:
        loopback = ipaddress.ip_address(host).is_loopback
    except ValueError:
        loopback = False
    if host in own or loopback:
        return ["PGDT_JWKS_URL is on this machine's own address or on the origin's host name, which the api container cannot reach: use the Keycloak inside the stack (see env.template)"]
    return []


def lan_problems(merged):
    """What the LAN stack (compose.lan.yaml) fixes: the proxy's upstream is its own api."""
    if merged.get("GATEWAY_API_UPSTREAM", "api:8000") != "api:8000":
        return ["GATEWAY_API_UPSTREAM is set to something other than api:8000: this stack's proxy reaches its own api"]
    return []


def audit_problems(merged):
    """The disclosure audit is kept only inside the audit volume, which both compose files mount at /audit. Any other path in the container is lost when the api is
    recreated, and the API's own check (dt/disclosure audit_problem) cannot tell: it sees an absolute, writable path. Unset, the compose files' default applies."""
    value = merged.get("PGDT_AUDIT_PATH", "")
    if value and not re.fullmatch(r"/audit/(?!\.\.?$)[A-Za-z0-9._-]+", value):
        return ["PGDT_AUDIT_PATH is not a file directly inside /audit, the audit volume: a record anywhere else is not kept (leave it unset for the default)"]
    return []


def basemap_problems(merged):
    """The web bundle asks for /basemap/basemap.pmtiles (Dockerfile.web VITE_BASEMAP_PMTILES_URL). A folder of the host that lacks that name serves a 404 for the map."""
    folder = merged.get("GATEWAY_BASEMAP_DIR", "")
    if folder and re.search(r"[\\/:]", folder) and not os.path.isfile(os.path.join(folder, "basemap.pmtiles")):
        return ["GATEWAY_BASEMAP_DIR has no file named basemap.pmtiles: the bundle asks for /basemap/basemap.pmtiles"]
    return []


# Pins by digest (decision 0051, slice 2): optional; set, each wins over PGDT_IMAGE_TAG for its image in every compose file of this folder.
PINS = {"PGDT_API_IMAGE": "pgdt-api", "PGDT_WEB_IMAGE": "pgdt-web", "PGDT_PUBDB_IMAGE": "pgdt-pubdb"}


def pin_problems(merged):
    """A pin names its own image by digest, `<name>@sha256:<64 hex>`: never a tag, never another image (conf/deploy/image_digests.py pin prints the lines)."""
    return [f"{var} is not {name}@sha256:<64 hex>: a pin names this image by its digest, never by a tag or another name"
            for var, name in PINS.items() if merged.get(var) and not re.fullmatch(re.escape(name) + r"@sha256:[0-9a-f]{64}", merged[var])]


# The release values a deploy may hand compose in its own environment, which compose reads before any env file (conf/deploy/staging_deploy.py sets them for staging).
RELEASE = ("PGDT_IMAGE_TAG",) + tuple(PINS)
# The publication roles prod's API connects as (db/pub/migrate_pub_003_grants.sql: SELECT only for the two views, INSERT into the access log only for the third).
PUB_ROLES = {"PGDT_PUB_DSN_RO": "pub_api_ro", "PGDT_PUB_DSN_INTERNAL": "pub_api_internal", "PGDT_PUB_DSN_LOG": "pub_log_w"}


def dsn_user(dsn):
    """The user a connection string names, in URL form (postgresql://user:...@host/db) or keyword form (user=...); '' when it names none."""
    if "://" in dsn:
        return urllib.parse.unquote(urllib.parse.urlsplit(dsn).username or "")
    m = re.search(r"(?:^|\s)user\s*=\s*'?([^\s']+)", dsn)
    return m.group(1) if m else ""


def staging_problems(secrets, merged):
    """Staging (decision 0051, slice 3) runs the digests its deploy reads from the record of the merged commit, and reads the publication database prod reads, as prod's roles."""
    out = [f"{name} is set in the secrets file: staging runs the digest its deploy reads from the record of the merged commit, never a value chosen at the host"
           for name in RELEASE if secrets.get(name)]
    out += [f"{name} is not set: staging runs only by digest (conf/deploy/staging_deploy.py sets it)" for name in ("PGDT_API_IMAGE", "PGDT_WEB_IMAGE") if not merged.get(name)]
    out += [f"{name} does not connect as {role}: staging reads the shared publication database with the roles prod uses"
            for name, role in PUB_ROLES.items() if merged.get(name) and dsn_user(merged[name]) != role]
    return out


def problems(env_name, identity, secrets, other_secrets=None, other_identity=None, environ=None):
    """`other_secrets` and `other_identity` are one dict or a list of them: every other environment. `environ` holds the RELEASE values of the process environment, which
    compose reads before the env files."""
    other_secrets = [other_secrets] if isinstance(other_secrets, dict) else other_secrets
    other_identity = [other_identity] if isinstance(other_identity, dict) else other_identity
    out = []
    merged = {**identity, **secrets, **{k: v for k, v in (environ or {}).items() if k in RELEASE and v}}
    compose = identity.get("GATEWAY_COMPOSE_FILE")
    if compose is not None and (compose not in NOT_ASKED or not os.path.isfile(os.path.join(HERE, compose))):
        out.append(f"GATEWAY_COMPOSE_FILE names {compose}, which is not a compose file of this folder that env_check knows")
    skipped = NOT_ASKED.get(compose, set())
    for name in REQUIRED + IDENTITY + ASKED_ALSO.get(compose, ()):
        if name in skipped:
            continue
        if not merged.get(name):
            out.append(f"{name} is not set")
    for name in IDENTITY:
        if name in secrets and secrets[name] != identity.get(name):
            out.append(f"{name} is set in the secrets file to something other than the identity file's value: the identity of a stack is committed, not chosen at the host")
    for name in OPTIONAL_IDENTITY:
        if name in identity and name in secrets and secrets[name] != identity[name]:
            out.append(f"{name} is set in the secrets file to something other than the identity file's value: the identity of a stack is committed, not chosen at the host")
    for name in ("GATEWAY_BIND", "KEYCLOAK_ADMIN_BIND"):          # the administration console is held to the same rule as the proxy
        if not preflight.bind_ok(merged.get(name, "127.0.0.1")):
            out.append(f"{name} is not a tailnet address (100.64.0.0/10), the admitted IIS address (the host setting {preflight.MEMBERS_SITE_SETTING}) or 127.0.0.1")
    if "KEYCLOAK_ADMIN_PORT" not in skipped:
        out += preflight.admin_problems(merged)
    host = merged.get("GATEWAY_HOST", "")
    try:
        address = ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        address = None
    if address is not None and merged.get("GATEWAY_TLS") == "internal":
        out.append("GATEWAY_HOST is an address and GATEWAY_TLS is internal: the proxy's own certificate is made for a host name (use localhost for a dry run)")
    if (host == "localhost" or (address is not None and address.is_loopback)) and not merged.get("PGDT_JWKS_URL") and compose != "compose.lan.yaml":      # the LAN compose file defaults it to its own Keycloak
        out.append("GATEWAY_HOST is this machine, which the api container cannot reach: set PGDT_JWKS_URL to the Keycloak inside the stack (see env.template)")
    out += jwks_problems(merged, compose) + basemap_problems(merged) + pin_problems(merged) + audit_problems(merged)
    if compose == "compose.lan.yaml":
        out += lan_problems(merged)
    if env_name == "staging":
        out += staging_problems(secrets, merged)
    origin, issuer = merged.get("GATEWAY_ORIGIN", ""), merged.get("PGDT_ISSUER", "")
    if origin and issuer and issuer != origin.rstrip("/") + "/auth/realms/pgdt":
        out.append("PGDT_ISSUER is not <GATEWAY_ORIGIN>/auth/realms/pgdt, so every token would be refused")
    if merged.get("PGDT_PUB_DSN_RO") and merged.get("PGDT_PUB_DSN_RO") == merged.get("PGDT_PUB_DSN_INTERNAL"):
        out.append("PGDT_PUB_DSN_RO and PGDT_PUB_DSN_INTERNAL are the same connection string: the two views would not be two roles")
    values = [merged.get(n) for n in SECRETS if merged.get(n)]
    if len(values) != len(set(values)):
        out.append("two secrets in this file have the same value: each credential is its own")
    for name in SECRETS:
        v = merged.get(name, "")
        if v and len(v) < 16:
            out.append(f"{name} is shorter than 16 characters")
    if merged.get("KEYCLOAK_DB_PASSWORD") and not re.fullmatch(r"[A-Za-z0-9._-]+", merged["KEYCLOAK_DB_PASSWORD"]):
        out.append("KEYCLOAK_DB_PASSWORD has a character other than letters, digits, . _ - (the rotation passes it to SQL)")
    for other in other_identity or []:
        for name in IDENTITY:
            if name == "GATEWAY_PORT" and other.get("GATEWAY_COMPOSE_FILE") != identity.get("GATEWAY_COMPOSE_FILE"):
                continue                      # two stacks of different compose files meet on a port only when they bind the same address, which the host's own file decides
            if other.get(name) and other.get(name) == identity.get(name):
                out.append(f"{name} is the same in two environments: they would share it")
    theirs = {o.get(n) for o in other_secrets or [] for n in SECRETS if o.get(n)}
    for name in SECRETS:
        if merged.get(name) and merged.get(name) in theirs:
            out.append(f"{name} has a value that another environment also uses: environments share no credential")
    return out


def rotate_sql(password):
    """SQL that sets the keycloak role's password to `password`, whatever characters it holds. The value is handed over base64-encoded (letters, digits, + / =: nothing that
    SQL or a shell treats specially) and the server builds the statement with %L, which quotes any string correctly, so a quote or a backslash in the password cannot end the
    literal or be read as an escape."""
    b64 = base64.b64encode(password.encode("utf-8")).decode("ascii")
    return "SELECT format('ALTER ROLE keycloak PASSWORD %L', convert_from(decode('" + b64 + "', 'base64'), 'UTF8')) " + chr(92) + "gexec" + chr(10)


def main(argv):
    if argv[:1] == ["--outside-repo"]:
        if len(argv) != 2 or inside_repository(argv[1]):
            print("REFUSED: the path is missing or inside the repository; password hashes never enter it", file=sys.stderr)
            return 2
        return 0
    if argv[:1] == ["--rotate-sql"]:
        password = parse(open(argv[1], encoding="utf-8").read()).get("KEYCLOAK_DB_PASSWORD", "") if len(argv) == 2 else ""
        if not password:
            print("REFUSED: no KEYCLOAK_DB_PASSWORD in the file", file=sys.stderr)
            return 2
        sys.stdout.write(rotate_sql(password))
        return 0
    if len(argv) < 3 or argv[0] not in ENVIRONMENTS:
        print(__doc__, file=sys.stderr)
        return 2
    env_name, ident_path, secrets_path = argv[:3]
    read = lambda p: parse(open(p, encoding="utf-8").read())
    identity, secrets = read(ident_path), read(secrets_path)
    other_ident = [parse(open(os.path.join(HERE, "env", n + ".env"), encoding="utf-8").read()) for n in ENVIRONMENTS if n != env_name]
    bad = []
    if inside_repository(secrets_path):
        bad.append("the secrets file is inside the repository")
    bad += problems(env_name, identity, secrets, [read(a) for a in argv[3:]], other_ident, {k: os.environ.get(k, "") for k in RELEASE})
    for b in bad:
        print("REFUSED: " + b, file=sys.stderr)
    return 2 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
