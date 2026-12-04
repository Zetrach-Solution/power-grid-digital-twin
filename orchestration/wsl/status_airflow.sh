#!/usr/bin/env bash
# Is Airflow running, and is every one of its listeners on loopback? (IWA-120)
#
#   wsl -d Ubuntu-24.04 --cd ~ -- bash ~/pgdt/repo/orchestration/wsl/status_airflow.sh
#
# Exit 0 running with every listener local, or cleanly not running; 1 anything else: a
# listener off loopback, or Airflow processes left without start_airflow.sh.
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
. "$here/airflow_env.sh"
pidfile="$AIRFLOW_HOME/start_airflow.pid"

pid=""
if [ -f "$pidfile" ] && tr '\0' ' ' < "/proc/$(cat "$pidfile")/cmdline" 2>/dev/null | grep -q start_airflow.sh; then
  pid="$(cat "$pidfile")"
fi

if [ -z "$pid" ]; then
  strays="$(pgrep -u "$(id -u)" -f "$AIRFLOW_HOME/venv/bin/airflow" || true)"
  if [ -n "$strays" ]; then
    echo "start_airflow.sh is not running, but these Airflow processes are:" >&2
    ps -o pid=,args= -p "$(echo "$strays" | paste -sd,)" >&2
    echo "stop them by hand: kill -INT <pid>" >&2
    exit 1
  fi
  echo "Airflow is not running"
  exit $(( require_running ? 4 : 0 ))
fi

echo "Airflow is running: start_airflow.sh pid $pid"
ps -o pid=,etime=,args= --ppid "$pid" | grep -v ' sleep ' || true
bash "$here/check_listeners.sh" "$pid"
