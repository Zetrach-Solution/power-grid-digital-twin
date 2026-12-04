"""Give the live `pgdt` realm its sign-in languages: Japanese by default, English offered (the web page asks for the language it is read in, `ui_locales`).

    python realm_locale.py [--check]

Why a script and not the realm file: compose.yaml starts Keycloak with `start --import-realm`, which skips a realm that already exists, so editing realm-pgdt.json reaches a new
stack only (the file carries the same three settings for that). A stack that is already running needs the settings applied to its realm, once.

What it sets, with kcadm inside the Keycloak container (`docker compose exec -T keycloak`), run from this directory with the same host environment compose.yaml was started with:
    internationalizationEnabled = true,  supportedLocales = ["ja","en"],  defaultLocale = ja
It signs in as the bootstrap admin from the container's own environment (the password never leaves the container and is never printed, as in admin_setup.py), reads the three
settings, changes only those that differ, reads them again and says what it did. Running it twice changes nothing the second time. --check reads and reports and changes nothing.
It changes no user, no client, no secret and no other setting of the realm, and signs out of kcadm (removes ~/.keycloak) when it ends.

Reversal (it prints the previous values when it changes anything): kcadm.sh update realms/pgdt -s internationalizationEnabled=<old> -s 'supportedLocales=<old>' -s defaultLocale=<old>.
Who runs it: the service account `pgdt-ops` has no right to manage the realm (admin_setup.py), so this signs in as the bootstrap admin, which is the project lead's to use or to
delegate for a named run; an agent does not run it on its own.
"""
import argparse
import json
import pathlib
import sys

from admin_setup import KCADM, Container, Failed, kc, sign_in_as_bootstrap_admin

REALM = "pgdt"
WANT = {"internationalizationEnabled": True, "supportedLocales": ["ja", "en"], "defaultLocale": "ja"}


def current(box):
    out = kc(box, "get", f"realms/{REALM}", "--fields", ",".join(WANT))
    got = json.loads(out)
    return {k: got.get(k) for k in WANT}


def differs(now):
    """The settings that are not what is wanted. The locale list is compared as a set: the order Keycloak returns it in does not matter."""
    out = {}
    for k, want in WANT.items():
        have = now.get(k)
        same = (sorted(have) == sorted(want)) if isinstance(want, list) and isinstance(have, list) else have == want
        if not same:
            out[k] = have
    return out


def args_for(keys):
    out = []
    for k in keys:
        v = WANT[k]
        out += ["-s", f"{k}={json.dumps(v, separators=(',', ':'))}" if isinstance(v, (list, bool)) else f"{k}={v}"]
    return out


def apply(box, check_only=False):
    """(settings that were different, settings now). Raises Failed if a setting is still different after the change."""
    try:
        sign_in_as_bootstrap_admin(box)
        before = differs(current(box))
        if before and not check_only:
            kc(box, "update", f"realms/{REALM}", *args_for(before))
            if differs(current(box)):
                raise Failed("after the update the realm still differs from the wanted settings; see the console")
        return before, current(box)
    finally:
        try:
            box.run(["bash", "-c", "rm -rf ~/.keycloak"])
        except Failed:
            pass


def main(argv=None, box=None):
    ap = argparse.ArgumentParser(description="Set the sign-in languages of the live pgdt realm.")
    ap.add_argument("--check", action="store_true", help="report only; change nothing")
    a = ap.parse_args(argv)
    try:
        before, now = apply(box or Container(pathlib.Path(__file__).resolve().parent), a.check)
    except Failed as e:
        print(f"FAILED: {e}", file=sys.stderr)
        return 2
    if not before:
        print(f"realm {REALM}: already as wanted ({json.dumps(now)}); nothing changed")
    elif a.check:
        print(f"realm {REALM}: would change {json.dumps(before)} to the wanted settings; --check changed nothing")
        return 1
    else:
        print(f"realm {REALM}: changed. Previous values: {json.dumps(before)}. Now: {json.dumps(now)}")
        print(f"Reversal: {KCADM} update realms/{REALM} " + " ".join(f"-s '{k}={json.dumps(v)}'" for k, v in before.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
