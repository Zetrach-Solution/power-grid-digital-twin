#!/usr/bin/env python3
"""Apply schema migrations and record them, so a database can be reproduced (2026-07-20).

Background (modernisation review P2-6): db/migrate_*.sql existed as files with no record of which had been applied, so nothing
  guaranteed that a new environment reached the same state. This script is the only way a migration is applied.

Usage:
  python db/apply_migrations.py --status    # what is applied and what is not (the default)
  python db/apply_migrations.py --apply     # apply the unapplied ones, in order
  python db/apply_migrations.py --verify    # detect an edit of an applied file (sha256 comparison)
  python db/apply_migrations.py --repair    # realign recorded digests to db/checksum_repairs.txt (one transaction, never the frozen baseline)

Checksum repair (Flyway's `repair`): an applied file may be edited only where no statement changes (a comment, the text of a message), after review, and
with a line in db/checksum_repairs.txt (`version|old_sha16|new_sha16|reason`). Until --repair runs, --verify and --status show that version as
"repair pending" and --verify exits 1; a difference the ledger does not explain stays tampering. The decisions are in db/migration_txn.py.

Rules:
  - File name migrate_<version>_<description>.sql, the version three digits with leading zeros.
  - An applied file is not edited (a change of content is a new number); the checksum repair above is the one exception.
  - Write it idempotent (CREATE TABLE IF NOT EXISTS, ON CONFLICT DO NOTHING and the like).
  - A version listed in db/SEALED.txt is **never applied** (sealed; --apply refuses it).

Gaps in the numbering (recorded 2026-08-05): 007, 011 and 012 exist nowhere in this repository's history. They were used in
  the workflow before the move and never brought over. A gap is normal and must not be filled (filling one breaks the rule
  that the order of application is the order of the numbers, and an existing database and a new one would apply in different orders).
"""
import glob
import hashlib
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import migration_txn  # one transaction per file with its ledger row (see that module)

# ★For the frozen baseline and reproductions: the database container is set by an environment variable (the default is the current development database).
#   A reproduction on the frozen baseline names its container in DT_DB_CONTAINER (the host setting PGDT_FROZEN_CONTAINER_NAME).
from dt.db import container as _resolve_db_container
from dt.db.client import database as _database

_DB_CONTAINER = _resolve_db_container()



ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_MODES = [m for m in ("--apply", "--repair", "--verify") if m in sys.argv]   # one mode a run: --apply with --repair would leave which ran first to chance
if len(_MODES) > 1:
    print(f"[FATAL] one mode at a time, not {' '.join(_MODES)}")
    sys.exit(2)
MODE = _MODES[0] if _MODES else "--status"

# ★The seal ledger (2026-08-05). 013 is the incident of 2026-07-28 itself, and --status listed it as "not applied: apply with
#   --apply": the tool was offering to repeat the incident. The seals live in a ledger file, and without the ledger --apply
#   refuses to run at all. Deleting the file must never be a way to remove a seal (fail-closed).
def _load_sealed():
    p = os.path.join(ROOT, "db", "SEALED.txt")
    if not os.path.exists(p):
        if MODE in ("--apply", "--repair"):   # --repair writes the ledger too, so it fails closed the same way
            print("[FATAL] db/SEALED.txt (the seal ledger) is missing. --apply does not run until it is restored.\n"
                  "        git checkout db/SEALED.txt brings it back. Deleting the ledger never removes a seal, by design.\n"
                  "        (--repair refuses as well.)")
            sys.exit(1)
        return None   # status and verify only read, so they warn and go on
    sealed = {}
    for line in open(p, encoding="utf-8"):
        line = line.strip()
        if line and not line.startswith("#") and "|" in line:
            v, reason = line.split("|", 1)
            sealed[v.strip()] = reason.strip()
    return sealed

SEALED = _load_sealed()

# The checksum repair ledger (db/migration_txn.py, "checksum repair"). A missing file is an empty ledger, so an edit it does not explain reads as tampering;
# a malformed file stops every mode, since --verify would otherwise misread a pending repair.
def _load_repairs():
    p = os.path.join(ROOT, "db", "checksum_repairs.txt")
    if not os.path.exists(p):
        return {}
    try:
        return migration_txn.parse_repairs(open(p, encoding="utf-8").read())
    except ValueError as e:
        print(f"[FATAL] db/checksum_repairs.txt: {e}")
        sys.exit(1)

REPAIRS = _load_repairs()

def psql(sql, fetch=True, stdin=None, flags=()):
    cmd = ["docker","exec","-i",_DB_CONTAINER,"psql","-U","postgres","-d",_database(_DB_CONTAINER),"-v","ON_ERROR_STOP=1"]
    cmd += ["-tA","-F","|","-c",sql] if stdin is None else list(flags)
    p = subprocess.run(cmd, input=stdin, capture_output=True)
    if p.returncode:
        print("SQL ERR:", p.stderr.decode("utf-8","replace")[:500]); sys.exit(1)
    out = p.stdout.decode("utf-8","replace").strip()
    return [l.split("|") for l in out.splitlines() if l] if fetch else out

def sha(path):
    # ★2026-08-05: line endings are normalised before comparing. *.sql has the text attribute, so the same commit checks out
    #   as CRLF or LF depending on the checkout settings. On raw bytes, "suspected tampering" would light up with the line-ending
    #   setting, and a tamper alarm that raises false alarms is ignored on the day it is real.
    return hashlib.sha256(open(path,"rb").read().replace(b"\r\n", b"\n")).hexdigest()[:16]

files = sorted(glob.glob(f"{ROOT}/db/migrate_*.sql"))
def ver(f):
    m = re.search(r"migrate_(\d+)_", os.path.basename(f))
    return m.group(1) if m else "???"

# No ledger yet: run migrate_000 first (bootstrap)
has = psql("SELECT to_regclass('metadata.schema_migrations') IS NOT NULL")
if has and has[0][0] != "t":
    boot = [f for f in files if ver(f) == "000"]
    if boot:
        print("[bootstrap] creating the ledger ...")
        psql("", fetch=False, stdin=open(boot[0],"rb").read())

applied = {r[0]: (r[1], r[2]) for r in psql("SELECT version, filename, coalesce(sha256,'') FROM metadata.schema_migrations")}

if SEALED is None:
    print("★warning: db/SEALED.txt (the seal ledger) is missing, so --apply will refuse. Restore it with git checkout db/SEALED.txt.")

print(f"{'ver':>4} {'state':<10} {'sha (now)':<18} file")
todo = []
for f in files:
    v, s, b = ver(f), sha(f), os.path.basename(f)
    if SEALED and v in SEALED:
        st = "sealed" if v not in applied else "applied, sealed"
        print(f"{v:>4} {st:<10} {s:<18} {b}\n{'':>15}└ {SEALED[v]}")
        continue
    note = ""
    if v in applied:
        state = migration_txn.checksum_state(applied[v][1], s, REPAIRS.get(v))
        st = {migration_txn.APPLIED: "applied", migration_txn.PENDING: "★repair pending", migration_txn.TAMPERED: "★tampered?"}[state]
        if state == migration_txn.PENDING:   # recorded old, file new, and the ledger names both: a reviewed edit waiting for --repair
            note = f"\n{'':>15}└ records {applied[v][1]}; db/checksum_repairs.txt: {REPAIRS[v][2]}. Run --repair."
    else:
        st = "not applied"; todo.append((v, f, s, b))
    print(f"{v:>4} {st:<10} {s:<18} {b}{note}")

if MODE == "--verify":
    current = {ver(f): sha(f) for f in files}
    states = {v: migration_txn.checksum_state(rs, current.get(v), REPAIRS.get(v)) for v, (fn, rs) in applied.items()}
    bad = sorted(v for v, st in states.items() if st == migration_txn.TAMPERED)
    pending = sorted(v for v, st in states.items() if st == migration_txn.PENDING)
    print(f"\nTampering detected: {bad if bad else 'none'}")
    if pending:   # not tampering, and not clean either: exit 1 until --repair has run, so nobody forgets it
        print(f"Checksum repair pending (db/checksum_repairs.txt explains the edit; run --repair): {pending}")
    sys.exit(1 if bad or pending else 0)


def _repair():
    """--repair: move each recorded digest the ledger names from old to new, all in one transaction or none (the rules: db/migration_txn.py). Called
    only after the frozen-baseline refusal and with the lock held."""
    if not REPAIRS:
        print("\n[repair] db/checksum_repairs.txt lists no version: nothing to repair")
        sys.exit(0)
    recorded = {r[0]: r[1] for r in psql("SELECT version, coalesce(sha256,'') FROM metadata.schema_migrations")}   # read again under the lock
    current = {ver(f): sha(f) for f in files}
    updates, skipped, refusals = migration_txn.repair_plan(REPAIRS, recorded, current, sealed=SEALED or {})
    for v, why in skipped:
        print(f"[repair] {v}: skipped, {why}")
    if refusals:
        print("\n[refuse] --repair changes nothing while any ledger line does not hold:")
        for r in refusals:
            print(f"  {r}")
        sys.exit(1)
    if not updates:
        print("\n[repair] nothing to move")
        sys.exit(0)
    flags, stream = migration_txn.repair_stream(updates)
    psql("", fetch=False, stdin=stream, flags=flags)
    after = {r[0]: r[1] for r in psql("SELECT version, coalesce(sha256,'') FROM metadata.schema_migrations")}
    for v, old, new in updates:
        print(f"[repair] {v}: {old} -> {new}" + ("" if after.get(v) == new else f"  ★ but the database now records {after.get(v)}") + f"  ({REPAIRS[v][2]})")
    wrong = [v for v, _, new in updates if after.get(v) != new]
    print(f"\n[repair] {len(updates) - len(wrong)} of {len(updates)} moved in one transaction" + (f"; ★ not as planned: {wrong}" if wrong else ""))
    sys.exit(1 if wrong else 0)


if MODE == "--apply" and not todo:
    print("\nNothing to apply (up to date)"); sys.exit(0)
if MODE in ("--apply", "--repair"):
    sys.path.insert(0, ROOT)
    from dt.db import client as _dbclient
    from dt.db import lock as _dblock  # a migration excludes the gate and other writers (IWA-150)
    _dbclient.refuse_frozen_target(_DB_CONTAINER, force=True)   # never the frozen baseline, whatever DT_DB_CONTAINER says
    _dblock.acquire_for_process("apply_migrations")
    # --repair: the same refusal and the same lock as --apply, then the repair alone (it exits)
    if MODE == "--repair":
        _repair()
    for v, f, s, b in todo:
        if SEALED and v in SEALED:   # a sealed version never enters todo; this is the second floor
            print(f"\n[refuse] {b} is sealed: {SEALED[v]}"); sys.exit(1)
        print(f"\n[apply] {b} ...", flush=True)
        flags, stream, recorded = migration_txn.stream_for(open(f,"rb").read(), v, b, s)
        psql("", fetch=False, stdin=stream, flags=flags)
        if not recorded:   # a file with its own transaction control (or a statement that cannot sit in one): the row follows it
            psql(migration_txn.ledger_sql(v, b, s).rstrip().rstrip(";"), fetch=False)
        print(f"  -> recorded ({s})")
    print("\nDone")
else:
    print(f"\n{len(todo)} not applied" + (": --apply applies them" if todo else ""))
