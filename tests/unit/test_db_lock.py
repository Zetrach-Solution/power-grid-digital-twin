"""The development database's lock file (dt/db/lock.py, IWA-150, decision 0021 section 6).

Every refusal here must be loud: a lock that can be skipped, silently stolen or mistaken for free is the
"checker that passes by looking at nothing". No test touches a database; each uses its own state directory.
"""
import json
import os
import pathlib
import subprocess
import sys
import time

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from dt.db import lock  # noqa: E402


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    """No test of the lock resolves a host name or opens a socket: either one raises."""
    import socket

    def refuse(*a, **k):
        raise AssertionError("a unit test of the lock reached the network")

    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)


@pytest.fixture
def state(tmp_path, monkeypatch):
    monkeypatch.setenv(lock.ENV, str(tmp_path))
    monkeypatch.delenv("PGDT_ROLE", raising=False)
    monkeypatch.delenv("DT_DSN", raising=False)  # the docker exec route: the file alone, no database session
    monkeypatch.delenv("DT_DB_ROLE", raising=False)
    lock._held.clear()
    lock._process_token.clear()
    yield tmp_path
    for t in list(lock._held):
        lock.release(t)


def _dead_pid():
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    return p.pid


def _write(state, **over):
    info = {"holder": "someone", "kind": "writer", "tool": "x", "pr": None, "phase": "", "pid": os.getpid(),
            "process_started": lock.process_marker(os.getpid()), "started_at": "2026-10-06T12:00:00+09:00",
            "host": "h", "token": "tok"}
    info.update(over)
    p = state / "locks" / lock.LOCK_NAME
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(info), encoding="utf-8")
    return info


def test_an_unset_state_dir_is_a_refusal_never_a_free_lock(monkeypatch):
    monkeypatch.delenv(lock.ENV, raising=False)
    assert lock.status()["state"] == "unset"
    with pytest.raises(lock.StateDirUnset):
        lock.acquire("t")
    assert lock.main(["--status"]) == 3
    with pytest.raises(SystemExit) as e:
        lock.acquire_for_process("t")
    assert "PGDT_STATE_DIR" in str(e.value) and "[db lock]" in str(e.value)


def test_acquire_writes_who_what_and_when_and_release_removes_it(state):
    tok = lock.acquire("merge_gate", kind="gate", pr=139, phase="trial-merge")
    s = lock.status()
    assert s["state"] == "live"
    i = s["info"]
    assert (i["kind"], i["tool"], i["pr"], i["phase"], i["pid"], i["token"]) == ("gate", "merge_gate", 139, "trial-merge", os.getpid(), tok)
    assert i["process_started"] and i["started_at"] and i["host"]
    assert "PR #139" in s["detail"] and "trial-merge" in s["detail"]
    assert lock.release(tok) is True
    assert lock.status()["state"] == "free" and lock.release(tok) is False       # idempotent


def test_a_second_claimant_is_refused_and_told_who_holds_it(state):
    lock.acquire("merge_gate", kind="gate", pr=7, phase="contracts")
    with pytest.raises(lock.LockHeld) as e:
        lock.acquire("ingest_flow_measured_rest")
    assert "merge_gate" in str(e.value) and "PR #7" in str(e.value) and "refuses to run" in str(e.value)


def test_only_the_holders_token_releases(state):
    tok = lock.acquire("a")
    assert lock.release("not-the-token") is False
    assert lock.status()["state"] == "live"
    assert lock.release(tok) is True


def test_a_stale_lock_is_named_and_refused_not_taken_over(state):
    _write(state, pid=_dead_pid(), process_started="12345")
    s = lock.status()
    assert s["state"] == "stale" and "(stale)" in s["detail"] and "GONE" in s["detail"]
    with pytest.raises(lock.LockStale) as e:
        lock.acquire("t")
    assert "--break-stale" in str(e.value)
    assert lock.main(["--status"]) == 2


def test_breaking_a_stale_lock_needs_its_pid_and_refuses_a_live_one(state):
    dead = _dead_pid()
    _write(state, pid=dead, process_started="1")
    with pytest.raises(lock.LockError):
        lock.break_stale(dead + 1)
    assert lock.break_stale(dead)["pid"] == dead
    assert lock.status()["state"] == "free"
    _write(state)                                         # live: this very process
    with pytest.raises(lock.LockError):
        lock.break_stale(os.getpid())


def test_a_reused_pid_is_not_mistaken_for_the_holder(state):
    if lock.process_marker(os.getpid()) in (None, "alive"):
        pytest.skip("this platform gives no process start marker")
    _write(state, process_started="not-this-process")     # our pid, but a different incarnation
    assert lock.status()["state"] == "stale"


def test_a_corrupt_lock_file_is_refused_not_treated_as_free(state):
    p = state / "locks" / lock.LOCK_NAME
    p.parent.mkdir(parents=True)
    p.write_text("not json", encoding="utf-8")
    assert lock.status()["state"] == "corrupt"
    with pytest.raises(lock.LockCorrupt):
        lock.acquire("t")
    p.write_text(json.dumps({"hello": 1}), encoding="utf-8")
    assert lock.status()["state"] == "corrupt"


def test_a_live_holder_is_waited_for_then_refused(state):
    lock.acquire("a")
    t0 = time.monotonic()
    with pytest.raises(lock.LockHeld) as e:
        lock.acquire("b", timeout=0.4, poll=0.1)
    assert time.monotonic() - t0 >= 0.35 and "waited 0.4s" in str(e.value)


def test_a_waiter_gets_the_lock_when_the_holder_lets_go(state):
    tok = lock.acquire("a")
    import threading
    threading.Timer(0.3, lock.release, args=(tok,)).start()
    t2 = lock.acquire("b", timeout=3, poll=0.1)
    assert lock.status()["info"]["tool"] == "b"
    lock.release(t2)


def test_set_phase_rewrites_only_our_own_lock(state):
    tok = lock.acquire("merge_gate", kind="gate", pr=3, phase="trial-merge")
    lock.set_phase(tok, "post-merge verify")
    assert lock.status()["info"]["phase"] == "post-merge verify"
    with pytest.raises(lock.LockError):
        lock.set_phase("other", "x")


def test_hold_releases_on_an_error(state):
    with pytest.raises(ValueError):
        with lock.hold("t"):
            assert lock.status()["state"] == "live"
            raise ValueError("boom")
    assert lock.status()["state"] == "free"


def test_acquire_for_process_is_idempotent_and_a_refusal_is_an_exit(state):
    t = lock.acquire_for_process("loader")
    assert lock.acquire_for_process("loader") == t
    lock.release(t)
    _write(state, pid=os.getpid(), token="other-holder", tool="gate", kind="gate", pr=9)
    lock._process_token.clear()
    with pytest.raises(SystemExit) as e:
        lock.acquire_for_process("loader")
    assert "gate" in str(e.value) and "PR #9" in str(e.value)


def test_racing_processes_get_exactly_one_lock(state, tmp_path):
    """Eight processes try the lock at the same moment and exactly one gets it. The moment is set by a file, not by the clock: every racer reports READY once it has
    started, the parent creates `go` only when all eight have, and the winner holds the lock until the parent has read all eight answers and creates `release`.
    Nothing here depends on how long a process takes to start (the earlier barrier, `time.time() + 1.5`, failed under load: #242)."""
    go, release = tmp_path / "go", tmp_path / "release"
    code = (f"import sys, time, pathlib; sys.path.insert(0, {str(REPO)!r}); from dt.db import lock\n"
            "go, release = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])\n"
            "def wait(path):\n"
            "    deadline = time.time() + 120\n"
            "    while not path.exists():\n"
            "        assert time.time() < deadline, 'the parent never signalled'\n"
            "        time.sleep(0.005)\n"
            "print('READY', flush=True)\n"
            "wait(go)\n"
            "try:\n    lock.acquire('racer'); print('GOT', flush=True); wait(release)\n"
            "except lock.LockHeld: print('REFUSED', flush=True)\n")
    procs = [subprocess.Popen([sys.executable, "-c", code, str(go), str(release)], stdout=subprocess.PIPE, text=True,
                              env={**os.environ, lock.ENV: str(state)}) for _ in range(8)]
    try:
        assert [p.stdout.readline().strip() for p in procs] == ["READY"] * 8
        go.write_text("go", encoding="utf-8")
        answers = [p.stdout.readline().strip() for p in procs]                 # all eight have answered before the winner lets go
        release.write_text("release", encoding="utf-8")
        for p in procs:
            p.wait(timeout=120)
    finally:
        release.write_text("release", encoding="utf-8")                          # never leave a racer waiting if an assertion failed
        for p in procs:
            if p.poll() is None:
                p.kill()
    assert answers.count("GOT") == 1 and answers.count("REFUSED") == 7, answers


def test_the_command_line_reports_free_and_live(state, capsys):
    assert lock.main(["--status"]) == 0
    assert "FREE" in capsys.readouterr().out
    lock.acquire("t", pr=1)
    assert lock.main(["--status"]) == 1
    assert "LIVE" in capsys.readouterr().out


# ---- Windows: a reader holding the file makes a rename or remove fail for a moment (Zetrach-Solution/power-grid-dt-history#145 review) ----
def _flaky(real, fails, counter):
    def f(*a, **k):
        counter[0] += 1
        if counter[0] <= fails:
            raise PermissionError(13, "in use")
        return real(*a, **k)
    return f


def test_a_transient_permission_error_on_the_phase_write_is_retried(state, monkeypatch):
    t = lock.acquire("x", kind="gate")
    real, n = lock._write_phase_file, [0]

    def flaky(path, text):
        n[0] += 1
        if n[0] <= 3:
            raise PermissionError(13, "in use")
        return real(path, text)
    monkeypatch.setattr(lock, "_write_phase_file", flaky)
    monkeypatch.setattr(lock.time, "sleep", lambda s: None)
    lock.set_phase(t, "merge")
    assert n[0] == 4 and lock.read()["phase"] == "merge"
    lock.release(t)


def test_a_phase_write_that_keeps_failing_raises_lockerror_and_leaves_the_lock_intact(state, monkeypatch):
    t = lock.acquire("x", kind="gate", phase="trial merge")

    def always(path, text):
        raise PermissionError(13, "in use")
    with monkeypatch.context() as m:
        m.setattr(lock, "_write_phase_file", always)
        m.setattr(lock.time, "sleep", lambda s: None)
        with pytest.raises(lock.LockError):
            lock.set_phase(t, "merge")
    assert lock.read()["phase"] == "trial merge" and lock.read()["token"] == t
    assert not lock.phase_path().exists()
    lock.release(t)


def test_the_phase_is_a_file_beside_the_lock_and_the_lock_itself_is_never_rewritten(state):
    t = lock.acquire("x", kind="gate", phase="a")
    before = lock.lock_path().read_bytes()
    lock.set_phase(t, "b")
    assert lock.lock_path().read_bytes() == before            # the lock file is untouched
    assert lock.read()["phase"] == "b"
    lock.release(t)
    assert not lock.lock_path().exists() and not lock.phase_path().exists()


def test_a_phase_file_of_another_holder_or_a_broken_one_is_ignored(state):
    t = lock.acquire("x", kind="gate", phase="a")
    lock.phase_path().write_text('{"token": "someone else", "phase": "z"}', encoding="utf-8")
    assert lock.read()["phase"] == "a"
    lock.phase_path().write_text("{not json", encoding="utf-8")
    assert lock.read()["phase"] == "a"                          # a half-written phase never makes the lock corrupt
    lock.phase_path().write_text("", encoding="utf-8")
    assert lock.read()["phase"] == "a"
    lock.release(t)


def test_a_release_that_keeps_failing_does_not_raise(state, monkeypatch, capsys):
    t = lock.acquire("x", kind="gate")
    monkeypatch.setattr(lock.os, "remove", _flaky(os.remove, 10**6, [0]))
    monkeypatch.setattr(lock.time, "sleep", lambda s: None)
    assert lock.release(t) is False
    assert "could not remove" in capsys.readouterr().err


def test_a_transient_permission_error_on_release_is_retried(state, monkeypatch):
    t = lock.acquire("x", kind="gate")
    monkeypatch.setattr(lock.os, "remove", _flaky(os.remove, 2, [0]))
    monkeypatch.setattr(lock.time, "sleep", lambda s: None)
    assert lock.release(t) is True and lock.read() is None


def test_a_reader_never_sees_an_empty_or_half_written_lock_while_it_is_taken_and_released(state):
    import threading
    stop, bad = threading.Event(), []

    def reader():
        while not stop.is_set():
            try:
                lock.read()
            except lock.LockCorrupt as e:
                bad.append(str(e))
    th = threading.Thread(target=reader)
    th.start()
    try:
        for i in range(200):
            t = lock.acquire("x", kind="gate")
            lock.set_phase(t, f"p{i}")
            assert lock.release(t)
    finally:
        stop.set()
        th.join()
    assert not bad, bad[:3]


# ---- a bad read is repeated before it is called corrupt (the flake of 2026-10-06) ----------------------
def test_a_read_that_meets_an_empty_file_for_a_moment_recovers(state, monkeypatch):
    t = lock.acquire("x", kind="gate")
    real, calls = lock._read_text, [0]

    def flaky(p):
        if p.name != lock.LOCK_NAME:
            return real(p)
        calls[0] += 1
        if calls[0] <= 3:
            return ""                                    # what a reader sees when it meets the file mid-create: nothing
        return real(p)
    monkeypatch.setattr(lock, "_read_text", flaky)
    monkeypatch.setattr(lock.time, "sleep", lambda s: None)
    info = lock.read()
    assert info["token"] == t and calls[0] == 4
    lock.release(t)


def test_a_read_that_meets_half_a_file_for_a_moment_recovers(state, monkeypatch):
    t = lock.acquire("x", kind="gate")
    real, calls = lock._read_text, [0]

    def flaky(p):
        text = real(p)
        if p.name != lock.LOCK_NAME:
            return text
        calls[0] += 1
        return text[: len(text) // 2] if calls[0] == 1 else text
    monkeypatch.setattr(lock, "_read_text", flaky)
    monkeypatch.setattr(lock.time, "sleep", lambda s: None)
    assert lock.read()["token"] == t
    lock.release(t)


def test_a_file_that_stays_corrupt_is_still_refused_after_the_repeats(state, monkeypatch):
    p = state / "locks" / lock.LOCK_NAME
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("{not json", encoding="utf-8")
    slept = []
    monkeypatch.setattr(lock.time, "sleep", lambda s: slept.append(s))
    with pytest.raises(lock.LockCorrupt):
        lock.read()
    assert len(slept) == lock.READ_ATTEMPTS - 1              # it did look again, then refused


def test_a_waiting_writer_fails_closed_on_a_corrupt_lock_and_does_not_proceed(state):
    p = state / "locks" / lock.LOCK_NAME
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("", encoding="utf-8")
    with pytest.raises(lock.LockCorrupt):
        lock.acquire("writer", kind="writer", timeout=0.5)
    assert p.read_text(encoding="utf-8") == ""               # the file was not taken over or removed


def _open_like_read(p):
    """Open a file the way lock._read_text does on Windows (sharing read, write and DELETE); returns an fd."""
    import ctypes
    import msvcrt
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.restype = ctypes.c_void_p
    k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
    h = k32.CreateFileW(str(p), 0x80000000, 0x7, None, 3, 0x80, None)
    assert h not in (None, ctypes.c_void_p(-1).value)
    return msvcrt.open_osfhandle(h, os.O_RDONLY)


@pytest.mark.skipif(os.name != "nt", reason="the sharing rules in question are Windows'")
def test_a_reader_that_keeps_the_lock_open_blocks_neither_a_phase_write_nor_the_release(state):
    """The mechanism of the 2026-10-06 flake: a reader with the lock file open. The phase is written in
    place beside it and the release removes the file; neither may be refused, and the lock can be taken
    again at once."""
    t = lock.acquire("x", kind="gate", phase="a")
    fd = _open_like_read(lock.lock_path())
    try:
        lock.set_phase(t, "b")
        assert lock.read()["phase"] == "b"
        assert lock.release(t) is True
        t2 = lock.acquire("y", kind="gate")                   # re-created while the old handle is still open
        lock.release(t2)
    finally:
        os.close(fd)
    assert lock.read() is None


@pytest.mark.skipif(os.name != "nt", reason="Windows' sharing rule")
def test_control_a_plain_open_does_block_a_rename_over_and_a_remove(state):
    """If this stops being true, the test above proves nothing, so it is asserted: with the ordinary
    open(), renaming over the lock is refused, and so is removing it."""
    t = lock.acquire("x", kind="gate", phase="a")
    p = lock.lock_path()
    with open(p, encoding="utf-8"):
        tmp = p.with_name("probe.tmp")
        tmp.write_text("{}", encoding="utf-8")
        with pytest.raises(PermissionError):
            os.replace(tmp, p)
        with pytest.raises(PermissionError):
            os.remove(p)
        tmp.unlink()
    lock.release(t)


# ---- the lock's older name: checkouts from before the rename take <container>.lock ----------------------------------------------
# The file's name is a constant, so two processes for the same database never take different files. A checkout from before the rename
# names its lock after the container's name on this host and never looks at pgdt-db.lock; while PGDT_DB_CONTAINER_NAME gives that name,
# the lock is refused while the older file is held, and --status reports both.
OLD = "warehouse_on_this_host"


def _write_older(state, **over):
    info = {"holder": "old checkout", "kind": "writer", "tool": "old", "pr": None, "phase": "", "pid": os.getpid(),
            "process_started": lock.process_marker(os.getpid()), "started_at": "2026-12-03T12:00:00+09:00", "host": "h", "token": "old"}
    info.update(over)
    p = state / "locks" / (OLD + ".lock")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(info), encoding="utf-8")
    return p


def test_the_lock_file_name_is_a_constant_that_no_setting_changes(state, monkeypatch):
    assert lock.LOCK_NAME == "pgdt-db.lock"
    monkeypatch.setenv(lock.LEGACY_SETTING, OLD)
    assert lock.lock_path().name == "pgdt-db.lock"
    code = f"import sys; sys.path.insert(0, {str(REPO)!r}); from dt.db import lock; print(lock.LOCK_NAME, lock.lock_path().name)"
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env={**os.environ, lock.LEGACY_SETTING: OLD})
    assert r.stdout.split() == ["pgdt-db.lock", "pgdt-db.lock"], r.stderr      # a process started with the setting takes the same file


def test_without_the_setting_or_with_the_constant_s_own_name_no_older_file_is_watched(state, monkeypatch):
    monkeypatch.delenv(lock.LEGACY_SETTING, raising=False)
    assert lock.legacy_lock_path() is None and len(lock.statuses()) == 1
    monkeypatch.setenv(lock.LEGACY_SETTING, "pgdt-db")
    assert lock.legacy_lock_path() is None


def test_the_older_name_is_read_from_the_host_env_file_too(state, tmp_path, monkeypatch):
    monkeypatch.delenv(lock.LEGACY_SETTING, raising=False)
    env = tmp_path / "host.env"
    env.write_text(f"{lock.LEGACY_SETTING}={OLD}\n", encoding="utf-8")
    monkeypatch.setenv("PGDT_HOST_ENV", str(env))
    assert lock.legacy_lock_path() == state / "locks" / (OLD + ".lock")


def test_a_live_older_lock_refuses_and_leaves_no_lock_of_ours(state, monkeypatch, capsys):
    monkeypatch.setenv(lock.LEGACY_SETTING, OLD)
    _write_older(state)
    with pytest.raises(lock.LockHeld) as e:
        lock.acquire("t")
    assert OLD + ".lock" in str(e.value) and "older name" in str(e.value)
    assert not lock.lock_path().exists()                                        # ours was taken first and given back
    with pytest.raises(SystemExit) as e:
        lock.acquire_for_process("t")
    assert "[db lock]" in str(e.value)
    assert lock.main(["--status"]) == 1
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith("[db lock] FREE") and out[1].startswith("[db lock] LIVE (older name") and OLD + ".lock" in out[1]


def test_a_live_older_lock_is_waited_for_then_refused(state, monkeypatch):
    monkeypatch.setenv(lock.LEGACY_SETTING, OLD)
    _write_older(state)
    t0 = time.monotonic()
    with pytest.raises(lock.LockHeld):
        lock.acquire("t", timeout=0.4, poll=0.05)
    assert time.monotonic() - t0 >= 0.35 and not lock.lock_path().exists()


def test_an_older_lock_released_while_waiting_lets_the_lock_be_taken(state, monkeypatch):
    monkeypatch.setenv(lock.LEGACY_SETTING, OLD)
    older = _write_older(state)
    import threading
    threading.Timer(0.2, older.unlink).start()
    tok = lock.acquire("t", timeout=5, poll=0.05)
    assert lock.status()["state"] == "live" and lock.release(tok) is True


def test_a_stale_older_lock_refuses_until_it_is_broken_on_purpose(state, monkeypatch):
    monkeypatch.setenv(lock.LEGACY_SETTING, OLD)
    dead = _dead_pid()
    older = _write_older(state, pid=dead, process_started=None)
    with pytest.raises(lock.LockStale) as e:
        lock.acquire("t")
    assert f"--break-stale {dead}" in str(e.value) and not lock.lock_path().exists()
    assert lock.main(["--status"]) == 2
    with pytest.raises(lock.LockError):
        lock.break_stale(dead + 1)                                              # a different pid is refused
    assert lock.main(["--break-stale", str(dead)]) == 0 and not older.exists()
    tok = lock.acquire("t")
    assert lock.release(tok) is True


def test_a_corrupt_older_lock_refuses(state, monkeypatch):
    monkeypatch.setenv(lock.LEGACY_SETTING, OLD)
    older = state / "locks" / (OLD + ".lock")
    older.parent.mkdir(parents=True, exist_ok=True)
    older.write_text("{", encoding="utf-8")
    with pytest.raises(lock.LockCorrupt):
        lock.acquire("t")
    assert not lock.lock_path().exists() and lock.main(["--status"]) == 3


def test_a_free_older_name_lets_the_lock_be_taken_under_the_constant(state, monkeypatch):
    monkeypatch.setenv(lock.LEGACY_SETTING, OLD)
    tok = lock.acquire("t")
    assert lock.lock_path().exists() and not (state / "locks" / (OLD + ".lock")).exists()
    assert lock.main(["--status"]) == 1                                         # held: ours, live
    assert lock.release(tok) is True and lock.main(["--status"]) == 0


# ---- the advisory lock beside the file (fake connection, no database) ---------------------------
from psycopg import pq  # noqa: E402

from dt.db import client  # noqa: E402


class FakeResult:
    def __init__(self, rows, ok=True, err=b""):
        self.rows, self.status = rows, (pq.ExecStatus.TUPLES_OK if ok else pq.ExecStatus.FATAL_ERROR)
        self.error_message, self.ntuples = err, len(rows)
        self.nfields = len(rows[0]) if rows else 0

    def get_value(self, i, j):
        v = self.rows[i][j]
        return None if v is None else str(v).encode()


class FakeServer:
    """One advisory lock key and the sessions that may hold it, as the server would keep them."""

    def __init__(self):
        self.holder = None  # the FakeConn holding the key
        self.conns = []
        self.unreachable = False


class FakeConn:
    def __init__(self, server):
        self.server, self.app, self.closed, self.queries = server, "", False, []
        self.status = pq.ConnStatus.OK
        self.error_message = b""
        server.conns.append(self)

    def exec_params(self, sql, params):
        sql = sql.decode()
        params = [p.decode() for p in params]
        self.queries.append((sql, params))
        s = self.server
        if "set_config" in sql:
            self.app = params[0]
            return FakeResult([[params[0]]])
        if "pg_try_advisory_lock" in sql:
            if s.holder is None or s.holder is self:
                s.holder = self
                return FakeResult([["t"]])
            return FakeResult([["f"]])
        if "pg_advisory_unlock" in sql:
            ok = s.holder is self
            if ok:
                s.holder = None
            return FakeResult([["t" if ok else "f"]])
        if "pg_locks" in sql:
            h = s.holder
            return FakeResult([] if h is None else [[4242, h.app, "2026-12-06 10:00:00+09", "10.0.0.7"]])
        return FakeResult([], ok=False, err=b"unexpected query")

    def finish(self):
        self.closed = True
        if self.server.holder is self:  # the server frees a session's advisory locks with the session
            self.server.holder = None


@pytest.fixture
def db(state, monkeypatch):
    server = FakeServer()

    def connect(conninfo):
        if server.unreachable:
            c = FakeConn(server)
            c.status, c.error_message = pq.ConnStatus.BAD, b"could not connect"
            return c
        return FakeConn(server)

    monkeypatch.setenv("DT_DB_CONTAINER", "pgdt-db")  # the job may declare no database (none-no-db); this fixture has a fake one
    monkeypatch.setattr(client, "dsn", lambda: "host=fake dbname=fake")
    monkeypatch.setattr(client, "_connect", connect)
    yield server
    for t in list(lock._held):
        lock.release(t)
    lock._close_all_sessions()


def test_acquire_takes_the_advisory_lock_and_release_frees_it(db):
    tok = lock.acquire("loader", kind="writer")
    assert db.holder is not None and lock.lock_path().exists()
    assert db.holder.app == "pgdt-lock loader writer"
    assert any(p == [str(lock.WRITE_LOCK_KEY)] for _, p in db.holder.queries)
    conn = db.holder
    assert lock.release(tok) is True
    assert db.holder is None and conn.closed and not lock.lock_path().exists()
    assert lock.release(tok) is False  # idempotent


def test_an_advisory_lock_held_elsewhere_raises_lockheld_and_leaves_no_file(db):
    other = FakeConn(db)
    other.app = "pgdt-lock gate gate"
    db.holder = other
    with pytest.raises(lock.LockHeld) as e:
        lock.acquire("loader")
    assert "4242" in str(e.value) and "pgdt-lock gate gate" in str(e.value)
    assert not lock.lock_path().exists() and not lock._held and not lock._sessions
    assert all(c.closed for c in db.conns if c is not other)


def test_a_phase_sets_application_name(db):
    tok = lock.acquire("merge_gate", kind="gate")
    lock.set_phase(tok, "post-merge")
    assert db.holder.app == "pgdt-lock merge_gate gate post-merge"
    lock.release(tok)


def test_application_name_is_cut_to_63_bytes(db):
    tok = lock.acquire("é" * 40, kind="writer")
    assert len(db.holder.app.encode()) <= 63
    lock.release(tok)


def test_status_reports_the_database_holder_and_exit_codes(db, capsys):
    assert lock.main(["--status"]) == 0
    assert "DATABASE FREE" in capsys.readouterr().out
    tok = lock.acquire("loader")
    assert lock.db_status()["state"] == "live"
    assert lock.main(["--status"]) == 1
    out = capsys.readouterr().out
    assert "DATABASE LIVE" in out and "4242" in out and "pgdt-lock loader writer" in out
    lock.release(tok)
    # a stale file is the worse state, whatever the database says
    _write(state=lock.state_dir(), pid=_dead_pid())
    assert lock.main(["--status"]) == 2
    lock.lock_path().unlink()
    # the database held by another host while no file is here: live
    other = FakeConn(db)
    db.holder = other
    assert lock.main(["--status"]) == 1
    db.holder = None
    # a database that cannot be reached on the driver route is unusable
    db.unreachable = True
    assert lock.db_status()["state"] == "unusable" and lock.main(["--status"]) == 3


def test_an_unreachable_database_refuses_the_lock_and_leaves_no_file(db):
    db.unreachable = True
    with pytest.raises(lock.LockUnusable):
        lock.acquire("loader")
    assert not lock.lock_path().exists()


def test_the_exit_handler_closes_a_session_left_open(db):
    lock.acquire("loader")
    conn = db.holder
    lock._close_all_sessions()
    assert conn.closed and db.holder is None and not lock._sessions


def test_the_docker_exec_route_takes_the_file_only(state, monkeypatch, capsys):
    def no_session(_):
        raise AssertionError("no session on the docker exec route")

    monkeypatch.setattr(client, "dsn", lambda: None)
    monkeypatch.setattr(client, "_connect", no_session)
    tok = lock.acquire("loader")
    assert lock.lock_path().exists() and not lock._sessions
    assert lock.main(["--status"]) == 1
    out = capsys.readouterr().out
    assert "FILE-ONLY" in out and "only the lock file" in out
    assert lock.release(tok) is True and lock.main(["--status"]) == 0


def test_the_real_database_takes_and_frees_an_advisory_lock_with_a_test_key():
    f = os.environ.get("PGDT_CI_RO_DSN_FILE")
    if not f:
        pytest.skip("PGDT_CI_RO_DSN_FILE is not set")
    key = 7_523_000_000_523  # test-only: never WRITE_LOCK_KEY, so it can never block a real writer
    assert key != lock.WRITE_LOCK_KEY
    dsn = pathlib.Path(f).read_text(encoding="utf-8").strip()
    a, b = client._connect(dsn), client._connect(dsn)
    try:
        take = "SELECT pg_try_advisory_lock($1::bigint)"
        assert lock._query(a, take, (key,)) == [["t"]]
        assert lock._query(b, take, (key,)) == [["f"]]
        assert lock._query(a, "SELECT pg_advisory_unlock($1::bigint)", (key,)) == [["t"]]
        assert lock._query(b, take, (key,)) == [["t"]]
    finally:
        a.finish()
        b.finish()
