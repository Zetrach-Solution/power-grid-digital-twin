"""Check, user by user, that a Keycloak realm's accounts arrived intact after an import (Zetrach-Solution/power-grid-dt-history#1649). Prints names of accounts, never a credential.

    release_up.sh <env> users-verify <export file>      # runs this with the export and the live database's rows
    keycloak_users.py --covered-by <backup export>      # the import's guard: every account the live database holds is in the named backup (rows on standard input)

The export (`kc.sh export --users realm_file`) holds each user's name, enabled flag, group memberships and credentials. The live side is read from the
Keycloak database: one row per account, `username|enabled|number of credentials`. An account is intact when it is present, has the same enabled flag and has
as many credentials as the export gave it. Any account missing from either side, or differing, is named and the exit status is 1.
"""
import json
import sys


def export_users(doc):
    """{username: (enabled, credential count)} from an exported realm document."""
    return {u["username"]: (bool(u.get("enabled", True)), len(u.get("credentials") or [])) for u in doc.get("users") or []}


def live_users(rows):
    """{username: (enabled, credential count)} from lines `username|t or f|n` (psql -At)."""
    out = {}
    for line in rows.splitlines():
        if not line.strip():
            continue
        name, enabled, n = line.rsplit("|", 2)
        out[name] = (enabled.strip() == "t", int(n))
    return out


def compare(expected, live):
    """The list of differences, each naming one account and what differs. Empty means every account arrived intact."""
    out = []
    for name in sorted(expected.keys() - live.keys()):
        out.append(f"{name}: not in the new realm")
    for name in sorted(live.keys() - expected.keys()):
        out.append(f"{name}: in the new realm but not in the export")
    for name in sorted(expected.keys() & live.keys()):
        if expected[name] != live[name]:
            out.append(f"{name}: enabled/credentials differ (export {expected[name]}, now {live[name]})")
    return out


def missing_from(expected, live):
    """The live accounts that the export does not hold, by name: an import that overrides the realm would lose each of them."""
    return sorted(live.keys() - expected.keys())


def main(argv):
    if argv[:1] == ["--covered-by"]:
        if len(argv) != 2:
            print(__doc__, file=sys.stderr)
            return 2
        with open(argv[1], encoding="utf-8") as f:
            held = export_users(json.load(f))
        lost = missing_from(held, live_users(sys.stdin.read()))
        for name in lost:
            print(f"LOST: {name} is in the live realm but not in the backup export")
        return 1 if lost else 0
    if len(argv) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    with open(argv[0], encoding="utf-8") as f:
        expected = export_users(json.load(f))
    diffs = compare(expected, live_users(sys.stdin.read()))
    if not expected:
        diffs.append("the export holds no users: was it made with --users realm_file?")
    for d in diffs:
        print("DIFF: " + d)
    print(f"{len(expected)} accounts in the export; {len(diffs)} differences")
    return 1 if diffs else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
