#!/usr/bin/env bash
# Invite one account:
#   ./invite.sh <email> internal <given name> <family name>
#   ./invite.sh <email> <authenticated|partner> <given name> <family name> <decision>
# Registration is off in the realm, so this is the only way an account comes to exist. The audience is a Keycloak group (audience-<value>) that the
# token's `audience` claim reads; there is no `public` account, because a request with no valid token is refused.
#
# An `authenticated` or `partner` account is access for someone outside the internal audience: decisions 0033 and 0027 keep that with the project lead. So for either, the
# fifth argument must name the decision (the kind/decision issue, or the Lead-session record) and is printed with the result, so the Operator's log carries it.
# Without it the script refuses and creates nothing. `internal` needs none.
#
# It refuses an email that already has an account (an account is in exactly one audience group). It signs in to Keycloak as the service account `pgdt-ops`
# (admin_setup.py made it; the bootstrap admin is not used, so deleting that admin breaks nothing). The client secret is read from the file named by KEYCLOAK_OPS_SECRET_FILE
# and goes into the container on standard input, then into kcadm's KC_CLI_CLIENT_SECRET: never an argument, never echoed (nor the one-time password: that goes in as a request body
# on standard input). It prints the one-time password once (the account must change it at first login) and deletes the admin session it cached in the container.
# Run from this directory, with COMPOSE_ENV_FILES set to the stack's two env files (env/<env>.env,<the secrets file>) as release_up.sh sets it, and KEYCLOAK_OPS_SECRET_FILE set.
# For a Keycloak that compose does not run (production on ESI, RUNBOOK "Production on ESI"), set KEYCLOAK_CONTAINER to its container's name instead (pgdt-prd-keycloak).
set -euo pipefail
export MSYS_NO_PATHCONV=1   # Git Bash on Windows would rewrite the /auth in the server URL
usage="usage: invite.sh <email> internal <given name> <family name>  |  invite.sh <email> <authenticated|partner> <given name> <family name> <decision>"
email="${1:?$usage}"; audience="${2:?$usage}"
given="${3:?the invitation names who it is for: give a given name}"; family="${4:?the invitation names who it is for: give a family name}"   # Keycloak 26 requires both
decision="${5:-}"
case "$audience" in internal|authenticated|partner) ;; *) echo "audience must be internal, authenticated or partner" >&2; exit 2;; esac
case "$email" in *@*.*) ;; *) echo "that does not look like an email address" >&2; exit 2;; esac
if [ "$audience" != internal ] && [ -z "$decision" ]; then
  echo "REFUSED: a $audience account is access for someone outside the internal audience, which is the project lead's decision (0033, 0027). Name the decision as the fifth argument (the kind/decision issue or the Lead-session record). Nothing was created." >&2
  exit 3
fi
temp="$(head -c 18 /dev/urandom | base64 | tr '+/' '-_' | tr -d '=')"   # 18 random bytes, URL-safe, 24 characters; no interpreter needed (a runner's bash may not have `python` on its PATH)
# A command in the Keycloak container: `docker exec -i` of KEYCLOAK_CONTAINER when it is set, else this stack's compose service keycloak (no TTY either way;
# standard input is passed, which the sign-in and the request bodies below use).
kx() { if [ -n "${KEYCLOAK_CONTAINER:-}" ]; then docker exec -i "$KEYCLOAK_CONTAINER" "$@"; else docker compose -f compose.yaml exec -T keycloak "$@"; fi; }
kc() { kx /opt/keycloak/bin/kcadm.sh "$@" | tr -d '\r'; }
cleanup() { kx bash -c 'rm -rf ~/.keycloak' >/dev/null 2>&1 || true; }
trap cleanup EXIT
ops_secret_file="${KEYCLOAK_OPS_SECRET_FILE:?set KEYCLOAK_OPS_SECRET_FILE: the path of the service account secret file that admin_setup.py wrote}"
[ -s "$ops_secret_file" ] || { echo "the service account secret file is missing or empty: $ops_secret_file (admin_setup.py writes it; the project lead runs that)" >&2; exit 6; }
# Keycloak answers 503 for a few seconds after it reports healthy (it is still importing the realm): retry the login for up to a minute.
for attempt in $(seq 1 20); do
  # The secret is the file's first line, read from standard input inside the container into KC_CLI_CLIENT_SECRET, which kcadm reads: an argument would show in the container's process list. With a client and no user, kcadm signs in as the client's service account.
  if kx bash -c 'IFS= read -r KC_CLI_CLIENT_SECRET && export KC_CLI_CLIENT_SECRET && /opt/keycloak/bin/kcadm.sh config credentials --server http://localhost:8080/auth --realm master --client pgdt-ops' < "$ops_secret_file" >/dev/null 2>&1; then break; fi
  [ "$attempt" = 20 ] && { echo "Keycloak did not accept the service account login in a minute (is the client there? admin_setup.py creates it)" >&2; exit 5; }
  sleep 3
done
existing="$(kc get users -r pgdt -q "username=$email" -q exact=true --fields id --format csv --noquotes)"
if [ -n "$existing" ]; then echo "REFUSED: $email already has an account; an account is in one audience group, so it is changed in Keycloak by the project lead's decision, not re-invited. Nothing was created." >&2; exit 4; fi
kc create users -r pgdt -s "username=$email" -s "email=$email" -s "firstName=$given" -s "lastName=$family" -s emailVerified=true -s enabled=true -s 'requiredActions=["UPDATE_PASSWORD"]' >/dev/null
uid="$(kc get users -r pgdt -q "username=$email" --fields id --format csv --noquotes)"
# The one-time password goes in on standard input as the request body, not as an argument (its characters are URL-safe, so the JSON needs no escaping).
printf '{"type":"password","value":"%s","temporary":true}' "$temp" | kc update "users/$uid/reset-password" -r pgdt -f - -n
gid="$(kc get groups -r pgdt -q "search=audience-$audience" --fields id --format csv --noquotes)"
kc update "users/$uid/groups/$gid" -r pgdt -s realm=pgdt -s userId="$uid" -s groupId="$gid" -n
echo "invited $email, audience $audience${decision:+, decision: $decision}; one-time password (shown once): $temp"
