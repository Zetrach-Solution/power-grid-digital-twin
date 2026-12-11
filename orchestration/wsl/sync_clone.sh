#!/usr/bin/env bash
# Keep the Linux clone (~/pgdt/repo) in step with main, so the DAGs never run stale code (IWA-120).
#
# The clone's `origin` is the Windows checkout, whose main follows GitHub's (the gate and the lead
# pull it); this brings the clone to that main. On git it only ever fast-forwards, and it never overwrites a file;
# it replaces a stale environment, rebuilt from its lock (below). A fast-forward across a change that untracks a file
# deletes that file from disk, so after each one it puts the private data root back from git history or the private
# store (governance/data_manifest.py --restore-private, which never overwrites a present file):
#   0  already at origin/main, or fast-forwarded to it
#   3  refused: the clone is not on `main` (nor pinned, below), or has tracked changes
#   4  refused: `git fetch` failed
#   5  refused: the clone has commits origin/main does not (not a fast-forward)
#   6  an environment is not the one its lock describes, and rebuilding it failed
#   7  fast-forwarded, but the private data root is not whole (the restore names each file and both hashes).
# The environments are judged on EVERY run, not only the run that fast-forwarded across a lock change: the project's
# .venv against requirements_lock.txt, and dbt's own dbt/.venv against dbt/uv.lock (contract C43 parses with it).
# Each one's record, .lock_sha256 (written by install_linux_env.sh after a full, successful build), must equal sha256
# of its lock file in the clone. A missing record, or a missing environment, counts as a mismatch; the check reads
# two small files and reaches no network. On a mismatch this script rebuilds the environments from the locks itself,
# with `install_linux_env.sh --env` of the clone (uv from PyPI, pinned versions with hashes; nothing from GitHub, no
# sudo), and says so. It runs under the clone's lock
# (orchestration/pgdt_pins.py, SYNC_LOCK), so two DAGs never rebuild at once. A failed rebuild leaves no record,
# so the task fails with exit 6, nothing runs against a half-built environment, and the next run tries again.
# A clone of an ESI account is pinned to a release tag, not on main: governance/host_tasks.py checkout --target clone detaches it and
# records the move in ~/pgdt/logs/clone_checkout.jsonl (PGDT_CLONE_RECORD, for the tests). Detached at the commit of the newest
# successful line, it is pinned: nothing is fetched or moved, the environments are checked and rebuilt as above, and it says
# "[sync] pinned at <tag> (<commit>)" and exits 0. Detached anywhere else it is refused (3), as a clone on another branch is.
# The checkout is found from this file's location, or PGDT_REPO.
set -u
REPO="${PGDT_REPO:-$(cd "$(dirname "$0")/../.." && pwd)}"
cd "$REPO" || { echo "[sync] cannot enter $REPO"; exit 3; }
branch=$(git rev-parse --abbrev-ref HEAD)
pinned=""
if [ "$branch" = "HEAD" ]; then       # detached: pinned only when it is at the commit of the newest successful record line
  record="${PGDT_CLONE_RECORD:-$HOME/pgdt/logs/clone_checkout.jsonl}"
  last=$(python3 -c '
import json, sys
last = None
for line in open(sys.argv[1], encoding="utf-8"):
    try:
        r = json.loads(line)
    except ValueError:
        continue
    if r.get("outcome") == "moved":
        last = r
if last:
    print(last["to"], last.get("tag") or "no tag")
' "$record" 2>/dev/null) || last=""
  if [ -n "$last" ] && [ "${last%% *}" = "$(git rev-parse HEAD)" ]; then pinned="${last#* }"; fi
fi
if [ "$branch" != "main" ] && [ -z "$pinned" ]; then
  echo "[sync] $REPO is on '$branch', not main: refusing"
  if [ "$branch" = "HEAD" ]; then      # detached but not pinned: say where it is and how a release tag becomes the clone's pin
    at=$(git tag --points-at HEAD | tr '\n' ' ')
    echo "[sync] detached at $(git rev-parse --short HEAD)${at:+ (tag ${at% })}, which is not where the newest successful line of $record put it;"
    echo "[sync] pin it with: python -I governance/host_tasks.py checkout --target clone --role <role> --to <tag> (RUNBOOK, \"The clone of an ESI account\")"
  fi
  exit 3
fi
if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
  echo "[sync] $REPO has tracked changes: refusing"; git status --short --untracked-files=no | head -10; exit 3
fi
ENVS="requirements_lock.txt:.venv dbt/uv.lock:dbt/.venv"     # each lock file and the environment built from it
stale() {         # says which environment is not built from its lock; true when one is not
  local pair lock venv want have found=1
  for pair in $ENVS; do
    lock=${pair%%:*}; venv=${pair#*:}
    want=$(sha256sum "$lock" 2>/dev/null | cut -d' ' -f1)
    have=$(cat "$venv/.lock_sha256" 2>/dev/null || true)
    if [ -z "$want" ] || [ "$want" != "$have" ]; then
      echo "[sync] $venv is not built from this $lock (lock ${want:0:12}, environment ${have:-none}): it is stale"
      found=0
    fi
  done
  return $found
}
check_env() {
  stale || return 0
  echo "[sync] rebuilding the environments from their locks"
  bash orchestration/wsl/install_linux_env.sh --env
  rc=$?
  stale; still=$?                                              # 0: one is still stale
  if [ "$rc" -ne 0 ] || [ "$still" -eq 0 ]; then
    echo "[sync] the rebuild failed (exit $rc): no task may use a stale environment."
    echo "[sync] rebuild it: bash orchestration/wsl/install_linux_env.sh --env (the next sync tries again by itself)"
    exit 6
  fi
  echo "[sync] rebuilt .venv and dbt/.venv from their locks"
}
before=$(git rev-parse HEAD)
if [ -n "$pinned" ]; then echo "[sync] pinned at $pinned (${before:0:7})"; check_env; exit 0; fi
if ! git fetch -q origin main; then echo "[sync] git fetch origin main failed: refusing"; exit 4; fi
target=$(git rev-parse origin/main)
if [ "$before" = "$target" ]; then echo "[sync] already at origin/main ${before:0:7}"; check_env; exit 0; fi
if ! git merge-base --is-ancestor "$before" "$target"; then
  echo "[sync] ${before:0:7} is not an ancestor of origin/main ${target:0:7} (the clone has its own commits): refusing"; exit 5
fi
git merge --ff-only -q origin/main || { echo "[sync] fast-forward failed: refusing"; exit 5; }
n=$(git rev-list --count "$before..$target")
echo "[sync] fast-forwarded ${before:0:7} -> ${target:0:7} ($n commits)"
check_env
.venv/bin/python governance/data_manifest.py --restore-private || { echo "[sync] the private data root is not whole: exit 7"; exit 7; }
exit 0
