#!/usr/bin/env bash
# Stop the Airflow that start_airflow.sh started, from any window (IWA-120).
#
#   wsl -d Ubuntu-24.04 --cd ~ -- bash ~/pgdt/repo/orchestration/wsl/stop_airflow.sh
#
# It sends TERM to start_airflow.sh, which stops its four components and waits for them,
# exactly as Ctrl+C in its own window does. Nothing restarts. Exit 0 stopped or not
# running, 1 still running after a minute.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
. "$here/airflow_env.sh"
pidfile="$AIRFLOW_HOME/start_airflow.pid"

if [ ! -f "$pidfile" ]; then
  echo "Airflow is not running (no $pidfile)"
  exit 0
fi
pid="$(cat "$pidfile")"
# The pid must still be start_airflow.sh, not a later process that reused the number.
if ! tr '\0' ' ' < "/proc/$pid/cmdline" 2>/dev/null | grep -q start_airflow.sh; then
  echo "Airflow is not running (pid $pid is gone or is another program); removing the stale $pidfile"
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
echo "start_airflow.sh (pid $pid) is still running after 60 s; see $AIRFLOW_HOME/logs/components" >&2
exit 1
