#!/usr/bin/env bash
# The one shared initial test account of the IIS-network demo origin (the project lead's decision, Lead session, 2026-11-02, about 15:00 JST: a login page stays on
# this origin; one shared account for the professor, the project lead and the agents' tests; its name and password may be known inside IIS; it is replaced by proper
# user management before any public launch).
#   ./shared_account.sh            creates the user `powergrid` (override the name with ACCOUNT_USER, for a dry run): no email, audience "authenticated" (the member view),
#                                  a permanent password (no change at first login). Asks twice for the password at a hidden prompt.
# The password is read from the terminal only: never an argument, never echoed, never logged, never written to a file. The realm's policy stays as in prod: length(12) and
# notUsername, so the password has at least 12 characters and is not the user name. A shorter one would mean relaxing the policy on this instance at runtime, never
# in realm-pgdt.json.
# The project lead chose length(8) and notUsername for this origin (Lead session, 2026-11-02; the production policy is decided before the move to AWS), so the script sets exactly
# that on this instance's realm at runtime, before it sets the password. The realm file stays as in prod.
# It also sets, on this instance's realm only, a temporary brute-force lockout: 5 failures lock the account, for a wait that starts at 1 minute and is at most 5 minutes.
# The lockout is never permanent, so one person's typos stop the shared account for a few minutes at most.
# Run from this directory, with the same host environment compose.yaml was started with (PGDT_state/control_plane/lan_demo/shared_account.sh does that).
set -euo pipefail
export MSYS_NO_PATHCONV=1   # Git Bash on Windows would rewrite the /auth in the server URL
user="${ACCOUNT_USER:-powergrid}"
decision="project lead, Lead session 2026-11-02 about 15:00 JST: shared initial test account on the IIS-network demo origin; name and password may be known inside IIS; replaced before any public launch"
dc() { docker compose -f compose.yaml "$@"; }
kc() { dc exec -T keycloak /opt/keycloak/bin/kcadm.sh "$@" | tr -d '\r'; }
cleanup() { dc exec -T keycloak bash -c 'rm -rf ~/.keycloak' >/dev/null 2>&1 || true; unset pw pw2 body; }
trap cleanup EXIT

read -rsp "Password for '$user' (at least 8 characters, not the user name): " pw; echo
read -rsp "Again: " pw2; echo
[ "$pw" = "$pw2" ] || { echo "The two entries differ. Nothing was created." >&2; exit 2; }
[ "${#pw}" -ge 8 ] || { echo "Fewer than 8 characters: the realm's policy would refuse it. Nothing was created." >&2; exit 2; }
[ "$pw" != "$user" ] || { echo "The password may not be the user name. Nothing was created." >&2; exit 2; }

for attempt in $(seq 1 20); do
  if dc exec -T keycloak bash -c 'KC_CLI_PASSWORD="$KC_BOOTSTRAP_ADMIN_PASSWORD" /opt/keycloak/bin/kcadm.sh config credentials --server http://localhost:8080/auth --realm master --user "$KC_BOOTSTRAP_ADMIN_USERNAME"' >/dev/null 2>&1; then break; fi
  [ "$attempt" = 20 ] && { echo "Keycloak did not accept the admin login in a minute" >&2; exit 5; }
  sleep 3
done
existing="$(kc get users -r pgdt -q "username=$user" -q exact=true --fields id --format csv --noquotes)"
if [ -n "$existing" ]; then echo "REFUSED: '$user' already exists. Nothing was created." >&2; exit 4; fi

# Keycloak 26's user profile asks for an email, a first and a last name at sign-in when they are missing (and then forces an Update Account page, so the account could not sign in).
# The account has no real address, so the email is a placeholder on the reserved .invalid domain: nothing can be sent to it.
# The password policy of this instance (runtime only).
kc update realms/pgdt -s 'passwordPolicy=length(8) and notUsername' -n
kc create users -r pgdt -s "username=$user" -s firstName=Shared -s lastName=Account -s email="$user@account.invalid" -s enabled=true -s emailVerified=false -s 'requiredActions=[]' >/dev/null
uid="$(kc get users -r pgdt -q "username=$user" --fields id --format csv --noquotes)"
# The password goes in as a request body on standard input (not as an argument, which would show in the container's process list). Backslash and double quote are escaped for JSON.
body="$(printf '%s' "$pw" | sed -e 's/\\/\\\\/g' -e 's/"/\\"/g')"
printf '{"type":"password","value":"%s","temporary":false}' "$body" | kc update "users/$uid/reset-password" -r pgdt -f - -n
gid="$(kc get groups -r pgdt -q "search=audience-authenticated" --fields id --format csv --noquotes)"
kc update "users/$uid/groups/$gid" -r pgdt -s realm=pgdt -s userId="$uid" -s groupId="$gid" -n

# Temporary lockout only, on this realm instance (the realm file stays as in prod).
kc update realms/pgdt -s bruteForceProtected=true -s permanentLockout=false -s failureFactor=5 -s waitIncrementSeconds=60 -s maxFailureWaitSeconds=300 -n
echo "created '$user', audience authenticated, permanent password; brute force: temporary lockout only (5 failures, 1 to 5 minutes). Decision: $decision"
