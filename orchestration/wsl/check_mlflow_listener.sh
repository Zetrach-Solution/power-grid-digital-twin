#!/usr/bin/env bash
# Fail if the MLflow tracking server listens on anything but loopback (IWA-147).
#
#   check_mlflow_listener.sh PID...
#
# PID are the processes start_mlflow.sh started; their children count too (the
# uvicorn workers, the huey job consumers). Every TCP or UDP socket one of them
# listens on must be on 127.0.0.1 or [::1]. Anything else, 0.0.0.0 and [::] included,
# fails. Same shape as orchestration/wsl/check_listeners.sh (Airflow's), kept separate
# rather than parameterizing that one: it is Airflow-specific by name and by docstring,
# and two independent, small, readable checks are safer to keep correct than one
# generalized on the fly under time pressure.
#
# It also fails when it finds no listener at all, or not the server's own
# 127.0.0.1:$MLFLOW_PORT: a check that passes by examining nothing is worse than none.
# Exit 0 all local; 1 a listener off loopback; 2 usage; 3 the server not found yet
# (start_mlflow.sh waits on 3 while it starts, and fails on anything else).
set -uo pipefail

[ $# -gt 0 ] || { echo "usage: check_mlflow_listener.sh PID..." >&2; exit 2; }
command -v ss >/dev/null || { echo "check_mlflow_listener: ss is not installed" >&2; exit 2; }

declare -A tree=()
for p in "$@"; do tree[$p]=1; done
grown=1
while [ "$grown" = 1 ]; do
  grown=0
  while read -r pid ppid; do
    if [ -n "${tree[$ppid]:-}" ] && [ -z "${tree[$pid]:-}" ]; then tree[$pid]=1; grown=1; fi
  done < <(ps -e -o pid=,ppid=)
done

bad=0
found=0
api=0
while read -r netid state recvq sendq local peer process; do
  mine=0
  for p in $(grep -o 'pid=[0-9]*' <<<"$process" | cut -d= -f2); do
    [ -n "${tree[$p]:-}" ] && mine=1
  done
  [ "$mine" = 1 ] || continue
  found=$((found + 1))
  case "$local" in
    127.0.0.1:*|"[::1]:"*)
      echo "  local      $netid $local"
      [ "$local" = "127.0.0.1:${MLFLOW_PORT:-5500}" ] && api=1 ;;
    *)
      echo "  NOT LOCAL  $netid $local  $process" >&2
      bad=1 ;;
  esac
done < <(ss -H -l -t -u -n -p)

if [ "$bad" = 1 ]; then
  echo "check_mlflow_listener: MLflow listens beyond loopback" >&2
  exit 1
fi
if [ "$found" = 0 ] || [ "$api" = 0 ]; then
  echo "check_mlflow_listener: the server is not listening on 127.0.0.1:${MLFLOW_PORT:-5500}" \
       "($found listener(s) found); nothing was proved" >&2
  exit 3
fi
echo "check_mlflow_listener: $found listener(s), all on loopback"
