#!/usr/bin/env bash
# The runner pool's container start (RUNBOOK.md, "Runner pool on ESI"): the entrypoint of the `runner` stage of .devcontainer/Dockerfile,
# run as `dev`, never root. orchestration/runners/scaler.py starts one container per queued job with a just-in-time configuration in
# ACTIONS_RUNNER_INPUT_JITCONFIG; nothing here prints it.
#
#   1. The egress allowlist, as root through the one sudo rule `dev` has: the same script as the agent sandbox's. The runner image holds
#      /etc/pgdt/egress-profile, so the script also allows the names GitHub publishes for a self-hosted runner, and it reads GitHub's
#      meta from the scaler's copy, mounted read-only at /etc/pgdt/github-meta.json, instead of asking api.github.com. sudo resets the
#      environment, so the configuration never reaches root's script. If the allowlist fails, the container exits before any job runs.
#   2. A database runner only (label esi-db: the scaler mounts the read-only role's files at /etc/pgdt/ci-ro, read-only): the password file
#      copied to dev's home with mode 0600, since libpq ignores a password file that group or others may read and the mounted copy is
#      0644 (the account that wrote it is root here, not dev), and PGPASSFILE naming the copy. Its content is never printed. The DSN file
#      stays where it is: PGDT_CI_RO_DSN_FILE, set by the scaler, names it for dt/db. The migration runner (label esi-migrate: the
#      migration role's files at /etc/pgdt/migrator, read-only) gets its password file the same way; Flyway's PostgreSQL driver reads
#      PGPASSFILE too, and PGDT_MIGRATOR_DSN_FILE and PGDT_PUB_MIGRATOR_DSN_FILE, set by the scaler, name the DSN files for
#      db/flyway/migrate.py. The scaler never mounts both folders into one container.
#   3. The runner, in the foreground: it reads the configuration from that variable (as Actions Runner Controller passes it), registers
#      as the one runner the configuration names, takes one job and exits. The container ends with it, and `docker run --rm` removes it.
set -euo pipefail

[ "$(id -u)" != 0 ] || { echo "runner-entrypoint: refusing to run as root" >&2; exit 2; }
[ -n "${ACTIONS_RUNNER_INPUT_JITCONFIG:-}" ] || { echo "runner-entrypoint: ACTIONS_RUNNER_INPUT_JITCONFIG is empty: start this image through the scaler" >&2; exit 2; }

sudo -n /usr/local/bin/egress-allowlist.sh

if [ -d /etc/pgdt/ci-ro ]; then
  install -m 0600 /etc/pgdt/ci-ro/pgpass "$HOME/.pgpass"
  export PGPASSFILE="$HOME/.pgpass"
elif [ -d /etc/pgdt/migrator ]; then
  install -m 0600 /etc/pgdt/migrator/pgpass "$HOME/.pgpass"
  export PGPASSFILE="$HOME/.pgpass"
fi

cd /opt/actions-runner
exec ./run.sh
