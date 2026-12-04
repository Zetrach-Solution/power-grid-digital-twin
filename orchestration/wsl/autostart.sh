#!/usr/bin/env bash
# What the PGDT_StartOrchestration task runs inside Ubuntu: start Airflow and MLflow when they are not running, then wait
# until both are running and healthy, and say so. The decision is made here, in one place, so that it can be tested
# (tests/unit/test_autostart.py); the Windows script only calls it and logs its lines.
#
#   bash ~/pgdt/repo/orchestration/wsl/autostart.sh
#
# For each component the status script runs with --require-running, and its exit code decides:
#   0  running and healthy       leave it alone
#   4  cleanly not running       start it, detached (it survives this call ending)
#   anything else                running but not healthy yet (3, nothing proved: the server is still starting),
#                                or stray processes / a listener beyond loopback (1): do NOT start a second copy,
#                                say so, and let the wait decide
# 2026-10-17: the old line was `status || start`, and the status script answered 0 for "cleanly not running", so after a
# WSL shutdown nothing was ever started; the wait then judged the result by matching the words "not running" in the
# status text, so a failing status that said something else counted as running. Both now go by the exit code only.
#
# Once the runtime is the service account's (RUNBOOK, "The service account pgdt"), systemd starts Airflow and MLflow as the system units
# pgdt-airflow.service and pgdt-mlflow.service when the distribution starts, and this call does no more than start the distribution: for
# a component whose system unit is enabled it starts no personal copy beside it (that copy would find the port taken), and the wait judges
# it by `systemctl is-active` (0 active, 3 not yet).
#
# Exit 0 when both are running and healthy within the wait, 2 when not. Overrides for the tests: PGDT_WSL_DIR (the folder of
# the status and start scripts), PGDT_WAIT_SECONDS (default 300), PGDT_POLL_SECONDS (default 10) and PGDT_SYSTEMCTL (default systemctl).
set -uo pipefail

dir="${PGDT_WSL_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}"
wait_s="${PGDT_WAIT_SECONDS:-300}"
poll_s="${PGDT_POLL_SECONDS:-10}"
systemctl="${PGDT_SYSTEMCTL:-systemctl}"
out_dir="${PGDT_AUTOSTART_OUT:-$HOME/pgdt/autostart}"
mkdir -p "$out_dir"

status_code() {   # status_code <status script>: its exit code with --require-running
  local rc=0
  bash "$dir/$1" --require-running > /dev/null 2>&1 || rc=$?
  echo "$rc"
}

system_unit() {   # system_unit <unit>: true when that systemd system unit is enabled
  command -v "$systemctl" > /dev/null 2>&1 && "$systemctl" is-enabled --quiet "$1" > /dev/null 2>&1
}

state() {         # state <unit> <status script>: 0 running and healthy; for an enabled system unit, 0 active and 3 not yet
  if system_unit "$1"; then
    if "$systemctl" is-active --quiet "$1" > /dev/null 2>&1; then echo 0; else echo 3; fi
  else
    status_code "$2"
  fi
}

detach() {        # run a start script detached; setsid when there is one
  if command -v setsid > /dev/null 2>&1; then
    (setsid nohup bash "$1" > "$2" 2>&1 < /dev/null &)
  else
    (nohup bash "$1" > "$2" 2>&1 < /dev/null &)
  fi
}

ensure() {        # ensure <name> <system unit> <status script> <start script> <out file>
  local rc
  if system_unit "$2"; then
    echo "$1: the service account's system unit $2 is enabled; systemd runs it, and no personal copy is started"
    return
  fi
  rc="$(status_code "$3")"
  case "$rc" in
    0) echo "$1: already running and healthy" ;;
    4) echo "$1: not running, starting it"; detach "$dir/$4" "$out_dir/$5" ;;
    *) echo "$1: status exit $rc (running but not healthy yet, or stray processes); not starting a second copy" ;;
  esac
}

ensure Airflow pgdt-airflow.service status_airflow.sh start_airflow.sh airflow.out
ensure MLflow pgdt-mlflow.service status_mlflow.sh start_mlflow.sh mlflow.out

deadline=$(( SECONDS + wait_s ))
while :; do
  a="$(state pgdt-airflow.service status_airflow.sh)"
  m="$(state pgdt-mlflow.service status_mlflow.sh)"
  if [ "$a" = 0 ] && [ "$m" = 0 ]; then
    echo "ok: Airflow and MLflow are running and healthy"
    exit 0
  fi
  if [ "$SECONDS" -ge "$deadline" ]; then
    echo "not both running and healthy after ${wait_s} s: Airflow status exit $a, MLflow status exit $m"
    exit 2
  fi
  sleep "$poll_s"
done
