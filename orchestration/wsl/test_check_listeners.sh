#!/usr/bin/env bash
# The listener check's self-test: it must bite (IWA-120). Run it in Ubuntu:
#
#   wsl -d Ubuntu-24.04 --cd ~ -- bash ~/pgdt/repo/orchestration/wsl/test_check_listeners.sh
#
# It plants listeners with python3 and runs check_listeners.sh on each:
#   0.0.0.0 over TCP, [::] over TCP, 0.0.0.0 over UDP   exit 1 (beyond loopback)
#   0.0.0.0 over TCP beside a loopback API              exit 1
#   loopback only, and no API                           exit 3 (nothing proved)
#   a loopback API alone                                exit 0 (the control)
# A planted listener that fails to bind counts as a failure, not a pass.
#
# The stand-in API is on 127.0.0.1:18080 and the planted listeners on 18793-18798, so it
# does not touch a running Airflow. Exit 0 when every case gives the expected status.
# CI runs on Windows, so this runs by hand: in the runbook's done-check, and in the Linux
# parity run.
set -uo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export AIRFLOW__API__PORT=18080
command -v python3 >/dev/null || { echo "python3 is needed" >&2; exit 2; }

planted=()
cleanup() { kill "${planted[@]}" 2>/dev/null || true; }
trap cleanup EXIT

# plant FAMILY(4|6) TYPE(tcp|udp) HOST PORT: start a listener, print its pid
plant() {
  python3 - "$@" > /dev/null 2>&1 <<'PY' &
import socket, sys, time
fam = {"4": socket.AF_INET, "6": socket.AF_INET6}[sys.argv[1]]
typ = {"tcp": socket.SOCK_STREAM, "udp": socket.SOCK_DGRAM}[sys.argv[2]]
s = socket.socket(fam, typ)
if fam == socket.AF_INET6:
    s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
s.bind((sys.argv[3], int(sys.argv[4])))
if typ == socket.SOCK_STREAM:
    s.listen()
time.sleep(120)
PY
  echo "$!"
}

# up PID: wait until the planted process holds its socket (5 s at most)
up() {
  for _ in $(seq 1 50); do
    if ss -H -l -t -u -n -p | grep -q "pid=$1,"; then return 0; fi
    sleep 0.1
  done
  return 1
}

fails=0
# expect STATUS LABEL PID...
expect() {
  local want="$1" label="$2"; shift 2
  local p
  for p in "$@"; do
    if ! up "$p"; then
      echo "  FAILED  $label: the planted listener (pid $p) never bound"
      fails=$((fails + 1)); return
    fi
  done
  local out rc=0
  out="$(bash "$here/check_listeners.sh" "$@" 2>&1)" || rc=$?
  if [ "$rc" = "$want" ]; then
    echo "  bites   $label: exit $rc"
  else
    echo "  FAILED  $label: exit $rc, expected $want"
    echo "$out" | sed 's/^/          /'
    fails=$((fails + 1))
  fi
}

echo "check_listeners.sh self-test"
p=$(plant 4 tcp 0.0.0.0 18793); planted+=("$p"); expect 1 "0.0.0.0 over TCP" "$p"
p=$(plant 6 tcp :: 18794);      planted+=("$p"); expect 1 "[::] over TCP" "$p"
p=$(plant 4 udp 0.0.0.0 18795); planted+=("$p"); expect 1 "0.0.0.0 over UDP" "$p"
api=$(plant 4 tcp 127.0.0.1 18080); planted+=("$api")
p=$(plant 4 tcp 0.0.0.0 18796); planted+=("$p"); expect 1 "0.0.0.0 over TCP beside a loopback API" "$api" "$p"
p=$(plant 4 tcp 127.0.0.1 18797); planted+=("$p"); expect 3 "loopback only, no API" "$p"
expect 0 "a loopback API alone (the control)" "$api"

if [ "$fails" = 0 ]; then
  echo "check_listeners bites: 6 of 6 cases as expected"
  exit 0
fi
echo "check_listeners self-test: $fails case(s) wrong; the listener check cannot be trusted" >&2
exit 1
