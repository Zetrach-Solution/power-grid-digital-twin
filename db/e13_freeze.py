"""The freeze of the Windows warehouse at T0 (to-do E13): the warehouse of record moves to the ESI server, under the service account
pgdt-svc, and the Windows copy, which keeps the NDA schema proprietary, becomes read-only for the warehouse, so there is exactly one
writer. It extends db/archive_warehouse.py's entry point, as the off-site copy and the development database do:

    python db/archive_warehouse.py freeze --check                     # report the state; writes nothing, takes no lock
    DT_DB_SUPERUSER=1 python db/archive_warehouse.py freeze --apply   # freeze: one transaction, then a new session reads it back
    DT_DB_SUPERUSER=1 python db/archive_warehouse.py freeze --undo    # reverse exactly what --apply did

--apply runs, in one transaction (BEGIN READ WRITE ... COMMIT, through dt/db):
  1. ALTER DATABASE <the warehouse> SET default_transaction_read_only = on: every new session, the superuser's included, starts
     read-only by default;
  2. ALTER ROLE dbt_runner NOLOGIN: dbt can no longer connect here (an existing session is not ended);
  3. COMMENT ON DATABASE <the warehouse> IS 'E13 freeze: T0 <UTC time>; <the reason> before=<JSON>', where the JSON records what the
     three held before (the database's own setting, the role's LOGIN, the comment), which is what --undo puts back.
A new session then reads the state back, and its default_transaction_read_only must be on; anything else is exit 1.

--undo, in one transaction that begins READ WRITE (the database's default is read-only by then), puts back exactly what the comment
recorded: the setting reset (or set to its earlier value), the role's LOGIN as it was, and the earlier comment (or none). By hand,
without this program, db/rollback/e13_freeze_before.sql does the same for the state the warehouse had before T0.

Both are idempotent: --apply on a frozen warehouse and --undo on one that is not frozen write nothing and exit 0. A freeze this
program did not make (the database's setting on without the comment), or a comment whose parts no longer all hold, is refused
rather than guessed at (--undo still reverses the latter, from what its comment recorded). --apply also refuses when a role carries its own default_transaction_read_only setting of off (in
this database or in all), since the freeze would not bind that role.

The guards are dt/db's: --apply and --undo need the superuser opt-in DT_DB_SUPERUSER=1 (logged by dt/db), refuse the frozen baseline
as db/apply_migrations.py does (client.refuse_frozen_target with force=True: changing a database's settings is a write whether or
not a switch is set), and take the database lock (dt/db/lock) for the life of the process. --check reads as the session's own role
and refuses the frozen baseline too; it is not the warehouse. Every statement goes through client.text, composed with psycopg.sql.

The setting is a session default, not a lock: a session may SET default_transaction_read_only = off, or BEGIN READ WRITE, for
itself. A research session working on proprietary or exp_estimation does exactly that (RUNBOOK, "Freezing the Windows warehouse");
that is a rule, not a control.

Exit codes: 0 done, or nothing to do (--check: frozen, or not frozen); 1 refused or failed (--check: partly frozen).
"""
import argparse
import datetime as dt
import json
import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from dt.db import client  # noqa: E402
from dt.db import lock as _dblock  # noqa: E402  (a change of the database's settings excludes the gate and other writers)

ROLE = "dbt_runner"                                   # dbt's login role (db/migrate_030), NOLOGIN while frozen
SETTING = "default_transaction_read_only"
MARKER = "E13 freeze:"                                # what a comment this program wrote starts with
REASON = ("the warehouse of record moved to the ESI server (pgdt-svc); this copy keeps the proprietary schema and is read-only for the "
          "warehouse, so there is exactly one writer (to-do E13).")
BEFORE = " before="                                   # what precedes the JSON of the state before the freeze, at the comment's end

# The state, read in one fixed statement as one line of JSON. Each call of client.text is a new session, so `session` is what a new
# session gets: the database's setting, unless the role has its own.
STATE_SQL = """
SELECT json_build_object(
  'database', d.datname,
  'read_only', (SELECT split_part(c, '=', 2) FROM pg_db_role_setting s, unnest(s.setconfig) AS c
                 WHERE s.setdatabase = d.oid AND s.setrole = 0 AND split_part(c, '=', 1) = 'default_transaction_read_only'),
  'overrides', (SELECT coalesce(json_agg(json_build_object('role', r.rolname, 'value', split_part(c, '=', 2),
                                                           'all_databases', s.setdatabase = 0) ORDER BY r.rolname), '[]'::json)
                  FROM pg_db_role_setting s JOIN pg_roles r ON r.oid = s.setrole, unnest(s.setconfig) AS c
                 WHERE s.setdatabase IN (0, d.oid) AND split_part(c, '=', 1) = 'default_transaction_read_only'),
  'login', (SELECT rolcanlogin FROM pg_roles WHERE rolname = 'dbt_runner'),
  'comment', shobj_description(d.oid, 'pg_database'),
  'session', current_setting('default_transaction_read_only'),
  'others', (SELECT count(*) FROM pg_stat_activity a
              WHERE a.datname = d.datname AND a.pid <> pg_backend_pid() AND a.backend_type = 'client backend')
)::text
FROM pg_database d WHERE d.datname = current_database()
"""
OFF = {"off", "false", "no", "0"}                     # the spellings Postgres takes for a boolean false


def stop(message):
    sys.exit(f"[e13 freeze] {message}")


def read_state():
    """The state as a dict: database, read_only (the database's own setting, or None), overrides, login (dbt_runner's, None when the
    role is absent), comment, session (a new session's default) and others (the other client sessions on the database)."""
    out = client.text(STATE_SQL)
    try:
        state = json.loads(out)
    except ValueError:
        stop(f"the state could not be read (no JSON in {out[:80]!r})")
    if state.get("database") != client.DEFAULT_DB:
        stop(f"the session is on the database {state.get('database')!r}, not the warehouse's {client.DEFAULT_DB!r}; nothing was written")
    return state


def ours(state):
    """True when the database's comment is one this program wrote."""
    return (state.get("comment") or "").startswith(MARKER)


def recorded(state):
    """The state before the freeze, from the comment --apply wrote: {read_only, login, comment}."""
    text = state["comment"]
    try:
        before = json.loads(text[text.index(BEFORE) + len(BEFORE):])
    except ValueError:
        stop("the freeze comment does not end with the state before it, so it cannot be undone exactly; "
             "db/rollback/e13_freeze_before.sql restores the state before T0 by hand")
    if not isinstance(before, dict) or set(before) != {"read_only", "login", "comment"}:
        stop("the freeze comment's record of the state before it is not {read_only, login, comment}; nothing was written")
    return before


def t0_of(state):
    """The T0 the freeze comment gives, or ''."""
    text = state.get("comment") or ""
    head = text[len(MARKER):].strip()
    return head.split(";", 1)[0].removeprefix("T0 ").strip() if ours(state) else ""


def missing(state):
    """What of the freeze does not hold, as phrases; [] when it all holds."""
    out = []
    if state.get("read_only") != "on":
        out.append(f"the database's {SETTING} is {state.get('read_only') or 'not set'}, not on")
    if state.get("login") is True:
        out.append(f"the role {ROLE} can log in")
    if state.get("session") != "on":
        out.append(f"a new session's {SETTING} is {state.get('session')}, not on")
    return out


def verdict(state):
    """('frozen' | 'not frozen' | 'partly frozen', why)."""
    gaps = missing(state)
    if ours(state):
        return ("frozen", f"T0 {t0_of(state)}") if not gaps else ("partly frozen", "the freeze comment is there, but " + "; ".join(gaps))
    if state.get("read_only") == "on":                # a role may be NOLOGIN for other reasons; a read-only database is a freeze
        return "partly frozen", f"the database's {SETTING} is on with no freeze comment"
    return "not frozen", ""


def report(state):
    say = print
    say(f"database: {state['database']}")
    say(f"  {SETTING}, the database's own setting: {state.get('read_only') or 'not set'}; a new session's: {state.get('session')}")
    login = state.get("login")
    say(f"  role {ROLE}: {'absent' if login is None else 'LOGIN' if login else 'NOLOGIN'}")
    for o in state.get("overrides") or []:
        say(f"  role {o['role']} has its own {SETTING} = {o['value']} ({'in all databases' if o.get('all_databases') else 'in this one'})")
    say(f"  comment: {state.get('comment') or 'none'}")
    say(f"  other client sessions on the database: {state.get('others', 0)} (each keeps its own default until it reconnects)")


def composed(db, read_only, login, comment):
    """BEGIN READ WRITE; the three statements that set the database's setting, the role's LOGIN and the comment; COMMIT. `read_only`
    None resets the setting; `login` None leaves the role alone (it is absent); `comment` None removes the comment."""
    from psycopg import sql

    name = sql.Identifier(db)
    parts = [sql.SQL("BEGIN READ WRITE")]
    parts.append(sql.SQL("ALTER DATABASE {} RESET default_transaction_read_only").format(name) if read_only is None else
                 sql.SQL("ALTER DATABASE {} SET default_transaction_read_only = {}").format(name, sql.Literal(read_only)))
    if login is not None:
        parts.append(sql.SQL("ALTER ROLE {} {}").format(sql.Identifier(ROLE), sql.SQL("LOGIN" if login else "NOLOGIN")))
    parts.append(sql.SQL("COMMENT ON DATABASE {} IS {}").format(name, sql.SQL("NULL") if comment is None else sql.Literal(comment)))
    parts.append(sql.SQL("COMMIT"))
    return sql.SQL("; ").join(parts) + sql.SQL(";")


def writer_guards():
    """The superuser opt-in, the frozen-baseline refusal and the lock, in that order, before anything is read or written."""
    if os.environ.get(client.SUPERUSER_ENV) != "1":
        stop(f"--apply and --undo change a database setting and a role: set {client.SUPERUSER_ENV}=1 for this run (dt/db logs it); "
             "nothing was written")
    client.refuse_frozen_target(force=True)       # never the frozen baseline, whatever DT_DB_CONTAINER says
    _dblock.acquire_for_process("e13_freeze")     # the gate and other writers are excluded until the process ends


def apply(now=None):
    writer_guards()
    state = read_state()
    kind, why = verdict(state)
    if kind == "frozen":
        print(f"already frozen ({why}); nothing was written")
        return 0
    if ours(state):
        stop(f"{why}: run --undo first, then --apply; nothing was written")
    against = [o for o in state.get("overrides") or [] if str(o.get("value", "")).lower() in OFF]
    if against:
        stop("the freeze would not bind " + ", ".join(f"role {o['role']} ({SETTING} = {o['value']} of its own)" for o in against)
             + ": clear that role's own setting first, or decide otherwise; nothing was written")
    before = {"read_only": state.get("read_only"), "login": state.get("login"), "comment": state.get("comment")}
    t0 = (now or dt.datetime.now(dt.UTC)).astimezone(dt.UTC).isoformat(timespec="seconds")
    comment = f"{MARKER} T0 {t0}; {REASON}{BEFORE}{json.dumps(before, sort_keys=True, separators=(',', ':'))}"
    client.text(composed(state["database"], "on", None if before["login"] is None else False, comment))
    after = read_state()                          # a new session
    kind, why = verdict(after)
    if kind != "frozen":
        stop(f"the freeze did not take: {why}")
    report(after)
    print(f"frozen at T0 {t0}: new sessions start read-only and {ROLE} "
          f"{'cannot log in' if before['login'] is not None else 'is absent'}; {after.get('others', 0)} other session(s) still "
          "connected keep their own default until they reconnect")
    return 0


def undo():
    writer_guards()
    state = read_state()
    kind, why = verdict(state)
    if not ours(state):
        if kind == "not frozen":
            print("not frozen; nothing was written")
            return 0
        stop(f"{why}, but no freeze comment of this program records what was there before, so nothing can be undone exactly; "
             "db/rollback/e13_freeze_before.sql restores the state before T0 by hand; nothing was written")
    before = recorded(state)
    client.text(composed(state["database"], before["read_only"], before["login"], before["comment"]))
    after = read_state()                          # a new session
    now = {"read_only": after.get("read_only"), "login": after.get("login"), "comment": after.get("comment")}
    if now != before:
        stop(f"the undo did not restore the state before the freeze: {now} is not {before}")
    report(after)
    print(f"undone: the freeze of T0 {t0_of(state)} is reversed, and the state before it is back")
    return 0


def check():
    if client.refuse_frozen_target():             # an allowed frozen read is still not the warehouse
        stop("the frozen baseline is not the warehouse; nothing to check")
    state = read_state()
    report(state)
    kind, why = verdict(state)
    print(f"{kind}" + (f": {why}" if why else ""))
    return 1 if kind == "partly frozen" else 0


def main(argv=None, now=None):
    ap = argparse.ArgumentParser(prog="archive_warehouse.py freeze", description=__doc__.split("\n")[0])
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="report the state; writes nothing")
    mode.add_argument("--apply", action="store_true", help="freeze (needs DT_DB_SUPERUSER=1)")
    mode.add_argument("--undo", action="store_true", help="reverse the freeze exactly (needs DT_DB_SUPERUSER=1)")
    args = ap.parse_args(argv)
    if args.apply:
        return apply(now)
    if args.undo:
        return undo()
    return check()
