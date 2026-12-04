#!/usr/bin/env python3
"""Give the API's three database roles a password, without a password ever leaving the process in clear.

pub_api_ro (the member view), pub_api_internal (the internal view) and pub_log_w (the access log, insert only) are created LOGIN with no password (migrate_pub_001), and pg_hba asks for
scram-sha-256 on every address but the container's own loopback, so the API on the host cannot log in until each role has one. This sets them.

What it does, per role:
  1. Reads the secrets file (--secrets, outside git). A password already in it is kept; a missing one is generated (secrets.token_urlsafe(32)).
     The file is written BEFORE the database is touched, created with an owner-only ACL (icacls on Windows, chmod 600 elsewhere), by temp file and rename.
  2. Compares the role's stored verifier (pg_authid.rolpassword) with the password in the file. If they agree, nothing is done for that role.
  3. Otherwise it applies `ALTER ROLE ... PASSWORD '<SCRAM-SHA-256 verifier>'` for both roles in one transaction, through `docker exec -i psql` on stdin.
     The statement carries the salted verifier, not the password, so neither argv nor the server log (log_statement = ddl) ever holds the password.
Re-running changes nothing and says so. It prints which roles it changed, kept or generated; it never prints a password, a verifier or a DSN.

It writes only the role catalogue of the publication database. It refuses any container not named pgdt_pub* (so never the warehouse, pgdt-db, or the frozen baseline),
and the DSNs it writes point at that container's published loopback port. --check reads and reports and changes nothing (no file, no role).

    python db/pub/set_api_passwords.py --secrets <path>/pub_api_dryrun.env [--check]

Environment: DT_PUB_CONTAINER (default pgdt_pub), DT_PUB_ADMIN_USER (default postgres), as for db/pub/apply_pub.py.
"""
import argparse
import base64
import getpass
import hashlib
import hmac
import os
import pathlib
import re
import secrets
import subprocess
import sys

ROLES = {"pub_api_ro": "PGDT_PUB_DSN_RO", "pub_api_internal": "PGDT_PUB_DSN_INTERNAL", "pub_log_w": "PGDT_PUB_DSN_LOG"}
DATABASE = "pgdt_pub"
ITERATIONS = 4096                                                   # PostgreSQL's default scram_iterations
PASSWORD_BYTES = 32
SAFE_PASSWORD = re.compile(r"[A-Za-z0-9_-]{20,}")                   # token_urlsafe's alphabet: nothing that needs quoting in SQL or a URL
TIMEOUT = 60


def container():
    name = os.environ.get("DT_PUB_CONTAINER", "pgdt_pub")
    if not name.startswith("pgdt_pub"):
        sys.exit(f"refusing container {name!r}: this tool serves the publication database only (a container named pgdt_pub*)")
    return name


def scram_verifier(password, salt=None, iterations=ITERATIONS):
    salt = salt if salt is not None else secrets.token_bytes(16)
    salted = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    client_key = hmac.new(salted, b"Client Key", hashlib.sha256).digest()
    stored_key = hashlib.sha256(client_key).digest()
    server_key = hmac.new(salted, b"Server Key", hashlib.sha256).digest()
    b64 = lambda b: base64.b64encode(b).decode("ascii")
    return f"SCRAM-SHA-256${iterations}:{b64(salt)}${b64(stored_key)}:{b64(server_key)}"


def verifier_matches(verifier, password):
    """True when `verifier` (a stored SCRAM-SHA-256 string) was made from `password`. Anything else, including no password or an md5 verifier, is False."""
    m = re.fullmatch(r"SCRAM-SHA-256\$(\d+):([^$]+)\$([^:]+):(.+)", verifier or "")
    if not m:
        return False
    iterations, salt = int(m.group(1)), base64.b64decode(m.group(2))
    return hmac.compare_digest(scram_verifier(password, salt, iterations), verifier)


def read_env(path):
    out = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip()
    return out


def password_in(dsn):
    m = re.fullmatch(r"postgresql://[^:@/]+:([^@/]+)@[^/]+/\w+", dsn or "")
    return m.group(1) if m and SAFE_PASSWORD.fullmatch(m.group(1)) else None


def restrict_to_owner(path):
    """Owner-only: the inherited ACL is removed and the current user alone is granted access (icacls); chmod 600 where there is no icacls."""
    if os.name == "nt":
        r = subprocess.run(["icacls", str(path), "/inheritance:r", "/grant:r", f"{getpass.getuser()}:(F)"], capture_output=True, text=True, timeout=TIMEOUT)
        if r.returncode:
            sys.exit(f"could not restrict {path} to its owner (icacls exit {r.returncode}); nothing was written to it")
    else:
        os.chmod(path, 0o600)


def write_secrets(path, dsns):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(b"")                                            # create it empty, restrict it, only then put the passwords in
    restrict_to_owner(tmp)
    body = "# Publication database logins for the API. Not for git; owner-only.\n" + "".join(f"{k}={v}\n" for k, v in dsns.items())
    with open(tmp, "wb") as f:
        f.write(body.encode("utf-8"))
    os.replace(tmp, path)


def docker_psql(name, admin, sql=None, data=None):
    cmd = ["docker", "exec", "-i", name, "psql", "-U", admin, "-d", DATABASE, "-X", "-At", "-q", "-v", "ON_ERROR_STOP=1", "--single-transaction"]
    if sql is not None:
        cmd += ["-c", sql]
    r = subprocess.run(cmd, input=data, capture_output=True, timeout=TIMEOUT)
    if r.returncode:
        sys.exit(f"psql failed ({r.returncode}): {r.stderr.decode('utf-8', 'replace')[-500:]}")
    return r.stdout.decode("utf-8")


def stored_verifiers(name, admin):
    rows = docker_psql(name, admin, "SELECT rolname || '|' || coalesce(rolpassword, '') FROM pg_authid WHERE rolname IN (" + ", ".join(f"'{r}'" for r in ROLES) + ")")
    found = dict(line.split("|", 1) for line in rows.splitlines() if "|" in line)
    missing = sorted(set(ROLES) - set(found))
    if missing:
        sys.exit(f"role(s) {missing} do not exist in {name}: run db/pub/apply_pub.py first")
    return found


def published_port(name):
    r = subprocess.run(["docker", "port", name, "5432/tcp"], capture_output=True, text=True, timeout=TIMEOUT)
    m = re.search(r"127\.0\.0\.1:(\d+)", r.stdout)
    if not m:
        sys.exit(f"{name} publishes no 127.0.0.1 port for 5432; the API would have nowhere to connect (or it is published on another address, which this tool will not write into a DSN)")
    return m.group(1)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--secrets", required=True, type=pathlib.Path, help="the env file to read and write, outside git")
    ap.add_argument("--check", action="store_true", help="report only; write no file and change no role")
    args = ap.parse_args(argv)
    name, admin = container(), os.environ.get("DT_PUB_ADMIN_USER", "postgres")
    port = published_port(name)
    env = read_env(args.secrets)
    passwords, source = {}, {}
    for role, var in ROLES.items():
        pw = password_in(env.get(var))
        passwords[role], source[role] = (pw, "file") if pw else (secrets.token_urlsafe(PASSWORD_BYTES), "generated")
    seen = set()
    for role in ROLES:                                              # the roles must differ: a repeated password is replaced
        if passwords[role] in seen:
            passwords[role], source[role] = secrets.token_urlsafe(PASSWORD_BYTES), "generated"
        seen.add(passwords[role])
    stored = stored_verifiers(name, admin)
    todo = [r for r in ROLES if not verifier_matches(stored[r], passwords[r])]
    for r in ROLES:
        print(f"{r}: password {source[r]}; database {'needs it' if r in todo else 'already agrees'}")
    if args.check:
        print("check only: nothing written")
        return 0
    if "generated" in source.values():
        dsns = {var: f"postgresql://{role}:{passwords[role]}@127.0.0.1:{port}/{DATABASE}" for role, var in ROLES.items()}
        write_secrets(args.secrets, dsns)
        print(f"wrote {args.secrets} (owner-only)")
    if not todo:
        print("nothing to change")
        return 0
    statements = "".join(f"ALTER ROLE {r} PASSWORD '{scram_verifier(passwords[r])}';\n" for r in todo)
    docker_psql(name, admin, data=statements.encode("ascii"))
    again = stored_verifiers(name, admin)
    bad = [r for r in ROLES if not verifier_matches(again[r], passwords[r])]
    if bad:
        sys.exit(f"after the change {bad} still do not agree with the secrets file")
    print(f"changed roles: {', '.join(todo)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
