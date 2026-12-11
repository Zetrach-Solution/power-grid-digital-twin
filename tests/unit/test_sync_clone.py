"""orchestration/wsl/sync_clone.sh, run in a temporary git repository with a stub for install_linux_env.sh.

Three cases of a clone: on `main` (the WSL host: it fast-forwards to origin's main, as before), detached at the commit of the newest
successful line of the clone's record (pinned: governance/host_tasks.py checkout --target clone put it there, so nothing moves and
the environments are still checked), and detached anywhere else (refused, exit 3). No network: origin is a second repository on disk.
"""
import hashlib
import json
import os
import pathlib
import subprocess

import pytest
from bash_support import usable_bash

BASH = usable_bash()
REPO = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = (REPO / "orchestration" / "wsl" / "sync_clone.sh").read_text(encoding="utf-8")
needs_bash = pytest.mark.skipif(BASH is None or os.name == "nt", reason="needs a POSIX bash and git on this host")

STUB_INSTALLER = """#!/usr/bin/env bash
# a stand-in for install_linux_env.sh --env: says it ran and writes the records a full build would
echo "installer $*" >> "$PGDT_REPO/installer.log"
mkdir -p .venv dbt/.venv
sha256sum requirements_lock.txt | cut -d' ' -f1 > .venv/.lock_sha256
sha256sum dbt/uv.lock | cut -d' ' -f1 > dbt/.venv/.lock_sha256
"""


def _g(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


def _config(repo):
    for k, v in (("user.email", "test@example.invalid"), ("user.name", "test"), ("core.autocrlf", "false")):
        _g(repo, "config", k, v)


def _commit(repo, text):
    (repo / "job.txt").write_text(text, encoding="utf-8")
    _g(repo, "add", ".")
    _g(repo, "commit", "-q", "-m", text.strip())
    return _g(repo, "rev-parse", "HEAD")


def _write(path, text, mode=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    if mode:
        path.chmod(mode)


def _fresh_env(clone):
    """The records a full build leaves: each environment's .lock_sha256 equal to its lock's hash."""
    for lock, venv in (("requirements_lock.txt", ".venv"), ("dbt/uv.lock", "dbt/.venv")):
        _write(clone / venv / ".lock_sha256", hashlib.sha256((clone / lock).read_bytes()).hexdigest() + "\n")


@pytest.fixture
def world(tmp_path):
    """origin (main at c1), a clone of it made by git with the script, the stub installer and both locks committed, and a stub .venv python.
    `c1` is the clone's commit; `advance()` adds c2 to origin's main."""
    origin = tmp_path / "origin"
    origin.mkdir()
    _g(origin, "init", "-q", "-b", "main")
    _config(origin)
    (origin / ".gitignore").write_text(".venv/\ndbt/.venv/\ninstaller.log\n", encoding="utf-8")
    _write(origin / "orchestration" / "wsl" / "sync_clone.sh", SCRIPT)
    _write(origin / "orchestration" / "wsl" / "install_linux_env.sh", STUB_INSTALLER)
    _write(origin / "requirements_lock.txt", "pyyaml==1\n")
    _write(origin / "dbt" / "uv.lock", "lock\n")
    c1 = _commit(origin, "one\n")
    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", str(origin), str(clone)], check=True, capture_output=True)
    _config(clone)
    _write(clone / ".venv" / "bin" / "python", "#!/usr/bin/env bash\nexit 0\n", 0o755)         # data_manifest.py --restore-private, not under test
    _fresh_env(clone)

    def advance():
        return _commit(origin, "two\n")
    return {"origin": origin, "clone": clone, "c1": c1, "advance": advance, "record": tmp_path / "logs" / "clone_checkout.jsonl", "tmp": tmp_path}


def _record(world, *lines):
    world["record"].parent.mkdir(parents=True, exist_ok=True)
    world["record"].write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")


def _sync(world):
    env = dict(os.environ, PGDT_REPO=str(world["clone"]), PGDT_CLONE_RECORD=str(world["record"]), HOME=str(world["tmp"] / "home"))
    return subprocess.run([BASH, str(world["clone"] / "orchestration" / "wsl" / "sync_clone.sh")], capture_output=True, text=True, env=env, timeout=120)


def _installer_calls(world):
    log = world["clone"] / "installer.log"
    return log.read_text(encoding="utf-8").splitlines() if log.exists() else []


def _moved(sha, tag, **more):
    return {"time": "2026-12-08T00:00:00Z", "role": "svc", "from": None, "to": sha, "tag": tag, "outcome": "moved", **more}


@needs_bash
def test_a_pinned_clone_moves_nothing_says_so_and_exits_0(world):
    c2 = world["advance"]()
    _g(world["clone"], "fetch", "-q", "origin")                                      # origin/main is ahead of the pinned commit
    _g(world["clone"], "checkout", "-q", "--detach", world["c1"])
    _record(world, _moved(world["c1"], "data-platform-0.1.0"))
    r = _sync(world)
    assert r.returncode == 0, r.stdout + r.stderr
    assert f"[sync] pinned at data-platform-0.1.0 ({world['c1'][:7]})" in r.stdout
    assert _g(world["clone"], "rev-parse", "HEAD") == world["c1"] and _g(world["clone"], "rev-parse", "origin/main") == c2
    assert _installer_calls(world) == []                                             # the environments are current: no rebuild


@needs_bash
def test_a_pinned_clone_fetches_nothing(world):
    world["advance"]()                                                               # never fetched into the clone
    _g(world["clone"], "checkout", "-q", "--detach", world["c1"])
    _record(world, _moved(world["c1"], "data-platform-0.1.0"))
    assert _sync(world).returncode == 0
    assert _g(world["clone"], "rev-parse", "origin/main") == world["c1"], "a pinned clone is moved only by the checkout command, and fetched by its timer"


@needs_bash
def test_a_pinned_clone_still_rebuilds_a_stale_environment(world):
    _g(world["clone"], "checkout", "-q", "--detach", world["c1"])
    _record(world, _moved(world["c1"], "data-platform-0.1.0"))
    (world["clone"] / ".venv" / ".lock_sha256").unlink()
    r = _sync(world)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "pinned at data-platform-0.1.0" in r.stdout and "rebuilding the environments" in r.stdout
    assert _installer_calls(world) == ["installer --env"]


@needs_bash
def test_a_pinned_clone_whose_rebuild_fails_exits_6(world):
    _g(world["clone"], "checkout", "-q", "--detach", world["c1"])
    _record(world, _moved(world["c1"], "data-platform-0.1.0"))
    _write(world["clone"] / "orchestration" / "wsl" / "install_linux_env.sh", "#!/usr/bin/env bash\nexit 1\n", 0o755)
    _g(world["clone"], "update-index", "--assume-unchanged", "orchestration/wsl/install_linux_env.sh")
    (world["clone"] / ".venv" / ".lock_sha256").unlink()
    r = _sync(world)
    assert r.returncode == 6 and "pinned at" in r.stdout and "the rebuild failed" in r.stdout


@needs_bash
def test_a_pinned_clone_with_a_tracked_change_is_refused(world):
    _g(world["clone"], "checkout", "-q", "--detach", world["c1"])
    _record(world, _moved(world["c1"], "data-platform-0.1.0"))
    (world["clone"] / "job.txt").write_text("edited\n", encoding="utf-8")
    r = _sync(world)
    assert r.returncode == 3 and "tracked changes" in r.stdout


@needs_bash
def test_the_newest_successful_line_decides_and_a_failed_or_older_line_does_not(world):
    c2 = world["advance"]()
    _g(world["clone"], "fetch", "-q", "origin")
    _g(world["clone"], "checkout", "-q", "--detach", world["c1"])
    _record(world, _moved(c2, "data-platform-0.2.0"), _moved(world["c1"], None, **{"from": c2}),
            {**_moved(c2, "data-platform-0.2.0"), "outcome": "failed, restored"})        # c1 is where the last successful move put it
    r = _sync(world)
    assert r.returncode == 0 and f"[sync] pinned at no tag ({world['c1'][:7]})" in r.stdout, r.stdout
    _record(world, _moved(world["c1"], "data-platform-0.1.0"), _moved(c2, "data-platform-0.2.0"))      # the newest says c2: c1 is not pinned
    assert _sync(world).returncode == 3


@needs_bash
def test_a_clone_detached_anywhere_else_is_refused_with_exit_3_and_moved_not_at_all(world):
    c2 = world["advance"]()
    _g(world["clone"], "fetch", "-q", "origin")
    _g(world["clone"], "checkout", "-q", "--detach", world["c1"])
    _record(world, _moved(c2, "data-platform-0.2.0"))                                 # the record pins c2, the clone is at c1
    _g(world["clone"], "tag", "data-platform-0.1.0", world["c1"])                    # at a release tag, but not by the recorded move
    r = _sync(world)
    assert r.returncode == 3 and "not main: refusing" in r.stdout and "pinned at" not in r.stdout
    assert f"detached at {world['c1'][:7]} (tag data-platform-0.1.0)" in r.stdout and "checkout --target clone" in r.stdout
    assert _g(world["clone"], "rev-parse", "HEAD") == world["c1"]


@needs_bash
@pytest.mark.parametrize("record", ["none", "empty", "garbage", "only failed"])
def test_a_detached_clone_with_no_usable_record_is_refused(world, record):
    _g(world["clone"], "checkout", "-q", "--detach", world["c1"])
    if record == "empty":
        _record(world)
    elif record == "garbage":
        world["record"].parent.mkdir(parents=True)
        world["record"].write_text("not json\n", encoding="utf-8")
    elif record == "only failed":
        _record(world, {**_moved(world["c1"], "data-platform-0.1.0"), "outcome": "failed, restored"})
    r = _sync(world)
    assert r.returncode == 3 and "not main: refusing" in r.stdout


@needs_bash
def test_a_clone_on_another_branch_is_refused_even_when_the_record_names_its_commit(world):
    _g(world["clone"], "checkout", "-q", "-b", "side")
    _record(world, _moved(world["c1"], "data-platform-0.1.0"))
    r = _sync(world)
    assert r.returncode == 3 and "is on 'side', not main" in r.stdout


@needs_bash
def test_on_main_a_clone_at_origin_main_is_already_there(world):
    r = _sync(world)
    assert r.returncode == 0 and f"already at origin/main {world['c1'][:7]}" in r.stdout and "pinned" not in r.stdout


@needs_bash
def test_on_main_a_clone_behind_origin_fast_forwards_as_before_whatever_the_record_says(world):
    c2 = world["advance"]()
    _record(world, _moved(world["c1"], "data-platform-0.1.0"))                        # a record does not pin a clone that is on main
    r = _sync(world)
    assert r.returncode == 0, r.stdout + r.stderr
    assert f"fast-forwarded {world['c1'][:7]} -> {c2[:7]} (1 commits)" in r.stdout and "pinned" not in r.stdout
    assert _g(world["clone"], "rev-parse", "HEAD") == c2
