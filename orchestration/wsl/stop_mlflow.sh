#!/usr/bin/env bash
# Stop the MLflow tracking server that start_mlflow.sh started, from any window
# (IWA-147). Sends TERM to start_mlflow.sh, which stops the server and waits for it,
# exactly as Ctrl+C in its own window does. Nothing restarts. Exit 0 stopped or not
# running, 1 still running after a minute.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
. "$here/mlflow_env.sh"
pidfile="$MLFLOW_HOME/start_mlflow.pid"

if [ ! -f "$pidfile" ]; then
  echo "MLflow is not running (no $pidfile)"
  exit 0
fi
pid="$(cat "$pidfile")"
# The pid must still be start_mlflow.sh, not a later process that reused the number.
if ! tr '\0' ' ' < "/proc/$pid/cmdline" 2>/dev/null | grep -q start_mlflow.sh; then
  echo "MLflow is not running (pid $pid is gone or is another program); removing the stale $pidfile"
  rm -f "$pidfile"
  exit 0
fi

kill -TERM "$pid"
for _ in $(seq 1 60); do
  if ! kill -0 "$pid" 2>/dev/null; then
    echo "stopped"
    exit 0
  fi
  sleep 1
done
echo "MLflow (pid $pid) is still running after 60 s; see $MLFLOW_HOME/logs" >&2
exit 1
