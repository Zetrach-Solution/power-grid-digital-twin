#!/usr/bin/env bash
# Is the MLflow tracking server running, and is its listener on loopback? (IWA-147)
#
#   wsl -d Ubuntu-24.04 --cd ~ -- bash ~/pgdt/repo/orchestration/wsl/status_mlflow.sh
#
# Exit 0 running with the listener local, or cleanly not running; 1 anything else: a
# listener off loopback, or an MLflow process left without start_mlflow.sh.
#
# --require-running: "cleanly not running" is exit 4 instead of 0, so that a caller that
# starts it when the status fails (the autostart task) never mistakes "not running" for
# "fine" (2026-10-17: the task's `status || start` never started anything after a WSL
# shutdown, because this script answered 0 for "not running"). With the flag, 0 means it is
# running and its listener check passed, nothing else. The listener check's own codes
# (1 beyond loopback, 3 nothing proved) pass through unchanged.
set -euo pipefail

require_running=0
[ "${1:-}" = "--require-running" ] && require_running=1

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
. "$here/mlflow_env.sh"
pidfile="$MLFLOW_HOME/start_mlflow.pid"

pid=""
if [ -f "$pidfile" ] && tr '\0' ' ' < "/proc/$(cat "$pidfile")/cmdline" 2>/dev/null | grep -q start_mlflow.sh; then
  pid="$(cat "$pidfile")"
fi

if [ -z "$pid" ]; then
  strays="$(pgrep -u "$(id -u)" -f "mlflow server" || true)"
  if [ -n "$strays" ]; then
    echo "start_mlflow.sh is not running, but these MLflow processes are:" >&2
    ps -o pid=,args= -p "$(echo "$strays" | paste -sd,)" >&2
    echo "stop them by hand: kill -INT <pid>" >&2
    exit 1
  fi
  echo "MLflow is not running"
  exit $(( require_running ? 4 : 0 ))
fi

echo "MLflow is running: start_mlflow.sh pid $pid"
ps -o pid=,etime=,args= --ppid "$pid" | grep -v ' sleep ' || true
bash "$here/check_mlflow_listener.sh" "$pid"
