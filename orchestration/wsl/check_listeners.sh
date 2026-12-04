#!/usr/bin/env bash
# Fail if any Airflow process listens on anything but loopback (IWA-120).
#
#   check_listeners.sh PID...
#
# PID are the processes start_airflow.sh started; their children count too (the API
# server's workers, a task's subprocesses). Every TCP or UDP socket one of them listens
# on must be on 127.0.0.1 or [::1]. Anything else, 0.0.0.0 and [::] included, fails.
#
# It also fails when it finds no listener at all, or not the API's own
# 127.0.0.1:$AIRFLOW__API__PORT: a check that passes by examining nothing is worse than
# none. Exit 0 all local; 1 a listener off loopback; 2 usage; 3 the API not found
# (start_airflow.sh waits on 3 while the API starts, and fails on anything else).
set -uo pipefail

[ $# -gt 0 ] || { echo "usage: check_listeners.sh PID..." >&2; exit 2; }
command -v ss >/dev/null || { echo "check_listeners: ss is not installed" >&2; exit 2; }

# the process trees rooted at PID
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
# -H no header; columns: Netid State Recv-Q Send-Q Local Peer Process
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
      [ "$local" = "127.0.0.1:${AIRFLOW__API__PORT:-8080}" ] && api=1 ;;
    *)
      echo "  NOT LOCAL  $netid $local  $process" >&2
      bad=1 ;;
  esac
done < <(ss -H -l -t -u -n -p)

if [ "$bad" = 1 ]; then
  echo "check_listeners: an Airflow process listens beyond loopback" >&2
  exit 1
fi
if [ "$found" = 0 ] || [ "$api" = 0 ]; then
  echo "check_listeners: the API is not listening on 127.0.0.1:${AIRFLOW__API__PORT:-8080}" \
       "($found Airflow listener(s) found); nothing was proved" >&2
  exit 3
fi
echo "check_listeners: $found Airflow listener(s), all on loopback"
