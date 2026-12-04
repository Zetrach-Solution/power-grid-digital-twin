"""Make the gateway's administration safe to keep (G2 and G3 of the security proposal, 2026-11-06). THE PROJECT LEAD RUNS THIS; no agent does.

    python admin_setup.py --secret-file <path outside the repository> --admin-user <name>

Run from this directory, with the same host environment compose.yaml was started with; for a Keycloak that compose does not run (production on ESI, RUNBOOK "Production
on ESI"), set KEYCLOAK_CONTAINER to its container's name (pgdt-prd-keycloak) and it is reached by `docker exec` instead. It signs in as the bootstrap admin, which
Keycloak documents as temporary, and leaves
three things behind so that the bootstrap admin can then be deleted without breaking anything:

1. a service account, the client `pgdt-ops` in the master realm, that can do only what invite.sh and the backup need on the `pgdt` realm (ROLES below). It lives in master on
   purpose: its token endpoint is under /auth/realms/master, which Caddy answers 404, so its secret cannot be used from the public origin. A client in the `pgdt` realm would
   put a client_credentials endpoint where the web application's own token endpoint is.
2. its secret, written to --secret-file, owner-only. Keycloak makes the secret, this script reads it from Keycloak's answer, and it goes into that file and nowhere else:
   never an argument, never printed, never in a message. The file is for invite.sh and the backup script to read by path.
3. one named administrator in master with the admin role, whose password the project lead types at a hidden prompt (twice; it is not stored or shown) and for whom OTP enrolment
   is required at the first sign-in. Brute-force protection is switched on for master too (the realm file covers only `pgdt`).

It prints no secret. It refuses to overwrite a secret file or to create a second client or user of the same name, and if a step fails after something was created it deletes what it
made, so it can be run again. It does not delete the bootstrap admin: do that yourself once you have signed in with OTP at the console (RUNBOOK, "The gateway's administration").
"""
import argparse
import getpass
import json
import os
import pathlib
import subprocess
import sys

CLIENT = "pgdt-ops"
ROLE_CLIENT = "pgdt-realm"          # the client in master that holds the pgdt realm's roles
ROLES = ("manage-users", "view-users", "query-users", "query-groups", "view-realm", "view-clients", "query-clients")
SERVER = "http://localhost:8080/auth"
KCADM = "/opt/keycloak/bin/kcadm.sh"
MIN_PASSWORD = 14
CONTAINER_SETTING = "KEYCLOAK_CONTAINER"   # a Keycloak container compose does not run (pgdt-prd-keycloak); unset, the compose service keycloak


class Failed(Exception):
    """A step failed. The text never holds a secret or a password: only what was being done and kcadm's exit status."""


class Container:
    """Runs a command in the Keycloak container (`docker compose exec -T keycloak ...`, or `docker exec -i <name>` when KEYCLOAK_CONTAINER names one) and returns
    its output. Injected in the tests."""

    def __init__(self, cwd, name=None):
        self.cwd = cwd
        self.name = name if name is not None else (os.environ.get(CONTAINER_SETTING) or "").strip()

    def prefix(self):
        return ["docker", "exec", "-i", self.name] if self.name else ["docker", "compose", "-f", "compose.yaml", "exec", "-T", "keycloak"]

    def run(self, argv, stdin=None):
        r = subprocess.run([*self.prefix(), *argv], input=stdin, capture_output=True, text=True, cwd=self.cwd, timeout=120)
        if r.returncode != 0:
            raise Failed(f"`{' '.join(argv[:4])}` failed (exit {r.returncode}): {r.stderr.strip().splitlines()[-1][:160] if r.stderr.strip() else 'no message'}")
        return r.stdout.replace("\r", "")


def kc(box, *args, stdin=None):
    return box.run([KCADM, *args], stdin).strip()


def sign_in_as_bootstrap_admin(box):
    """The password stays in the container's environment and reaches kcadm in KC_CLI_PASSWORD, as invite.sh used to do."""
    box.run(["bash", "-c", f'KC_CLI_PASSWORD="$KC_BOOTSTRAP_ADMIN_PASSWORD" {KCADM} config credentials --server {SERVER} --realm master --user "$KC_BOOTSTRAP_ADMIN_USERNAME"'])


def sign_in_as_service_account(box, secret):
    """The proof that the secret works. It goes in on standard input and is read into KC_CLI_CLIENT_SECRET inside the container."""
    box.run(["bash", "-c", f"IFS= read -r KC_CLI_CLIENT_SECRET && export KC_CLI_CLIENT_SECRET && {KCADM} config credentials --server {SERVER} --realm master --client {CLIENT}"], secret + "\n")


def restrict_to_owner(path, run=subprocess.run, platform=sys.platform):
    """Owner-only before anything is written to the file. On Windows the inherited permissions are removed and the current user is granted full control."""
    if platform == "win32":
        user = f"{os.environ.get('USERDOMAIN', '')}\\{os.environ.get('USERNAME', '')}".strip("\\")
        r = run(["icacls", str(path), "/inheritance:r", "/grant:r", f"{user}:F"], capture_output=True, text=True)
        if r.returncode != 0:
            raise Failed("could not restrict the secret file to its owner (icacls); nothing was written to it")
    else:
        os.chmod(path, 0o600)


def check_destination(path):
    p = pathlib.Path(path)
    if not p.is_absolute():
        raise Failed("--secret-file must be an absolute path")
    if p.exists():
        raise Failed("--secret-file already exists; this script never overwrites a secret (remove it yourself if you mean to replace it)")
    if not p.parent.is_dir():
        raise Failed("the folder of --secret-file does not exist")
    for d in (p.parent, *p.parent.parents):
        if (d / ".git").exists():
            raise Failed("--secret-file is inside a git repository; it belongs outside, in PGDT_state")


def ask_password(prompt=getpass.getpass):
    first = prompt("Password for the new administrator (not shown): ")
    if len(first) < MIN_PASSWORD:
        raise Failed(f"the password must be at least {MIN_PASSWORD} characters")
    if prompt("Again: ") != first:
        raise Failed("the two entries differ")
    return first


def setup(box, secret_file, admin_user, password, restrict=None):
    created = {}
    try:
        sign_in_as_bootstrap_admin(box)
        if kc(box, "get", "clients", "-r", "master", "-q", f"clientId={CLIENT}", "--fields", "id", "--format", "csv", "--noquotes"):
            raise Failed(f"the client {CLIENT} already exists in master; nothing was changed")
        if kc(box, "get", "users", "-r", "master", "-q", f"username={admin_user}", "-q", "exact=true", "--fields", "id", "--format", "csv", "--noquotes"):
            raise Failed(f"a master user named {admin_user} already exists; nothing was changed")
        cid = kc(box, "create", "clients", "-r", "master", "-s", f"clientId={CLIENT}", "-s", "enabled=true", "-s", "publicClient=false", "-s", "serviceAccountsEnabled=true",
                 "-s", "standardFlowEnabled=false", "-s", "directAccessGrantsEnabled=false", "-s", "implicitFlowEnabled=false", "-s", "clientAuthenticatorType=client-secret", "-i")
        created["client"] = cid
        roles = [x for r in ROLES for x in ("--rolename", r)]
        kc(box, "add-roles", "-r", "master", "--uusername", f"service-account-{CLIENT}", "--cclientid", ROLE_CLIENT, *roles)
        # Keycloak made the secret; it is read from the answer and goes to the file, whose permissions are set before it is written.
        secret = kc(box, "get", f"clients/{cid}/client-secret", "-r", "master", "--fields", "value", "--format", "csv", "--noquotes")
        if len(secret) < 20:
            raise Failed("Keycloak did not return a client secret of the expected form")
        os.close(os.open(secret_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))      # empty first; its permissions are set before the secret goes in
        created["file"] = secret_file
        (restrict or restrict_to_owner)(secret_file)
        with open(secret_file, "w", encoding="utf-8", newline="\n") as f:
            f.write(secret + "\n")
        uid = kc(box, "create", "users", "-r", "master", "-s", f"username={admin_user}", "-s", "enabled=true", "-s", 'requiredActions=["CONFIGURE_TOTP"]', "-i")
        created["user"] = uid
        kc(box, "update", f"users/{uid}/reset-password", "-r", "master", "-f", "-", "-n", stdin=json.dumps({"type": "password", "value": password, "temporary": False}))
        kc(box, "add-roles", "-r", "master", "--uusername", admin_user, "--rolename", "admin")
        kc(box, "update", "realms/master", "-s", "bruteForceProtected=true", "-s", "failureFactor=5")
        sign_in_as_service_account(box, secret)                      # the proof: the file's secret works, and the account can see the pgdt realm
        kc(box, "get", "realms/pgdt", "--fields", "realm")
    except BaseException:
        undo(box, created)
        raise
    finally:
        try:
            box.run(["bash", "-c", "rm -rf ~/.keycloak"])
        except Failed:
            pass
    return created


def undo(box, created):
    """Delete what this run made, so the script can be run again. Best effort; the original error is the one reported."""
    try:
        sign_in_as_bootstrap_admin(box)
        if "user" in created:
            kc(box, "delete", f"users/{created['user']}", "-r", "master")
        if "client" in created:
            kc(box, "delete", f"clients/{created['client']}", "-r", "master")
    except Failed:
        pass
    if "file" in created:
        try:
            os.remove(created["file"])
        except OSError:
            pass


def main(argv=None, box=None, prompt=getpass.getpass):
    ap = argparse.ArgumentParser(description="Create the service account and the named administrator (the project lead runs this).")
    ap.add_argument("--secret-file", required=True)
    ap.add_argument("--admin-user", required=True)
    a = ap.parse_args(argv)
    here = pathlib.Path(__file__).resolve().parent
    try:
        if not a.admin_user or any(c in a.admin_user for c in ' "\'\\/'):
            raise Failed("--admin-user must be a plain user name")
        check_destination(a.secret_file)
        password = ask_password(prompt)
        setup(box or Container(here), a.secret_file, a.admin_user, password)
    except Failed as e:
        print(f"REFUSED or FAILED: {e}", file=sys.stderr)
        return 2
    print(f"done: client {CLIENT} (roles: {', '.join(ROLES)}), its secret in the file you named (not shown), master user {a.admin_user} with OTP required at first sign-in, brute-force protection on master.")
    print("Next, yourself: sign in at the loopback console with OTP, then delete the bootstrap admin (RUNBOOK, \"The gateway's administration\").")
    return 0


if __name__ == "__main__":
    sys.exit(main())
