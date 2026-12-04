"""Run one command while holding the development database's lock: `python orchestration/with_db_lock.py [--wait SECONDS] [--tool NAME] -- COMMAND ARGS...`

The nightly jobs that read or copy the database (the lab_database backup, the sealed copy, the publication backup, the nightly verify) take the lock
for as long as they run. A gate that wants the database then simply waits on the lock; no hour of the night is reserved by a clock rule.

The command's own exit code is this script's. If the lock is not free within --wait seconds (default 7200) the command is NOT run and the exit code is 75:
a scheduled job that never started says so, instead of running beside a gate's contracts.
"""
import argparse
import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dt.db import lock as dblock  # noqa: E402

NOT_RUN = 75


def run(argv, tool="nightly_job", wait=7200.0):
    """The command's exit code, or NOT_RUN when the lock was not free in time."""
    try:
        token = dblock.acquire(tool, kind="backup", phase="running " + pathlib.Path(argv[0]).name, timeout=wait)
    except dblock.LockError as e:
        print(f"[with_db_lock] {e}. The command was not run.", file=sys.stderr)
        return NOT_RUN
    try:
        return subprocess.run(argv).returncode
    finally:
        dblock.release(token)


def main(args=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--wait", type=float, default=7200.0, help="seconds to wait for the lock before giving up (default 7200)")
    ap.add_argument("--tool", default="nightly_job", help="the name the lock shows for this job")
    ap.add_argument("command", nargs=argparse.REMAINDER)
    a = ap.parse_args(args)
    cmd = a.command[1:] if a.command[:1] == ["--"] else a.command
    if not cmd:
        ap.error("give the command after --")
    return run(cmd, a.tool, a.wait)


if __name__ == "__main__":
    sys.exit(main())
