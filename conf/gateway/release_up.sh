#!/usr/bin/env bash
# The one way a release stack is started, stopped and looked at (Zetrach-Solution/power-grid-dt-history#1649): ./release_up.sh <staging|members|drill|lan> <command>
#   up                          checks the env files (env_check.py), creates the two external volumes once, then `compose up -d --wait`
#   down | ps | logs            stop (never -v: the volumes are external and stay), list, tail
#   users-export <folder>       export the pgdt realm WITH its users (password hashes included) into <folder>/pgdt-realm.json
#   users-import <folder> [<backup export>]   import that file into this stack's Keycloak database, then start Keycloak. A realm that already holds accounts is
#                               replaced by the import, so it is refused unless the named backup export (taken first, outside the repository) holds every one of them
#   users-verify <export file>  compare every account in the export with the database, user by user (names only, never a credential)
#   rotate-keycloak-db          set Keycloak's database role to the KEYCLOAK_DB_PASSWORD now in the secrets file, then recreate what uses it
#
# A stack is two env files: the committed identity file env/<env>.env (project, volumes, ports: it differs from every other environment in every value; `drill` is for dry runs and the fresh-host check and is never served to anyone) and the
# operator's secrets file $PGDT_ENV_DIR/<env>.secrets.env, outside the repository (passwords, DSNs, origin, TLS). The password hashes of an export are as secret as
# a password: the folder must be outside the repository and the bundle, and the file is made owner-only. This script reads no secret out loud: a value is never an
# argument that `ps` would show, and never printed.
# Run it from any directory. It changes a stack only when asked; nothing here runs by itself.
set -euo pipefail
export MSYS_NO_PATHCONV=1
cd "$(dirname "$0")"
usage="usage: release_up.sh <staging|members|drill|lan> up|down|ps|logs|users-export <folder>|users-import <folder> [<backup export>]|users-verify <export file>|rotate-keycloak-db"
env="${1:?$usage}"; cmd="${2:?$usage}"
case "$env" in staging|members|drill|lan) ;; *) echo "$usage" >&2; exit 2 ;; esac
dir="${PGDT_ENV_DIR:?set PGDT_ENV_DIR to the folder of secrets files, outside the repository}"
secrets="$dir/$env.secrets.env"
[ -f "$secrets" ] || { echo "REFUSED: $secrets does not exist (made from env.template, owner-only, outside the repository)" >&2; exit 2; }
check=(python env_check.py "$env" "env/$env.env" "$secrets")
for other in staging members drill lan; do [ "$other" != "$env" ] && [ -f "$dir/$other.secrets.env" ] && check+=("$dir/$other.secrets.env"); done || true
"${check[@]}"
native() { if command -v cygpath >/dev/null 2>&1; then cygpath -m "$1"; else printf '%s' "$1"; fi; }
export COMPOSE_ENV_FILES="env/$env.env,$(native "$secrets")"
# An identity may name its own compose file (GATEWAY_COMPOSE_FILE): lan and staging run the proxy, the API and Keycloak's own store (compose.lan.yaml), with no
# publication database of their own; the others run compose.yaml.
compose="$({ grep -h "^GATEWAY_COMPOSE_FILE=" "env/$env.env" || true; } | tail -1 | cut -d= -f2)"; compose="${compose:-compose.yaml}"
dc() { docker compose -f "$compose" "$@"; }
ident() { { grep -h "^$1=" "env/$env.env" || true; } | tail -1 | cut -d= -f2; }
export_name=pgdt-realm.json                  # kc.sh export --dir writes <realm>-realm.json
kc=(/opt/keycloak/bin/kc.sh)
# A one-off Keycloak container beside the running stack, with the export folder mounted: kc.sh export/import run against the stack's own database.
kc_run() { local folder; folder="$(native "$1")"; shift; dc run --rm --no-deps -T -v "$folder:/export" --entrypoint "${kc[0]}" keycloak "$@"; }
ACCOUNTS_SQL="select u.username, u.enabled, count(c.id) from user_entity u join realm r on r.id = u.realm_id left join credential c on c.user_id = u.id where r.name = 'pgdt' group by u.username, u.enabled"
need_outside() { python env_check.py --outside-repo "$1"; [ -d "$1" ] || { echo "REFUSED: $1 is not a folder" >&2; exit 2; }; }

case "$cmd" in
  up)
    for v in KEYCLOAK_VOLUME PUB_DB_VOLUME; do name="$(ident $v)"; [ -n "$name" ] || continue; docker volume inspect "$name" >/dev/null 2>&1 || docker volume create "$name" >/dev/null; done
    dc up -d --wait ;;
  down) dc down ;;                                   # never -v
  ps)   dc ps ;;
  logs) dc logs --tail 100 ;;
  users-export)
    f="${3:?$usage}"; need_outside "$f"
    dc up -d --wait keycloak-db
    kc_run "$f" export --realm pgdt --users realm_file --dir /export
    chmod 600 "$f/$export_name" 2>/dev/null || true
    echo "exported to $f/$export_name (password hashes inside: keep it with the secrets, never in the repository or a bundle)" ;;
  users-import)
    f="${3:?$usage}"; need_outside "$f"
    [ -f "$f/$export_name" ] || { echo "REFUSED: $f/$export_name does not exist" >&2; exit 2; }
    dc up -d --wait keycloak-db
    dc up -d --wait keycloak                          # a database that has never been started is not migrated yet: the import refuses it. Healthy means the realm is served
    # The import replaces the realm's accounts. A realm that already holds some is not an empty target: refuse, unless a backup export taken first holds every one of them.
    held="$(dc exec -T keycloak-db psql -U keycloak -d keycloak -At -F'|' -c "$ACCOUNTS_SQL")"
    if [ -n "$held" ]; then
      backup="${4:-}"
      [ -n "$backup" ] && [ -f "$backup" ] || { echo "REFUSED: the pgdt realm in this stack already holds accounts and the import would replace them. Take an export first (users-export), then give it as the last argument." >&2; exit 3; }
      need_outside "$(dirname "$backup")"
      printf '%s\n' "$held" | python keycloak_users.py --covered-by "$backup" >&2 || { echo "REFUSED: the backup export does not hold every account of the live realm. Nothing was changed." >&2; exit 3; }
    fi
    dc stop keycloak                                  # the import replaces the realm: nothing may be using it
    kc_run "$f" import --file "/export/$export_name" --override true
    dc up -d --wait keycloak
    echo "imported; now: release_up.sh $env users-verify $f/$export_name" ;;
  users-verify)
    f="${3:?$usage}"
    dc exec -T keycloak-db psql -U keycloak -d keycloak -At -F'|' -c "$ACCOUNTS_SQL" | python keycloak_users.py "$f" ;;
  rotate-keycloak-db)
    # Inside the database container the role connects over the local socket, so the old password is not needed. The new one goes in on standard input, base64-encoded inside
    # SQL that the server quotes itself (env_check.py --rotate-sql): never an argument, never quoted by a shell or by hand, so any character in it is safe.
    python env_check.py --rotate-sql "$secrets" | dc exec -T keycloak-db psql -U keycloak -d keycloak -v ON_ERROR_STOP=1 >/dev/null
    dc up -d --wait
    echo "rotated. Check the sign-in page, and on the first real rotation check that the old password is refused (a connection from another container, not the database container: its local socket trusts the role)." ;;
  *) echo "$usage" >&2; exit 2 ;;
esac
