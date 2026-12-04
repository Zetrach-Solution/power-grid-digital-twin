#!/usr/bin/env python3
"""Apply the publication database's migrations (db/pub/migrate_pub_*.sql) to the container named by DT_PUB_CONTAINER (default pgdt_pub).

    python db/pub/apply_pub.py --status     # one line per migration: applied or not (the default; reads only)
    ALLOW_DB_WRITE=1 python db/pub/apply_pub.py --apply   # apply the missing ones, in order, each recorded with its sha256 (refused without the opt-in)
    python db/pub/apply_pub.py --verify     # exit 1 if an applied file differs from what was recorded

Each migration runs with psql -1 (one transaction) and its schema_migrations record is in the same input, so a failure partway leaves neither the
tables nor the record, and the re-run starts clean.
It never touches the development database: it refuses the warehouse container by either of its names (dt/db/retired_names.py) and the
frozen baseline by the name this host gives it (the host setting PGDT_FROZEN_CONTAINER_NAME), and each migration also
refuses to run in a database that is not called pgdt_pub. The administrative role is DT_PUB_ADMIN_USER (default: the container's own superuser).
"""
import argparse
import hashlib
import os
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from dt.core import seal  # noqa: E402
from dt.db import retired_names  # noqa: E402

REFUSED = (*sorted(retired_names.names_of("pgdt-db")), *sorted(retired_names.frozen_names()))
DATABASE = "pgdt_pub"
# The role that applies migrations and dumps is a named setting, not a literal in a command (governance/superuser_literal_debt.txt may not gain a line).
# The pub container is created with the superuser postgres, which is the default.
ADMIN = os.environ.get("DT_PUB_ADMIN_USER", "postgres")


def files():
    return sorted(HERE.glob("migrate_pub_*.sql"))


def version_of(path):
    """migrate_pub_001_schemas_roles.sql -> pub_001"""
    return "pub_" + path.stem.split("_")[2]


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def line_end_hashes(data):
    """{"LF": sha256, "CRLF": sha256} of the same content with LF and with CRLF line ends. One file read in a Windows checkout (core.autocrlf) and in an LF one
    has the same content and these two hashes; `apply_pub` records the hash of the bytes on disk, so a database built from either can be read from the other."""
    lf = data.replace(b"\r\n", b"\n")
    return {"LF": hashlib.sha256(lf).hexdigest(), "CRLF": hashlib.sha256(lf.replace(b"\n", b"\r\n")).hexdigest()}


def recorded_form(recorded, path):
    """How the recorded sha256 matches the file: "disk" (the bytes as they are), "LF" or "CRLF" (the same content with those line ends), None (it does not match:
    the content differs). The one rule of `--verify` and of the restore drill (db/pub/restore_drill.py)."""
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() == recorded:
        return "disk"
    return next((form for form, h in line_end_hashes(data).items() if h == recorded), None)


def container():
    name = os.environ.get("DT_PUB_CONTAINER", "pgdt_pub")
    if name in REFUSED or not name.startswith(("pgdt_pub", "pgdt_pub_")):
        sys.exit(f"refusing container {name!r}: this tool serves the publication database only (a container named pgdt_pub*)")
    return name


def refuse_if_sealed(run, name=None):
    """Stop if `run` is sealed (dt/core/seal.py). A sealed run is the one the API serves and never changes, its words included; every loader calls this before it writes or
    rolls back, so a load into a sealed run is refused. Unseal first with `seal_run.py --rollback`, which also takes the run out of service. A dry run may read a sealed run."""
    if not seal.RUN_ID.fullmatch(str(run)):
        sys.exit(f"refusing run id {run!r}: letters, digits, dot, underscore and hyphen only, 1 to 64 characters")
    count = psql(name or container(), f"SELECT count(*) FROM metadata.build_definition WHERE run_id = '{run}' AND name = '{seal.SEAL_NAME}' AND value = '{run}'").strip()
    if count != "0":
        sys.exit(f"run {run} is sealed: it is the run the API serves, and a sealed run does not change. Unseal it first (seal_run.py --rollback), which takes it out of service, "
                 "then load, then seal again after the acceptance.")


READ_ONLY_ENV = "PGDT_PUB_READ_ONLY"                                           # "1" in the environment: every psql call of this process is a read-only session
READ_ONLY_OPTIONS = "PGOPTIONS=-c default_transaction_read_only=on"             # given to the container with -e: `docker exec` does not pass the host's PGOPTIONS (2026-10-28)


def psql(name, sql=None, data=None, single_transaction=False, read_only=None, params=None):
    """Run SQL in the container. `sql` is a -c string; `data` is bytes sent on stdin (-f -); with single_transaction the whole stdin is one transaction.
    `params` (a sequence for %s, a mapping for %(name)s) are bound into `sql` by dt.db.bind, the binding dt/db uses for its own routes; a value is never written into the SQL by hand.
    `read_only` True starts the session read-only INSIDE the container (default_transaction_read_only = on, set through PGOPTIONS given to `docker exec -e`), so the server refuses
    an INSERT, UPDATE, DELETE or DDL in it; None (the default) follows PGDT_PUB_READ_ONLY=1 in the environment, which an Operator sets for a slot whose GO says read-only. It stops an
    accident, not an author: a script can still say BEGIN READ WRITE or SET it off. It is not the default for a loader's dry run, which rehearses its writes inside a transaction that it
    rolls back and so needs a session that may write."""
    read_only = os.environ.get(READ_ONLY_ENV) == "1" if read_only is None else read_only
    if params is not None:
        if sql is None:
            raise ValueError("params are bound into a -c statement, not into stdin")
        from dt import db
        sql = db.bind(sql, params)
    cmd = ["docker", "exec", "-i"] + (["-e", READ_ONLY_OPTIONS] if read_only else []) + [name, "psql", "-U", ADMIN, "-d", DATABASE, "-X", "-At", "-v", "ON_ERROR_STOP=1"]
    if sql is not None:
        cmd += ["-c", sql]
    else:
        cmd += (["-1"] if single_transaction else []) + ["-f", "-"]
    r = subprocess.run(cmd, input=data, capture_output=True, timeout=600)
    if r.returncode != 0:
        sys.exit(f"psql failed ({r.returncode}): {r.stderr.decode('utf-8', 'replace')[-2000:]}")
    return r.stdout.decode("utf-8")


def migration_input(path):
    """The migration followed by its own record: run together in one transaction, so the record exists exactly when the migration took effect."""
    v = version_of(path)
    record = f"\nINSERT INTO metadata.schema_migrations(version, filename, sha256) VALUES ('{v}', '{path.name}', '{sha256(path)}');\n"
    return path.read_bytes() + record.encode("utf-8")


def applied(name):
    if psql(name, "SELECT to_regclass('metadata.schema_migrations') IS NOT NULL").strip() != "t":
        return {}
    rows = psql(name, "SELECT version || '|' || sha256 FROM metadata.schema_migrations").splitlines()
    return dict(r.split("|") for r in rows if r)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--status", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--verify", action="store_true")
    args = ap.parse_args(argv)
    name = container()
    if args.apply and os.environ.get("ALLOW_DB_WRITE") != "1":
        sys.exit("refusing --apply: it writes to the publication database. Set ALLOW_DB_WRITE=1 to opt in.")
    done = applied(name)
    bad = 0
    for p in files():
        v = version_of(p)
        if v in done:
            form = recorded_form(done[v], p)
            note = "" if form == "disk" else f"  (recorded with {form} line ends; same content)" if form else "  CHANGED since it was applied"
            print(f"{v}: applied{note}")
            bad += 0 if form else 1
        else:
            print(f"{v}: not applied")
            if args.apply:
                psql(name, data=migration_input(p), single_transaction=True)
                print(f"{v}: applied now")
    if args.verify and bad:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
