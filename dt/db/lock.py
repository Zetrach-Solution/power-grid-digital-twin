"""The development database's lock file (decision 0021 section 6, IWA-150).

One file, `$PGDT_STATE_DIR/locks/pgdt-db.lock`, says who is using the development database in a way that must exclude others: the merge gate while it judges and verifies a pull request, and any tool that
writes (a released reload window, a migration, a writing scorer or loader). It replaces an announcement
that arrived mid-task and was remembered by five sessions. A hold that exists only in a message cannot
stop a program, and the gate is a program.

What the file holds (JSON): holder, kind ("gate" | "writer"), tool, pr, phase, pid, process_started
(the operating system's own start marker for that pid), started_at, host, token.

The rules, each of which fails loudly rather than skipping:
  * the lock is created atomically and already complete (a finished temp file linked into place), a
    second claimant is refused, never queued silently, and a reader never sees a half-written lock;
  * PGDT_STATE_DIR unset is a refusal, so a missing setting cannot quietly switch the lock off;
  * a live holder and a stale one are told apart by pid AND process start marker, so a reused pid is
    not mistaken for the holder; a stale lock is never taken over silently: it is named and refused
    until someone breaks it on purpose (`--break-stale <pid>`);
  * only the holder's own token releases it, and release is idempotent;
  * on Windows a reader holding the file open makes a rename or a remove fail for a moment; reads, phase
    writes and releases retry that, and a phase write that still fails raises LockError for the caller to
    log: it must never be allowed to abort the work the lock protects (the gate's post-merge check);
  * read-only work does not take or check the lock: the tests that touch the database are isolated by
    construction (a unique namespace per run, inside a rolled-back transaction), not by waiting;
  * the file's name is a constant that no setting changes, so two processes for the same database always
    take the same file. A checkout from before the rename took `<container>.lock`, named after the
    container's name on the host; while the host setting PGDT_DB_CONTAINER_NAME gives that name, this
    lock is not taken while that older file is held (live, stale or corrupt), and --status reports both.

Two layers (decision 0059, the expand step; step 2 removes the file layer):
  * the file, above, which belongs to a host and so cannot exclude a second host reaching the same database;
  * a session-level Postgres advisory lock (WRITE_LOCK_KEY), which lives in the database: the server frees it when
    the holder's session ends, and pg_locks with pg_stat_activity names the holder. It is taken after the file is
    created, only on the driver route of dt/db/client.py (a DSN, as on ESI and in CI), in one dedicated session kept
    per token. A refusal by the database removes the file this call created. On the docker exec route no session
    lasts, so the file alone is taken, as before, and --status says so.
  Step 2 removes the file, `--break-stale` and the older file name, once no checkout takes the file alone.

Command line:  python -m dt.db.lock --status        exit 0 free, 1 held (live), 2 stale, 3 unusable (the worst of the files and the
                                                    database's advisory lock; a database that cannot be reached on the driver route is 3)
               python -m dt.db.lock --break-stale PID  (the stale one of the two files that names PID)
"""

import atexit
import contextlib
import datetime
import json
import os
import pathlib
import platform
import sys
import time
import uuid
from collections.abc import Callable, Iterator
from typing import Any, TypeVar

# dt/db's own leaf (the alias map), which imports the standard library only
from dt.db import retired_names

T = TypeVar("T")

ENV = "PGDT_STATE_DIR"
# A constant: no setting changes it, so every process for this database takes the same file.
LOCK_NAME = "pgdt-db.lock"
PHASE_NAME = LOCK_NAME + ".phase"  # the holder's current phase, beside the lock; see set_phase
# The host setting that gives the warehouse container's name on this host: checkouts from before the rename named their lock after it.
LEGACY_SETTING = "PGDT_DB_CONTAINER_NAME"


# The advisory lock's key, one bigint for every process and every host. Derived once, never configured:
# int.from_bytes(sha256(b"pgdt-db write lock").digest()[:8], "big") & (2**63 - 1), so it is positive and fits a bigint.
WRITE_LOCK_KEY = 2672039329044320003
APP_NAME_PREFIX = "pgdt-lock"
APP_NAME_MAX = 63  # bytes: Postgres truncates application_name beyond this


class LockError(RuntimeError):
    """Base: the lock could not be taken, read or released as asked."""


class StateDirUnset(LockError):
    pass


class LockHeld(LockError):
    pass


class LockStale(LockError):
    pass


class LockUnusable(LockError):
    """The database half of the lock cannot be used: no connection on the driver route, or the server refused a query."""


class LockCorrupt(LockError):
    pass


def state_dir() -> pathlib.Path:
    v = os.environ.get(ENV)
    if not v:
        raise StateDirUnset(
            f"{ENV} is not set, so the database lock cannot be checked. Refusing: a missing "
            f"setting must not quietly switch the lock off (decision 0021 section 6)."
        )
    return pathlib.Path(v)


def lock_path() -> pathlib.Path:
    return state_dir() / "locks" / LOCK_NAME


def phase_path() -> pathlib.Path:
    return state_dir() / "locks" / PHASE_NAME


def legacy_lock_path() -> pathlib.Path | None:
    """The lock file a checkout from before the rename takes, `<container>.lock` after the container's name on this host, or None when
    PGDT_DB_CONTAINER_NAME is unset or gives the constant's own name. Read at each call, never at import."""
    name = (retired_names.host_setting(LEGACY_SETTING) or "").strip()
    if not name or name + ".lock" == LOCK_NAME:
        return None
    return state_dir() / "locks" / (name + ".lock")


READ_ATTEMPTS = (
    6  # a bad read (empty, partial) is read again this many times before it is called corrupt
)
READ_RETRY_DELAY = 0.02


def _read_text(p: pathlib.Path) -> str:
    """Read the lock file so that a reader never blocks the holder's rename or remove.

    The mechanism of the 2026-10-06 flake. On Windows, `open()` shares a file for reading and writing but
    not for DELETE, and a rename-over (os.replace, the holder's phase write) or a remove (release) of a
    file that anyone has open that way is refused with "Access is denied". A reader that polls in a tight
    loop has the file open almost continuously, so under a loaded host the holder's retries ran out and
    set_phase raised (about 1 run in 20 with 12 CPU burners, 4 of 5 failures in one run of 90). Opening it
    with FILE_SHARE_DELETE as well lets the rename or remove go ahead while the reader keeps the old
    contents it already opened: it sees the whole old file or the whole new one, never nothing and never
    half. Elsewhere there is no such rule and the plain read is used."""
    if sys.platform != "win32":
        return p.read_text(encoding="utf-8")
    import ctypes
    import msvcrt
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.restype = ctypes.c_void_p
    k32.CreateFileW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_void_p,
    ]
    GENERIC_READ, SHARE_READ_WRITE_DELETE, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL = (
        0x80000000,
        0x7,
        3,
        0x80,
    )
    h = k32.CreateFileW(
        str(p),
        GENERIC_READ,
        SHARE_READ_WRITE_DELETE,
        None,
        OPEN_EXISTING,
        FILE_ATTRIBUTE_NORMAL,
        None,
    )
    if h is None or h == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(
            ctypes.get_last_error()
        )  # FileNotFoundError, PermissionError, ... as open() would
    fd = msvcrt.open_osfhandle(h, os.O_RDONLY)
    with os.fdopen(fd, "r", encoding="utf-8") as fh:
        return fh.read()


def _retry(fn: Callable[[], T], tries: int = 100, delay: float = 0.05) -> T:
    """Run `fn`, retrying a PermissionError a few times. On Windows a file another process has open (a
    reader while the holder replaces or removes it) refuses the rename, the remove or the read for a
    moment: measured at 486 of 1,445 phase writes failing under one concurrent reader. A moment later it
    works. 100 tries of 50 ms: under a host at full load a reader hammering in a loop made 40 tries run out
    once in 40 test runs (2026-10-06)."""
    for i in range(tries):
        try:
            return fn()
        except PermissionError:
            if i == tries - 1:
                raise
            time.sleep(delay)
    raise ValueError(f"_retry needs tries >= 1, got {tries}")


# ---- is the recorded process still the one that took the lock ---------------------------------
def process_marker(pid: int | str) -> str | None:
    """An operating-system marker that distinguishes this process from a later one that reuses the pid:
    the creation time on Windows, the start tick in /proc on Linux. None if the pid does not exist, or
    the platform gives no marker (then only the pid is compared)."""
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        k32 = ctypes.windll.kernel32
        k32.OpenProcess.restype = wintypes.HANDLE
        h = k32.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return None
        try:
            code = wintypes.DWORD()
            if (
                not k32.GetExitCodeProcess(h, ctypes.byref(code)) or code.value != 259
            ):  # STILL_ACTIVE
                return None
            c, e, k, u = (wintypes.FILETIME() for _ in range(4))
            if not k32.GetProcessTimes(
                h, ctypes.byref(c), ctypes.byref(e), ctypes.byref(k), ctypes.byref(u)
            ):
                return "alive"
            return str((c.dwHighDateTime << 32) | c.dwLowDateTime)
        finally:
            k32.CloseHandle(h)
    p = pathlib.Path(f"/proc/{int(pid)}/stat")
    if p.exists():
        try:
            return p.read_text().rsplit(")", 1)[1].split()[19]
        except (OSError, IndexError):
            return "alive"
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return None
    except PermissionError:
        return "alive"
    return "alive"


def _alive(info: dict[str, Any]) -> bool:
    m = process_marker(info.get("pid", -1))
    if m is None:
        return False
    rec = info.get("process_started")
    return rec is None or m == "alive" or str(rec) == str(m)


# ---- reading --------------------------------------------------------------------------------
def read(path: pathlib.Path | None = None) -> dict[str, Any] | None:
    """The lock's contents, or None when there is no lock file. A file that is not a JSON object is
    corrupt: refused, not treated as free. `path` reads another lock file (the older name) the same way."""
    p = lock_path() if path is None else path
    # A reader can meet a lock file at the instant it is being replaced or created, on a host under load,
    # and see nothing or part of it. That passes in a moment; a file that really is corrupt stays so.
    # So a bad read is repeated a few times before it is called corrupt (a waiting writer fails closed
    # on LockCorrupt, so a false alarm refuses a writer for nothing).
    for attempt in range(READ_ATTEMPTS):
        try:
            raw = _retry(lambda: _read_text(p))
        except FileNotFoundError:
            return None
        try:
            info = json.loads(raw)
            why = (
                None
                if isinstance(info, dict) and "pid" in info and "token" in info
                else "lacks pid/token"
            )
        except ValueError:
            info, why = None, "is not valid JSON"
        if why is None:
            return _with_phase(info, p.with_name(p.name + ".phase"))
        if attempt < READ_ATTEMPTS - 1:
            time.sleep(READ_RETRY_DELAY)
    raise LockCorrupt(f"{p} exists but {why}; look at it before removing it")


def _with_phase(info: dict[str, Any], sidecar: pathlib.Path) -> dict[str, Any]:
    """The holder's current phase, if the sidecar belongs to this lock and can be read. The sidecar is only
    information: a missing, half-written or foreign one is ignored and the phase the lock was taken with
    stays. It never makes the lock look corrupt."""
    try:
        d = json.loads(_read_text(sidecar))
        if (
            isinstance(d, dict)
            and d.get("token") == info.get("token")
            and isinstance(d.get("phase"), str)
        ):
            info = dict(info, phase=d["phase"])
    except (OSError, ValueError):
        pass
    return info


def _write_phase_file(path: pathlib.Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")


def _remove_quietly(path: "str | os.PathLike[str]") -> None:
    try:
        os.remove(path)
    except OSError:
        pass


def status(path: pathlib.Path | None = None) -> dict[str, Any]:
    """{'state': 'free'|'live'|'stale'|'corrupt'|'unset', 'info': dict|None, 'path': str|None, 'detail': str}; `path` is another lock file."""
    try:
        path = lock_path() if path is None else path
    except StateDirUnset as e:
        return {"state": "unset", "info": None, "path": None, "detail": str(e)}
    try:
        info = read(path)
    except LockCorrupt as e:
        return {"state": "corrupt", "info": None, "path": str(path), "detail": str(e)}
    if info is None:
        return {"state": "free", "info": None, "path": str(path), "detail": "no lock file"}
    live = _alive(info)
    return {
        "state": "live" if live else "stale",
        "info": info,
        "path": str(path),
        "detail": describe(info, live),
    }


def legacy_status() -> dict[str, Any] | None:
    """status() of the older lock file, or None when this host has none to watch (legacy_lock_path)."""
    try:
        path = legacy_lock_path()
    except StateDirUnset:
        return None
    return None if path is None else status(path)


def statuses() -> list[dict[str, Any]]:
    """status() of the lock file, then of the older one when this host has one to watch."""
    legacy = legacy_status()
    return [status()] + ([] if legacy is None else [legacy])


EXIT = {"free": 0, "live": 1, "stale": 2}  # anything else (corrupt, unset) is 3


def describe(info: dict[str, Any], live: bool = True) -> str:
    pr = f" PR #{info['pr']}" if info.get("pr") else ""
    ph = f" phase {info['phase']}" if info.get("phase") else ""
    return (
        f"{info.get('kind', '?')} lock by {info.get('holder', '?')} ({info.get('tool', '?')}){pr}{ph}, "
        f"pid {info.get('pid')} on {info.get('host', '?')} since {info.get('started_at', '?')}; "
        f"{'process is running' if live else 'THE PROCESS IS GONE (stale)'}"
    )


# ---- the database's advisory lock -------------------------------------------------------------
_sessions: dict[
    str, Any
] = {}  # token -> the dedicated session (a libpq connection) that holds the advisory lock


def _app_name(tool: str, kind: str, phase: str = "") -> str:
    """`pgdt-lock <tool> <kind>` (and the phase, when there is one), cut to 63 bytes without splitting a character."""
    name = " ".join(x for x in (APP_NAME_PREFIX, tool, kind, phase) if x)
    name = "".join(c if c.isprintable() else "?" for c in name)
    return name.encode("utf-8")[:APP_NAME_MAX].decode("utf-8", errors="ignore")


def _dsn() -> str | None:
    """The DSN of the driver route, or None on the docker exec route (no lasting session there)."""
    from dt.db import client

    if client.no_database():  # declared no database: the file lock only, no host name is resolved
        print(
            "[db lock] no database is configured for this process; taking the file lock only",
            file=sys.stderr,
        )
        return None
    return client.dsn()


def _query(conn: Any, sql: str, params: tuple[object, ...] = ()) -> list[list[str | None]]:
    """The rows of one parameterised query on `conn`, values as the server's own text. A failure is LockUnusable."""
    from psycopg import pq

    res = conn.exec_params(sql.encode("utf-8"), [str(p).encode("utf-8") for p in params])
    if res.status != pq.ExecStatus.TUPLES_OK:
        raise LockUnusable(
            f"the database refused the lock query: {(res.error_message or b'').decode('utf-8', 'replace').strip()}"
        )
    rows: list[list[str | None]] = []
    for i in range(res.ntuples):
        row: list[str | None] = []
        for j in range(res.nfields):
            v = res.get_value(i, j)
            row.append(None if v is None else v.decode("utf-8"))
        rows.append(row)
    return rows


def _connect_session(dsn: str, app_name: str) -> Any:
    """A new dedicated session on `dsn` with its application_name set; LockUnusable when it cannot be had."""
    from psycopg import pq

    from dt.db import client

    try:
        conn = client._connect(dsn)
    except Exception as e:  # the driver's own error: say it as ours
        raise LockUnusable(f"the database cannot be reached for the lock: {e}") from e
    if conn.status != pq.ConnStatus.OK:
        msg = (conn.error_message or b"connection failed").decode("utf-8", "replace").strip()
        _close_session(conn)
        raise LockUnusable(f"the database cannot be reached for the lock: {msg}")
    try:
        _query(conn, "SELECT set_config('application_name', $1, false)", (app_name,))
    except BaseException:
        _close_session(conn)
        raise
    return conn


def _close_session(conn: Any) -> None:
    try:
        conn.finish()
    except Exception:
        pass


def _db_holder(conn: Any) -> dict[str, Any] | None:
    """Who holds the advisory lock, from pg_locks joined to pg_stat_activity; None when nobody (or the session is not visible)."""
    rows = _query(
        conn,
        "SELECT a.pid, a.application_name, a.backend_start, a.client_addr FROM pg_locks l "
        "JOIN pg_stat_activity a ON a.pid = l.pid "
        "WHERE l.locktype = 'advisory' AND l.granted AND l.objsubid = 1 "
        "AND l.classid = $1::bigint AND l.objid = $2::bigint ORDER BY a.backend_start LIMIT 1",
        (WRITE_LOCK_KEY >> 32, WRITE_LOCK_KEY & 0xFFFFFFFF),
    )
    if not rows:
        return None
    pid, app, since, addr = rows[0]
    return {"pid": pid, "application_name": app, "backend_start": since, "client_addr": addr}


def _describe_db_holder(h: dict[str, Any] | None) -> str:
    if h is None:
        return "its holder is not visible in pg_stat_activity"
    return (
        f"held by backend {h['pid']} ({h['application_name'] or 'no application_name'}) "
        f"from {h['client_addr'] or 'a local socket'} since {h['backend_start']}"
    )


def db_status() -> dict[str, Any]:
    """The database half: {'state': 'free'|'live'|'file-only'|'unusable', 'holder': dict|None, 'detail': str}.
    'file-only' is the docker exec route, which has no lasting session and so no advisory lock; 'unusable' is a driver
    route whose database cannot be reached."""
    try:
        dsn = _dsn()
    except (Exception, SystemExit) as e:
        return {"state": "unusable", "holder": None, "detail": f"no usable connection setting: {e}"}
    if dsn is None:
        return {
            "state": "file-only",
            "holder": None,
            "detail": "docker exec route: no lasting session, so only the lock file is taken",
        }
    conn = None
    try:
        conn = _connect_session(dsn, _app_name("status", "reader"))
        holder = _db_holder(conn)
    except LockError as e:
        return {"state": "unusable", "holder": None, "detail": str(e)}
    finally:
        if conn is not None:
            _close_session(conn)
    if holder is None:
        return {"state": "free", "holder": None, "detail": "no advisory lock held"}
    return {"state": "live", "holder": holder, "detail": _describe_db_holder(holder)}


def _close_all_sessions() -> None:
    """At exit: close every session still open (the server frees its advisory lock with it)."""
    for token in list(_sessions):
        _close_session(_sessions.pop(token))


atexit.register(_close_all_sessions)


# ---- taking and releasing -------------------------------------------------------------------
_held: dict[str, str] = {}  # token -> path, for this process


def _create_exclusive(p: pathlib.Path, text: str, tmp: pathlib.Path) -> None:
    """Put a COMPLETE lock file at `p`, or raise FileExistsError if there already is one."""
    tmp.write_text(text, encoding="utf-8")
    try:
        os.link(tmp, p)  # atomic, refuses an existing name, content already there
        return
    except FileExistsError:
        raise
    except PermissionError as err:
        if p.exists():
            raise FileExistsError(str(p)) from err
        raise
    except OSError:  # a filesystem without hard links: the older create-then-write
        pass
    fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)


def acquire(
    tool: str,
    kind: str = "writer",
    holder: str | None = None,
    pr: int | str | None = None,
    phase: str = "",
    timeout: float = 0.0,
    poll: float = 1.0,
) -> str:
    """Take the lock or raise. With timeout > 0 a LIVE holder is waited for up to that many seconds and
    then refused; a stale or corrupt lock is refused at once. Returns the token that releases it."""
    p = lock_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    token = uuid.uuid4().hex
    info = {
        "holder": holder or os.environ.get("PGDT_ROLE") or tool,
        "kind": kind,
        "tool": tool,
        "pr": pr,
        "phase": phase,
        "pid": os.getpid(),
        "process_started": process_marker(os.getpid()),
        "started_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "host": platform.node(),
        "token": token,
    }
    text = json.dumps(info, ensure_ascii=False, indent=1)
    tmp = p.with_name(f".{LOCK_NAME}.{token}.tmp")
    deadline = time.monotonic() + timeout
    try:
        while True:
            try:
                _create_exclusive(p, text, tmp)
            except FileExistsError as err:
                s = status()
                if s["state"] == "stale":
                    raise LockStale(
                        f"{p}: {s['detail']}. Not taking it over silently: if that process is really "
                        f"gone run `python -m dt.db.lock --break-stale {s['info']['pid']}`."
                    ) from err
                if s["state"] == "corrupt":
                    raise LockCorrupt(s["detail"]) from err
                if s["state"] == "free":
                    continue  # released between our attempt and the read: try again
                if time.monotonic() >= deadline:
                    raise LockHeld(
                        f"the development database is locked: {s['detail']}. {tool} refuses to run "
                        f"(waited {timeout:g}s)."
                    ) from err
                time.sleep(min(poll, max(0.05, deadline - time.monotonic())))
                continue
            # A checkout from before the rename takes the older file and never looks at this one: this lock is not
            # held while that one is. Ours is taken first, so two new processes still exclude each other by this file.
            legacy = legacy_status()
            if legacy is not None and legacy["state"] != "free":
                _retry(lambda: os.remove(p))
                if legacy["state"] == "stale":
                    raise LockStale(
                        f"{legacy['path']} (the lock's older name, which checkouts from before the rename take): {legacy['detail']}. "
                        f"Not taking it over silently: if that process is really gone run "
                        f"`python -m dt.db.lock --break-stale {legacy['info']['pid']}`."
                    )
                if legacy["state"] != "live":
                    raise LockCorrupt(
                        f"{legacy['path']} (the lock's older name): {legacy['detail']}"
                    )
                if time.monotonic() >= deadline:
                    raise LockHeld(
                        f"the development database is locked under the lock's older name {legacy['path']}: "
                        f"{legacy['detail']}. {tool} refuses to run (waited {timeout:g}s)."
                    )
                time.sleep(min(poll, max(0.05, deadline - time.monotonic())))
                continue
            # The database's own lock, beside the file: on the driver route only. A refusal removes the file this call made.
            session: Any = None
            db_holder: dict[str, Any] | None = None
            got = True
            try:
                dsn = _dsn()
                if dsn is not None:
                    session = _connect_session(dsn, _app_name(tool, kind, phase))
                    got = (
                        _query(
                            session, "SELECT pg_try_advisory_lock($1::bigint)", (WRITE_LOCK_KEY,)
                        )[0][0]
                        == "t"
                    )
                    if not got:
                        db_holder = _db_holder(session)
            except BaseException:
                if session is not None:
                    _close_session(session)
                _remove_quietly(p)
                raise
            if not got:
                _close_session(session)
                _retry(lambda: os.remove(p))
                if time.monotonic() >= deadline:
                    raise LockHeld(
                        f"the development database is locked (advisory lock {WRITE_LOCK_KEY}): "
                        f"{_describe_db_holder(db_holder)}. {tool} refuses to run (waited {timeout:g}s)."
                    )
                time.sleep(min(poll, max(0.05, deadline - time.monotonic())))
                continue
            if session is not None:
                _sessions[token] = session
            _held[token] = str(p)
            _remove_quietly(
                phase_path()
            )  # a leftover of a holder that died; ours is written on demand
            return token
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass


def set_phase(token: str, phase: str) -> None:
    """Record the phase of the lock this process holds (the gate moves through trial merge, contracts,
    merge and post-merge verify). Refuses if the file is no longer ours.

    The phase lives in a small file beside the lock, rewritten in place; the lock file itself is never
    renamed over. On Windows a rename over a file that a reader has open is refused whatever sharing the
    reader asked for, and a reader polling in a loop kept it open often enough that the holder's retries
    ran out (the flake of 2026-10-06, about 1 run in 20 under load). Writing a file in place while it is
    read is allowed, and a reader that catches it half-written ignores it (_with_phase). If the write
    still fails this raises LockError, and the caller must treat that as something to log, never as a
    reason to stop the work the lock protects."""
    info = read()
    if info is None or info.get("token") != token:
        raise LockError("the lock is no longer held by this process; refusing to rewrite it")
    path = phase_path()
    try:
        _retry(
            lambda: _write_phase_file(
                path, json.dumps({"token": token, "phase": phase}, ensure_ascii=False)
            )
        )
    except OSError as e:
        raise LockError(f"could not record phase {phase!r} in {path}: {e}") from e
    session = _sessions.get(token)
    if session is not None:
        _query(
            session,
            "SELECT set_config('application_name', $1, false)",
            (_app_name(str(info.get("tool", "")), str(info.get("kind", "")), phase),),
        )


def release(token: str) -> bool:
    """Remove the lock if, and only if, this token holds it. Idempotent. Returns True if it removed it.
    A remove that a concurrent reader blocks is retried; if it still fails the lock is left (and will read
    as stale once this process exits) and a line says so on stderr: releasing must not raise out of a
    `finally` that follows a merge."""
    _held.pop(token, None)
    session = _sessions.pop(token, None)
    if (
        session is not None
    ):  # the database half first: free the advisory lock, close the session, then the file
        try:
            _query(session, "SELECT pg_advisory_unlock($1::bigint)", (WRITE_LOCK_KEY,))
        except Exception as e:
            print(
                f"[db lock] could not unlock the advisory lock: {e}; closing its session frees it",
                file=sys.stderr,
            )
        _close_session(session)
    try:
        info = read()
    except (LockError, OSError):
        return False
    if info is None or info.get("token") != token:
        return False
    try:
        _retry(lambda: os.remove(lock_path()))
    except FileNotFoundError:
        _remove_quietly(phase_path())
        return False
    except OSError as e:
        print(
            f"[db lock] could not remove {lock_path()}: {e}; it will read as stale once this process ends",
            file=sys.stderr,
        )
        return False
    _remove_quietly(phase_path())
    return True


@contextlib.contextmanager
def hold(tool: str, **kw: Any) -> Iterator[str]:
    token = acquire(tool, **kw)
    try:
        yield token
    finally:
        release(token)


_process_token: dict[str, str] = {}


def acquire_for_process(tool: str, **kw: Any) -> str:
    """For a script that writes: take the lock once for the life of the process and release it at exit,
    including after an error. Idempotent. Refuses (SystemExit, with the lock's own description) instead of
    raising, because a script's refusal is its exit."""
    if "t" in _process_token:
        return _process_token["t"]
    try:
        t = acquire(tool, kind="writer", **kw)
    except LockError as e:
        raise SystemExit(f"[db lock] {e}") from e
    _process_token["t"] = t
    atexit.register(release, t)
    return t


def break_stale(pid: int | str) -> dict[str, Any]:
    """Remove a lock that is stale and names this pid: the lock file, or else the older one. Refuses a live lock or a different pid."""
    found = statuses()
    for s in found:
        if s["state"] == "stale" and int(s["info"]["pid"]) == int(pid):
            path = pathlib.Path(s["path"])
            os.remove(path)
            _remove_quietly(path.with_name(path.name + ".phase"))
            return s["info"]
    stale = [s for s in found if s["state"] == "stale"]
    if not stale:
        raise LockError(f"nothing to break: the lock is {found[0]['state']} ({found[0]['detail']})")
    raise LockError(f"the stale lock names pid {stale[0]['info']['pid']}, not {pid}")


def main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--break-stale", type=int, metavar="PID")
    a = ap.parse_args(argv)
    if a.break_stale is not None:
        try:
            info = break_stale(a.break_stale)
        except LockError as e:
            print(f"[db lock] {e}")
            return 3
        print(
            f"[db lock] removed the stale lock of pid {info['pid']} ({info.get('tool')}, since {info.get('started_at')})"
        )
        return 0
    found = statuses()
    for i, s in enumerate(found):
        older = " (older name, taken by checkouts from before the rename)" if i else ""
        print(
            f"[db lock] {s['state'].upper()}{older}: {s['detail']}"
            + (f"  [{s['path']}]" if s["path"] else "")
        )
    db = db_status()
    print(f"[db lock] DATABASE {db['state'].upper()}: {db['detail']}")
    db_exit = {"free": 0, "file-only": 0, "live": 1}.get(db["state"], 3)
    return max([EXIT.get(s["state"], 3) for s in found] + [db_exit])


if __name__ == "__main__":
    sys.exit(main())
