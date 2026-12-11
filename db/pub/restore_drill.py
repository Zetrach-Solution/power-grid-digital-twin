#!/usr/bin/env python3
"""Restore drills of the publication database's and Keycloak's backups: open the newest archive, restore it into a throwaway container, count what came back, time every step.

    python db/pub/restore_drill.py [--archive FILE] [--stage DIR] [--env-file FILE] [--rehearse-pending]   # the publication database (DT_PUB_CONTAINER)
    python db/pub/restore_drill.py --keycloak STACK [--archive FILE] [--stage DIR] [--env-file FILE]       # Keycloak's PostgreSQL of a stack (prd)
    python db/pub/restore_drill.py --pgbackrest STANZA --container NAME [--env-file FILE] [--rehearse-handover]   # the warehouse of record's pgBackRest repository (pgdt-db)
    python db/pub/restore_drill.py --restic airflow [--env-file FILE]                                          # a small store's restic repository (pgdt_airflow_db)

A backup nobody has restored is a hope. This does RUNBOOK.md's "Restore" end to end and says how long it took, so the recovery time is measured, not guessed, and how
old the archive was, so the recovery point is too. It runs on any host that takes the backups (the WSL account, the production account pgdt-prd of ESI): the archive
folder and the key file are the backups' own host settings (dt/paths.py), the running database is the one the backup reads (DT_PUB_CONTAINER, as archive_pub.py; for
Keycloak the container of the stack's compose labels, as archive_keycloak.py finds it), and docker and 7-Zip are the ones on PATH (7zz on ESI; DOCKER_HOST names a
rootless daemon). The publication database:
  1. open the archive with the key (7-Zip), into a staging folder;
  2. check the dump's sha256 against manifest.json;
  3. start a container from the image the manifest names (pgdt_pub_drill: labelled pgdt.throwaway=true, no network, no published port, only its own anonymous data
     volume), create the roles from roles.sql, pg_restore the dump;
  4. read the migrations the restored database records and compare them with manifest.json and with the files in this repository (`apply_pub --verify`'s rule);
     migrations written after the archive are information only: a recovery would apply them next with apply_pub --apply;
  5. count the rows of every table in the four schemas, here and in the running pgdt_pub (read-only). A table missing here, or more rows here than there, fails;
     fewer rows here is information only: the live database may have been loaded since the archive was taken.
With --rehearse-pending, and only when the restore came back whole, the migrations written after the archive are then rehearsed on the drill copy: the step
a recovery or a live apply takes next. The Lead's GO for a live apply names the sha256 printed here.
  6. apply them with apply_pub.py's own --apply, run as its own process with DT_PUB_CONTAINER=pgdt_pub_drill;
  7. run apply_pub --apply again, which must apply nothing, and each file again on its own in one transaction, which its guard may refuse; after either, the
     drill copy's state (STATE_SQL: catalogue, grants, row counts, the contents of the metadata and tenancy tables, the migration records) must be unchanged;
  8. run apply_pub --verify on the drill copy;
  9. run each migration's own checks, when it has any: rehearse_pub_NNN.sql beside the migration, as the administrative role in one transaction that is rolled
     back, followed in that transaction by the API statements that read what the migration made (API_READS), each under the role that serves it;
 10. print each applied file's sha256 (the bytes on disk, which apply_pub records, and the LF bytes of the git blob) and the live command, which it does not run.
Keycloak's database (--keycloak STACK, a stack whose store is PostgreSQL; the identity's compose file names the database, its user and its image):
  1. open only keycloak.dump and manifest.json of the newest <STACK>-<stamp>.7z with the key (the JSON files of the export, which hold names and e-mail addresses,
     are never written out), and check the dump's sha256 against manifest.json;
  2. start pgdt_kc_drill from the image of the stack's database service, as the publication database's drill copy is started, and pg_restore the dump;
  3. count the rows of every table of the restored copy and of the running database, in read-only sessions on both: the realm pgdt must be there, the tables of
     realms, clients, users and credentials must hold rows, and the realm's users and clients must be the counts the archive's own export recorded. A difference
     from the running database is information only (accounts invited or removed since the archive). Nothing but table names and counts is read or printed.
     No Keycloak server is started against the copy.
The warehouse of record (--pgbackrest STANZA --container NAME, decision 0062; the unit pgdt-restore-drill of the ESI account pgdt-svc, monthly):
  1. refuse unless the free space on Docker's data root is at least 1.2 times the newest backup's database size, read from `pgbackrest info` in the live container;
  2. start pgdt_wh_drill from the live container's own image: labelled pgdt.throwaway=true, --network none, no published port, an anonymous data volume, the live
     repository volume mounted read-only, the cipher key by environment name;
  3. `pgbackrest --type=default --archive-mode=off restore`: a recovery to the end of the archive, as a disaster restore does (the server promotes itself
     there; pgBackRest refuses --target-action without a target); then
     start the server with shared_buffers=2GB and wait for the promotion; archive_mode stays off in the copy, so the drill can never write WAL into the live
     stanza. Should a psql call in the copy fail, the tail of its server log is printed first, so the failure names its cause;
  4. verify: the last replayed transaction is not later than the copy's promotion (one archived during the drill is a note); the 14 row-security policies of substation_master and
     estimation_run; the register's row count equal on both sides; the row count of every table on both sides, the running side in read-only sessions: a missing
     table or more rows in the copy fails, fewer rows is information (writes not yet archived, or made during the drill);
  5. print the measured RTO (restore, recovery, checks, total) and the RPO (the drill's start minus the copy's last replayed transaction, never below 0).
With --rehearse-handover (decision 0064, #552's rehearsal; by hand, never by the timer), and only when the copy came back whole, the Flyway handover is then
rehearsed on the copy, which keeps the warehouse of record's system_identifier, so handover_warehouse.sql and the migrations' pins accept it:
  6. run db/flyway/handover_warehouse.sql as the copy's superuser in one transaction, and count what pgdt_migrator owns per schema afterwards;
  7. admit pgdt_migrator and pgdt_engine over TCP in the copy's pg_hba.conf, the record's (record_hba.sh), with production's own step:
     db/dev_database.py's admit_tcp_roles, which `archive_warehouse.py record admit-tcp-roles` runs on pgdt-db (the lines before the reject,
     a reload, a read-back);
  8. give pgdt_migrator a random throwaway password, on the copy only (made here, never printed, never on a command line, not logged by the copy's server);
  9. run the official Flyway image, pinned by digest (FLYWAY_IMAGE), in the copy's own network namespace (--network container:pgdt_wh_drill: no network, no
     port) against 127.0.0.1, with db/flyway/warehouse.toml and the files above its baseline: info, baseline (the toml's), then the release's own
     sequence with its own flags (db/flyway/migrate.py's release_flags): validate, migrate (every file above it) and info; then a second migrate that
     must apply nothing; the password reaches Flyway by environment name;
 10. check that metadata.schema_migrations is a view that lists the rows it listed before and the versions Flyway applied.
A small store's restic repository (--restic KIND, decision 0071; Airflow's metadata database, `airflow`, by hand as pgdt-svc):
  1. read the newest snapshot of the kind (db/restic_store.py snapshots, the backups' key as RESTIC_PASSWORD in restic's environment only): its age at
     the drill's start is the recovery point;
  2. start pgdt_airflow_drill from the running container's own image (docker inspect), as the other drill copies are started: labelled
     pgdt.throwaway=true, --network none, no published port, only its own anonymous data volume;
  3. `restic dump latest <kind>.dump --tag <kind>` streamed into `pg_restore --exit-on-error` in the copy (no file on disk);
  4. count the rows of every table on both sides, the running side in read-only sessions: a missing table or more rows in the copy fails, fewer is
     information (Airflow writes all the time);
  5. print the recovery time (restore, counts, total) and the recovery point.
Only a drill container is ever written, started or removed (DRILL_CONTAINERS: pgdt_pub_drill, pgdt_kc_drill, pgdt_wh_drill, pgdt_airflow_drill), by its own name, and only when it carries the label
pgdt.throwaway=true that db/rehearsal/lib.sh gives every throwaway: an unlabelled container of that name is left alone and the drill stops. `docker rm -v` removes
its anonymous data volume with it. The staging folder is deleted at the end; an archive is never moved or deleted. The running databases are only read, in read-only
sessions (default_transaction_read_only, given to the container as apply_pub's read-only mode gives it). Every failure is a line `FAIL: ...` and exit 1; a clean
drill's last line says `clean`, with the recovery time and the archive's age.
"""
import argparse
import collections
import csv
import datetime
import functools
import hashlib
import io
import json
import os
import pathlib
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent), str(HERE.parent / "flyway")]      # db/pub, then db/ (archive_keycloak, archive_warehouse), db/flyway
import apply_pub  # noqa: E402  (it puts the repository root on the path)
import archive_keycloak as akc  # noqa: E402
import archive_pub as ap  # noqa: E402
import dev_database as dd  # noqa: E402  (the warehouse's server settings and database name, for the pgBackRest drill)
import migrate as flyway_migrate  # noqa: E402  (db/flyway/migrate.py: the warehouse's Flyway configuration and the files above its baseline)
import restic_store  # noqa: E402  (db/restic_store.py: the small stores' restic repository, for the --restic drill)
import yaml  # noqa: E402
from archive_warehouse import Failure  # noqa: E402

from dt import paths  # noqa: E402

DRILL = "pgdt_pub_drill"
KC_DRILL = "pgdt_kc_drill"
WH_DRILL = "pgdt_wh_drill"                      # the warehouse of record's restore drill from its pgBackRest repository (--pgbackrest)
# The small stores' restic drills (--restic KIND, decision 0071): {kind: the running container, the drill copy, the role and the database}.
RESTIC_DRILLS = {"airflow": {"live": "pgdt_airflow_db", "drill": "pgdt_airflow_drill", "user": "airflow", "db": "airflow"}}
DRILL_CONTAINERS = (DRILL, KC_DRILL, WH_DRILL, *(d["drill"] for d in RESTIC_DRILLS.values()))   # the only containers this script starts or removes
THROWAWAY = ("pgdt.throwaway", "true")          # db/rehearsal/lib.sh's label: a container without it is never removed
DATABASE = "pgdt_pub"
SCHEMAS = ("pub", "pub_internal", "metadata", "tenancy")
CHECKS_FILE = "rehearse_{version}.sql"          # a migration's own checks, beside it: db/pub/rehearse_pub_011.sql for migrate_pub_011
MARK = "@@rehearse "                            # the line the drill echoes before the output of each API statement

# The drill copy's state, taken before and after a second run of a migration: what a migration of this database can change. Every schema list is SCHEMAS
# (a test holds them equal). Row counts for every table; the contents of the metadata and tenancy tables, which are small, as one hash per table.
STATE_SQL = """
SELECT 'schema ' || nspname || ' ' || coalesce(nspacl::text, '') FROM pg_namespace WHERE nspname IN ('pub', 'pub_internal', 'metadata', 'tenancy') ORDER BY 1;
SELECT 'relation ' || n.nspname || '.' || c.relname || ' ' || c.relkind::text || ' ' || c.relrowsecurity::text || ' ' || coalesce(c.relacl::text, '') || ' '
       || coalesce(obj_description(c.oid, 'pg_class'), '')
  FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname IN ('pub', 'pub_internal', 'metadata', 'tenancy') ORDER BY 1;
SELECT 'column ' || table_schema || '.' || table_name || '.' || column_name || ' ' || data_type || ' ' || is_nullable || ' ' || coalesce(column_default, '')
  FROM information_schema.columns WHERE table_schema IN ('pub', 'pub_internal', 'metadata', 'tenancy') ORDER BY 1;
SELECT 'constraint ' || c.conrelid::regclass::text || ' ' || c.conname || ' ' || pg_get_constraintdef(c.oid)
  FROM pg_constraint c JOIN pg_namespace n ON n.oid = c.connamespace WHERE n.nspname IN ('pub', 'pub_internal', 'metadata', 'tenancy') ORDER BY 1;
SELECT 'trigger ' || t.tgrelid::regclass::text || ' ' || t.tgname || ' ' || t.tgenabled::text || ' ' || t.tgfoid::regproc::text
  FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid JOIN pg_namespace n ON n.oid = c.relnamespace
 WHERE NOT t.tgisinternal AND n.nspname IN ('pub', 'pub_internal', 'metadata', 'tenancy') ORDER BY 1;
SELECT 'function ' || p.oid::regprocedure::text || ' ' || md5(p.prosrc) || ' ' || coalesce(p.proacl::text, '')
  FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace WHERE n.nspname IN ('pub', 'pub_internal', 'metadata', 'tenancy') ORDER BY 1;
SELECT 'policy ' || schemaname || '.' || tablename || ' ' || policyname || ' ' || cmd || ' ' || roles::text || ' ' || coalesce(qual, '') || ' ' || coalesce(with_check, '')
  FROM pg_policies WHERE schemaname IN ('pub', 'pub_internal', 'metadata', 'tenancy') ORDER BY 1;
SELECT 'role ' || rolname || ' ' || rolcanlogin::text FROM pg_roles WHERE rolname LIKE 'pub%' ORDER BY 1;
SELECT 'rows ' || schemaname || '.' || tablename || ' '
       || (xpath('/row/n/text()', query_to_xml(format('SELECT count(*) AS n FROM %I.%I', schemaname, tablename), false, true, '')))[1]::text
  FROM pg_tables WHERE schemaname IN ('pub', 'pub_internal', 'metadata', 'tenancy') ORDER BY 1;
SELECT 'contents ' || schemaname || '.' || tablename || ' '
       || (xpath('/row/h/text()', query_to_xml(format('SELECT md5(coalesce(string_agg(md5(t::text), '''' ORDER BY md5(t::text)), '''')) AS h FROM %I.%I t',
                                                      schemaname, tablename), false, true, '')))[1]::text
  FROM pg_tables WHERE schemaname IN ('metadata', 'tenancy') ORDER BY 1;
"""


def psql_run(container, data, quiet=False, single_transaction=False, user=None, database=DATABASE, timeout=1800, write=False, env=None):
    """(exit code, stdout, stderr) of a script sent on stdin. A session in any container but the publication database's drill copy is read-only: the server
    refuses a write in it. `user` defaults to apply_pub's administrative role; the Keycloak drill names its stack's user and database, the warehouse drill the
    server's role and its database, and a longer `timeout` for its counts. `write` lifts the read-only option in the warehouse drill copy, and only there (the
    handover rehearsal); `env` reaches psql by name only (`docker exec -e NAME`), never with its value on the command line."""
    if write and container != WH_DRILL:
        raise ValueError(f"a writing warehouse session runs only in {WH_DRILL}, not in {container}")
    guard = [] if container == DRILL or write else ["-e", apply_pub.READ_ONLY_OPTIONS]
    names = [a for name in (env or {}) for a in ("-e", name)]
    cmd = ["docker", "exec", "-i"] + guard + names + [container, "psql", "-U", user or apply_pub.ADMIN, "-d", database, "-X", "-At", "-v", "ON_ERROR_STOP=1"]
    cmd += (["-q"] if quiet else []) + (["-1"] if single_transaction else []) + ["-f", "-"]
    r = subprocess.run(cmd, input=data, capture_output=True, timeout=timeout, env=dict(os.environ, **env) if env else None)
    return r.returncode, r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace")


def psql_in(container, sql=None, data=None, **session):
    code, out, err = psql_run(container, sql.encode("utf-8") if sql is not None else data, **session)
    if code != 0:
        sys.exit(f"psql failed in {container}: " + err[-600:])
    return out


# ---- the drill containers: started and removed here only ------------------------------------------------------------------------------------

def remove_drill(name):
    """None once no container `name` is left, else why it was left alone. Only a drill container (DRILL_CONTAINERS) that carries db/rehearsal/lib.sh's
    label pgdt.throwaway=true is removed, with its anonymous data volume (docker rm -v); a running database, or any other name, is refused before Docker is asked."""
    if name not in DRILL_CONTAINERS:
        return f"refusing to remove {name}: this drill removes only its own containers {', '.join(DRILL_CONTAINERS)}"
    label = "{{ index .Config.Labels " + f'"{THROWAWAY[0]}"' + " }}"
    r = subprocess.run(["docker", "inspect", "--format", label, name], capture_output=True, timeout=60)
    if r.returncode != 0:
        err = r.stderr.decode("utf-8", "replace")
        return None if "no such" in err.lower() else f"docker inspect {name} failed (exit {r.returncode}): {err.strip()[-300:]}"
    if r.stdout.decode("utf-8", "replace").strip() != THROWAWAY[1]:
        return f"refusing to remove {name}: it does not carry the label {'='.join(THROWAWAY)}, so no drill made it; it is left as it is"
    r = subprocess.run(["docker", "rm", "-f", "-v", name], capture_output=True, timeout=300)
    if r.returncode != 0:
        return f"docker rm -f -v {name} failed (exit {r.returncode}): {r.stderr.decode('utf-8', 'replace').strip()[-300:]}"
    return None


def start_drill(name, image, settings):
    """Start the drill container `name` from `image` and wait until its server is up: labelled pgdt.throwaway=true, no network and no published port (everything
    reaches it by docker exec), and no volume but the image's own anonymous one. `settings` ({name: value}) reach Docker in its environment, by name, never on
    its command line. The caller has removed a leftover of an earlier run first, by remove_drill's rule."""
    cmd =["docker", "run", "-d", "--name", name, "--label", "=".join(THROWAWAY), "--network", "none"]
    for key in settings:
        cmd += ["-e", key]
    r = subprocess.run(cmd + [image], capture_output=True, timeout=300, env=dict(os.environ, **settings))
    if r.returncode != 0:
        sys.exit(f"docker run of {name} from {image} failed (exit {r.returncode}): {r.stderr.decode('utf-8', 'replace').strip()[-300:]}")
    for _ in range(120):                              # the image restarts its server once while it initialises
        logs = subprocess.run(["docker", "logs", name], capture_output=True, timeout=60)
        if (logs.stdout + logs.stderr).count(b"ready to accept connections") >= 2:
            return
        time.sleep(2)
    sys.exit(f"the drill container {name} did not come up")


def docker_answers():
    r = subprocess.run(["docker", "version", "--format", "{{.Server.Version}}"], capture_output=True, timeout=60)
    if r.returncode != 0:
        sys.exit(f"Docker does not answer (docker version exit {r.returncode}); on a rootless account: export DOCKER_HOST=unix://$XDG_RUNTIME_DIR/docker.sock")


def archive_age(archive, now=None):
    """(the archive's written time in UTC, its age in hours): the recovery point a restore of it gives."""
    written = datetime.datetime.fromtimestamp(archive.stat().st_mtime, datetime.UTC)
    return written, max(0.0, ((now or datetime.datetime.now(datetime.UTC)) - written).total_seconds() / 3600)


def open_archive(seven, password, archive, stage, members=()):
    """`7z x` of the archive (only `members`, when named) into the staging folder, the key on 7-Zip's standard input."""
    ap.run([seven, "x", f"-o{stage}", "-y", str(archive), *members], 3600, "7z x", secret=True, feed=ap.key_stdin(password))


def tables(container):
    names = ", ".join("'" + s + "'" for s in SCHEMAS)
    out = psql_in(container, f"SELECT schemaname || '.' || tablename FROM pg_tables WHERE schemaname IN ({names}) ORDER BY 1")
    return [t for t in out.splitlines() if t]


def count(container, table):
    return int(psql_in(container, f"SELECT count(*) FROM {table}").strip())


def recorded(container):
    """{version: sha256} of the container's metadata.schema_migrations, read in a read-only session unless the container is the drill's."""
    out = psql_in(container, "SELECT version || '|' || sha256 FROM metadata.schema_migrations ORDER BY 1")
    return dict(line.split("|", 1) for line in out.splitlines() if line)


def newest_archive(folder, pattern=ap.ARCHIVE):
    """The newest archive in the folder whose name `pattern` matches (pgdt_pub_YYYYMMDD_HHMMSS.7z; <stack>-<yyyymmdd>T<hhmmss>Z.7z for Keycloak), by the
    stamp in its name. Archives are only read: the drill never moves or deletes one."""
    found = [f for f in folder.iterdir() if pattern.match(f.name)] if folder.is_dir() else []
    if not found:
        sys.exit(f"no archive matching {pattern.pattern} in {folder}")
    return max(found, key=lambda f: f.name)


def compare(restored, live):
    """(failures, notes) from {table: rows} of the restored copy and of the running database."""
    failures = [f"{t}: not in the restored copy" for t in sorted(live) if t not in restored]
    failures += [f"{t}: {restored[t]:,} rows restored but only {live[t]:,} in the running database" for t in sorted(restored) if t in live and restored[t] > live[t]]
    notes = [f"{t}: {live[t] - restored[t]:,} more rows in the running database than in the archive" for t in sorted(restored) if t in live and live[t] > restored[t]]
    return failures, notes


def compare_migrations(done, manifest_migrations, repo):
    """(failures, notes): {version: sha256} the restored database records, manifest.json's `version|sha256` lines, and {version: f} for the repository's files, f(recorded sha256) being "disk", "LF", "CRLF" or None
    (`apply_pub.recorded_form`, the rule `apply_pub --verify` follows): a hash equal in either line-end form is a note, any other is a failure."""
    recorded = {f"{v}|{h}" for v, h in done.items()}
    listed = {str(m) for m in manifest_migrations or []}
    failures = []
    if not listed:
        failures.append("manifest.json lists no migrations")
    elif recorded != listed:
        failures.append(f"the restored database records {sorted(recorded - listed)} that manifest.json does not list, and lacks {sorted(listed - recorded)}")
    notes = []
    for v in sorted(done):
        if v in repo:
            form = repo[v](done[v])
            if form is None:
                failures.append(f"{v}: recorded with a different hash than the file in this repository")
            elif form != "disk":
                notes.append(f"{v}: recorded with {form} line ends, the file here has the other; the content is the same")
    notes += [f"{v}: in this repository, not in the archive: a recovery applies it next" for v in sorted(repo) if v not in done]
    notes += [f"{v}: recorded in the archive, with no file in this checkout" for v in sorted(done) if v not in repo]
    return failures, notes


# ---- the rehearsal of the migrations written after the archive (--rehearse-pending) ----------------------------------------------------------------

def file_hashes(path):
    """(sha256 of the bytes on disk, sha256 of those bytes with CRLF made LF, the git blob id of the LF bytes). apply_pub records the first. In a checkout
    with CRLF line ends (Windows, core.autocrlf) the first differs from the second, which is what GitHub and an LF checkout hold."""
    disk = path.read_bytes()
    lf = disk.replace(b"\r\n", b"\n")
    blob = hashlib.sha1(b"blob %d\0" % len(lf) + lf, usedforsecurity=False).hexdigest()
    return hashlib.sha256(disk).hexdigest(), apply_pub.line_end_hashes(disk)["LF"], blob


def apply_pub_on_drill(mode):
    """(exit code, output) of `apply_pub.py --apply` or `--verify`, run as its own process with DT_PUB_CONTAINER set to the drill container.
    The apply is the one writer here, and what it writes is the drill copy; the verify runs in read-only sessions."""
    if mode not in ("--apply", "--verify"):
        raise ValueError(f"apply_pub mode {mode!r}: --apply or --verify only")
    env = dict(os.environ, DT_PUB_CONTAINER=DRILL)
    env.pop("ALLOW_DB_WRITE", None)
    if mode == "--apply":
        env["ALLOW_DB_WRITE"] = "1"
    env[apply_pub.READ_ONLY_ENV] = "0" if mode == "--apply" else "1"
    r = subprocess.run([sys.executable, str(HERE / "apply_pub.py"), mode], env=env, capture_output=True, timeout=3600)
    return r.returncode, (r.stdout + r.stderr).decode("utf-8", "replace")


def applied_now(output):
    """The versions apply_pub printed as `<version>: applied now`, in its order."""
    return [line.split(":")[0] for line in output.splitlines() if line.rstrip().endswith(": applied now")]


def state():
    return psql_in(DRILL, STATE_SQL).splitlines()


def state_change(before, after):
    """'' when the two states hold the same lines, else how many lines went and came, with the first few of each."""
    gone, came = sorted(set(before) - set(after)), sorted(set(after) - set(before))
    if not gone and not came:
        return ""
    return f"{len(gone)} line(s) gone {gone[:3]}, {len(came)} came {came[:3]}"


def made(before, after):
    """What the first apply changed, by kind of line: 'column +17, relation +4'."""
    came = collections.Counter(line.split(" ", 1)[0] for line in set(after) - set(before))
    went = collections.Counter(line.split(" ", 1)[0] for line in set(before) - set(after))
    return ", ".join([f"{k} +{n}" for k, n in sorted(came.items())] + [f"{k} -{n}" for k, n in sorted(went.items())]) or "nothing"


def first_error(text):
    lines = [line.strip() for line in text.splitlines() if "ERROR" in line]
    return (lines[0] if lines else text.strip()[-200:])[:240]


def _statement_of(view, limit, history):
    """The statement dt/api/store.py sends for GET /v1/checks in `view`, bound by dt.db as apply_pub binds its own."""
    from dt import db
    from dt.api import store
    sent = []
    store.PubStore(lambda _view, sql, params=(): sent.append(db.bind(sql, params)) or [], "rehearsal").check_results(None, None, limit, view=view, history=history)
    return sent[0]


def checks_statements():
    """[(view, role, statement)]: GET /v1/checks' read of metadata.check_result (its one statement, which ranks each check's rows) for each view, with the route's default
    limit and its largest history, so the rehearsal reads what the monitoring page's history asks for."""
    from dt.api import disclose, store
    from dt.api.routes.checks import CHECK_DEFAULT_LIMIT, CHECK_MAX_HISTORY
    return [(view, store.ROLE_OF_VIEW[view], _statement_of(view, CHECK_DEFAULT_LIMIT, CHECK_MAX_HISTORY)) for view in (disclose.MEMBER, disclose.INTERNAL)]


def judge_checks(view, rows):
    """(problems, summary) for the rows the statement returned under the view's role, and for the answer the store makes of them."""
    from dt.api import disclose, store
    problems = []
    audiences = sorted({r["audience"] for r in rows})
    if view == disclose.MEMBER and audiences not in ([], ["member"]):
        problems.append(f"GET /v1/checks' statement under the member role returned rows of audience {audiences}")
    answer = store.PubStore(lambda *_: rows, "rehearsal").check_results(None, None, max(len(rows), 1), view=view)
    if view == disclose.MEMBER and any({"runId", "producer", "audience"} & set(r) for r in answer):
        problems.append("the store's member answer carries an internal field")
    return problems, f"{len(rows)} row(s), audience {', '.join(audiences) or 'none'}; the store answers {len(answer)}"


# The API statements that read what a migration made: {version: (statements, judge)}. statements() gives [(label, role, statement)]; judge(label, rows)
# gives (problems, summary). They run after the migration's checks file, in its transaction, so they read the probe rows that file leaves there too.
API_READS = {"pub_011": (checks_statements, judge_checks)}


def migration_checks(path):
    """failures of a migration's own checks on the drill copy: its checks file, then its API statements, in one transaction that is rolled back."""
    version = apply_pub.version_of(path)
    checks = path.with_name(CHECKS_FILE.format(version=version))
    statements, judge = API_READS.get(version, (list, None))
    statements = statements()
    if not checks.exists() and not statements:
        print(f"   {version}: no checks of its own ({checks.name} does not exist, no API statement); its closing assertions ran inside the apply")
        return []
    parts = ["BEGIN;"] + ([checks.read_text(encoding="utf-8")] if checks.exists() else [])
    if statements:
        parts += ["\\pset tuples_only off", "\\pset format csv"]
    for label, role, statement in statements:
        parts += ["\\echo " + MARK + label, "SET LOCAL ROLE " + role + ";", statement + ";", "RESET ROLE;"]
    parts += ["\\echo " + MARK, "ROLLBACK;"]
    code, out, err = psql_run(DRILL, ("\n".join(parts) + "\n").encode("utf-8"), quiet=True)
    sections, label, lines = {}, None, []
    for line in out.splitlines():
        if line.startswith(MARK.rstrip()):
            if label is not None:
                sections[label] = "\n".join(lines)
            label, lines = line[len(MARK):].strip(), []
        elif label is None:
            print(f"   {checks.name}: {line}")
        else:
            lines.append(line)
    if code != 0:
        return [f"{version}: the checks on the drill copy stopped: {first_error(err)}"]
    failures = []
    for label, role, _ in statements:
        rows = list(csv.DictReader(io.StringIO(sections.get(label, ""))))
        problems, summary = judge(label, rows)
        print(f"   {version}: the API statement for the {label} view, as {role}: {summary}")
        failures += [f"{version}: {p}" for p in problems]
    return failures


def rehearse(done, live_done, live_name, step):
    """failures. Rehearse on the drill copy the migrations of this repository that the restored archive does not record (`done`), then print their hashes
    and the live command. `live_done` is what the running database records (read in a read-only session): the command names what a live apply would add."""
    pending = [f for f in apply_pub.files() if apply_pub.version_of(f) not in done]
    versions = [apply_pub.version_of(f) for f in pending]
    t = time.monotonic()
    if not pending:
        print("   rehearsal: no migration in this repository is newer than the archive; nothing to rehearse")
        return []
    print(f"rehearsal of {', '.join(versions)} on {DRILL} (the running {live_name} is only read)", flush=True)
    before = state()
    code, out = apply_pub_on_drill("--apply")
    now = applied_now(out)
    if code != 0 or now != versions:
        return [f"apply_pub --apply on {DRILL} exited {code} and applied {now or 'nothing'}, expected {versions}: {out.strip()[-600:]}"]
    first = state()
    t = step(f"applied {', '.join(versions)} with apply_pub --apply: {made(before, first)}", t)

    failures = []
    code, out = apply_pub_on_drill("--apply")
    again, change = applied_now(out), state_change(first, state())
    if code != 0 or again:
        failures.append(f"apply_pub --apply run a second time exited {code} and applied {again or 'nothing'}: {out.strip()[-300:]}")
    if change:
        failures.append(f"apply_pub --apply run a second time changed the drill copy: {change}")
    for f in pending:
        code, _, err = psql_run(DRILL, f.read_bytes(), single_transaction=True)
        change = state_change(first, state())
        print(f"   {apply_pub.version_of(f)}: the file run again on its own: " + ("accepted" if code == 0 else f"refused ({first_error(err)})"))
        if change:
            failures.append(f"{apply_pub.version_of(f)}: the file run again changed the drill copy: {change}")
    t = step("ran apply_pub --apply and each file a second time: " + ("the drill copy is unchanged" if not failures else "the drill copy CHANGED"), t)

    code, out = apply_pub_on_drill("--verify")
    if code != 0:
        failures.append(f"apply_pub --verify on {DRILL} exited {code}: {out.strip()[-300:]}")
    t = step(f"apply_pub --verify on {DRILL}: exit {code}", t)

    for f in pending:
        failures += migration_checks(f)
    step("ran the migrations' own checks on the drill copy, in a transaction rolled back", t)

    print("files applied (the Lead's GO names the sha256):")
    for f in pending:
        disk, lf, blob = file_hashes(f)
        print(f"   {apply_pub.version_of(f)}  {f.name}")
        print(f"      sha256 on disk  {disk}  (what apply_pub records when it runs from this checkout)")
        print(f"      sha256 LF       {lf}  (the git blob's bytes; {'the same bytes as on disk' if lf == disk else 'this checkout has CRLF line ends'})")
        print(f"      git blob        {blob}")
    live_pending = [apply_pub.version_of(f) for f in apply_pub.files() if apply_pub.version_of(f) not in live_done]
    unrehearsed = [v for v in live_pending if v not in versions]
    if unrehearsed:
        failures.append(f"{', '.join(unrehearsed)}: not recorded by the running {live_name} but recorded in the archive, so not rehearsed here")
    for v in versions:
        if v in live_done:
            print(f"   note: {v} is already recorded by the running {live_name}: the live apply skips it")
    if failures:
        print("live command: none, the rehearsal FAILED")
    elif not live_pending:
        print(f"live command: none, the running {live_name} records every migration of this repository")
    else:
        print(f"live command (not run; it applies {', '.join(live_pending)} to {live_name}, then verifies):")
        print(f"   DT_PUB_CONTAINER={live_name} ALLOW_DB_WRITE=1 python db/pub/apply_pub.py --apply")
        print(f"   DT_PUB_CONTAINER={live_name} python db/pub/apply_pub.py --verify")
    return failures


# ---- the Keycloak drill (--keycloak STACK) ----------------------------------------------------------------------------------------------------

KC_DUMP = "keycloak.dump"                       # archive_keycloak.dump_postgres's file; with manifest.json, the only members the drill opens
KC_REQUIRED = ("realm", "client", "user_entity", "credential")   # a store that serves anyone has rows in each: empty or missing in the copy is a failure
# Every statement the Keycloak drill sends, to the restored copy and to the running database alike, each in a read-only session. They read table names
# and counts only: never a user name, an e-mail address, a credential or a hash (a test holds them to that). The realm is archive_keycloak.REALM.
KC_SQL = {
    "tables": "SELECT tablename || '|' || (xpath('/row/n/text()', query_to_xml(format('SELECT count(*) AS n FROM public.%I', tablename), false, true, '')))[1]::text"
              " FROM pg_tables WHERE schemaname = 'public' ORDER BY 1",
    "realm": "SELECT count(*) FROM public.realm WHERE name = 'pgdt'",
    "users": "SELECT count(*) FROM public.user_entity WHERE realm_id = (SELECT id FROM public.realm WHERE name = 'pgdt')"
             " AND service_account_client_link IS NULL",                  # the admin API's user list, which archive_keycloak counted, has no service account
    "clients": "SELECT count(*) FROM public.client WHERE realm_id = (SELECT id FROM public.realm WHERE name = 'pgdt')",
}


def kc_image(s):
    """The image of the stack's database service in its compose file: the one its running database uses (the production units take compose.yaml's digests)."""
    try:
        image = yaml.safe_load((akc.GATEWAY / s["compose"]).read_text(encoding="utf-8"))["services"][s["db_service"]]["image"]
    except (OSError, yaml.YAMLError, KeyError, TypeError) as e:
        sys.exit(f"the image of the service {s['db_service']} in {s['compose']} cannot be read: {type(e).__name__}: {e}")
    return image


def kc_tables(container, session):
    """{table: rows} of the public schema, in a read-only session."""
    out = psql_in(container, KC_SQL["tables"], **session)
    return {t: int(n) for t, n in (line.split("|", 1) for line in out.splitlines() if line)}


def kc_count(container, name, session):
    return int(psql_in(container, KC_SQL[name], **session).strip() or 0)


def kc_reason(err):
    """A pg_restore or psql error as one line, without the DETAIL a constraint error carries: its key values may be a user name or an address."""
    lines = [ln.strip() for ln in err.splitlines() if ("ERROR" in ln or "error:" in ln) and "DETAIL" not in ln and "Key (" not in ln]
    return re.sub(r"\)=\(.*?\)", ")=(...)", (lines[0] if lines else "no error line")[:240])


def compare_keycloak(restored, live, realm, users, clients, exported):
    """(failures, notes) from {table: rows} of the restored copy and of the running database, the count of the realm pgdt in the copy, its users and clients
    there, and the counts the archive's export recorded (manifest.json `counts`)."""
    failures = [f"{t}: not in the restored copy" for t in KC_REQUIRED if t not in restored]
    failures += [f"{t}: no rows in the restored copy" for t in KC_REQUIRED if restored.get(t) == 0]
    if realm != 1:
        failures.append(f"the realm {akc.REALM} is not in the restored copy")
    for what, n in (("users", users), ("clients", clients)):
        want = (exported or {}).get(what)
        if want is None:
            failures.append(f"manifest.json records no count of {what}")
        elif n != want:
            failures.append(f"{n:,} {what} of the realm {akc.REALM} restored, but the archive's export recorded {want:,}")
    notes = [f"{t}: in the running database, not in the restored copy (Keycloak's schema changed since the archive?)" for t in sorted(live)
             if t not in restored and t not in KC_REQUIRED]
    notes += [f"{t}: {restored[t]:,} rows restored, {live[t]:,} in the running database" for t in sorted(restored) if t in live and restored[t] != live[t]]
    return failures, notes


def keycloak_drill(a, step):
    s = akc.stack_settings(a.keycloak)
    if s["store"] != "postgres":
        sys.exit(f"the stack {a.keycloak} keeps Keycloak in the embedded file store (KC_DB {s['kc_db']}); this drill restores a PostgreSQL dump only")
    image = kc_image(s)
    session = {"user": s["db_user"], "database": s["db"]}
    docker_answers()
    live_name = akc.find_container(s["project"], s["db_service"])        # by its compose labels, as the backup finds it
    if live_name in DRILL_CONTAINERS:
        sys.exit(f"the running database of {a.keycloak} is named {live_name}, a drill container's name: the drill never takes it for its copy")
    seven = ap.find_seven_zip()
    try:                                                  # the folder and the key file are the Keycloak backup's host settings (dt/paths.py)
        archive = pathlib.Path(a.archive) if a.archive else newest_archive(pathlib.Path(paths.setting(akc.DIR_SETTING)), akc.archive_pattern(a.keycloak))
        env_file = a.env_file or paths.setting(ap.KEY_FILE_SETTING)
    except paths.Unset as e:
        sys.exit(str(e))
    password = ap.read_password(env_file)
    leftover = remove_drill(KC_DRILL)
    if leftover:
        sys.exit(leftover)
    stage = pathlib.Path(a.stage or tempfile.mkdtemp(prefix="pgdt_kc_drill_"))
    t0 = time.monotonic()
    written, age = archive_age(archive)
    try:
        print(f"archive {archive.name} ({archive.stat().st_size:,} bytes, written {written:%Y-%m-%d %H:%M} UTC, {age:.1f} h ago), staging in {stage}", flush=True)
        t = time.monotonic()
        open_archive(seven, password, archive, stage, (akc.MANIFEST, KC_DUMP))   # the export's JSON files, names and addresses, stay in the archive
        t = step("opened the dump and the manifest with the key", t)
        manifest = json.loads((stage / akc.MANIFEST).read_text(encoding="utf-8"))
        dump = stage / KC_DUMP
        if manifest.get("store") != "postgres" or not dump.is_file():
            sys.exit(f"{archive.name} holds no {KC_DUMP} (its manifest gives the store {manifest.get('store')!r}): not a backup of a PostgreSQL store")
        if akc.sha256(dump) != (manifest.get("files") or {}).get(KC_DUMP, {}).get("sha256"):
            sys.exit(f"the sha256 of {KC_DUMP} does not match manifest.json: the backup is damaged")
        t = step(f"dump {dump.stat().st_size:,} bytes, the sha256 manifest.json gives", t)
        start_drill(KC_DRILL, image, {"POSTGRES_PASSWORD": secrets.token_hex(16), "POSTGRES_USER": s["db_user"], "POSTGRES_DB": s["db"]})
        t = step(f"container {KC_DRILL} up from {image}, no network", t)
        docker(["docker", "cp", str(dump), f"{KC_DRILL}:/tmp/{KC_DUMP}"], 1800, "docker cp of the dump")
        r = subprocess.run(["docker", "exec", KC_DRILL, "pg_restore", "-U", s["db_user"], "-d", s["db"], "--exit-on-error", f"/tmp/{KC_DUMP}"],
                           capture_output=True, timeout=3600)
        if r.returncode != 0:
            sys.exit("pg_restore failed: " + kc_reason(r.stderr.decode("utf-8", "replace")))
        t = step("dump restored", t)
        restored, live = kc_tables(KC_DRILL, session), kc_tables(live_name, session)
        realm, users, clients = (kc_count(KC_DRILL, name, session) for name in ("realm", "users", "clients"))
        step(f"counted {len(restored)} restored tables against {len(live)} in {live_name}, read-only on both", t)
        exported = manifest.get("counts") or {}
        print(f"   realm {akc.REALM}: {'present' if realm == 1 else 'MISSING'}; {users:,} users and {clients:,} clients restored, the archive's export recorded "
              f"{exported.get('users', '?')} and {exported.get('clients', '?')}")
        print("   rows restored (running): " + ", ".join(f"{t} {restored.get(t, 0):,} ({live.get(t, 0):,})" for t in KC_REQUIRED))
        failures, notes = compare_keycloak(restored, live, realm, users, clients, exported)
        for n in notes:
            print("   note: " + n)
        for f in failures:
            print("   FAIL: " + f)
        total = time.monotonic() - t0
        print(f"Keycloak restore drill of {a.keycloak} {'FAILED' if failures else 'clean'}: {sum(restored.values()):,} rows in {len(restored)} tables; "
              f"the whole run took {total:.0f} s ({total / 60:.1f} min); the archive was {age:.1f} h old")
        result = 1 if failures else 0
    finally:
        leftover = remove_drill(KC_DRILL)                 # only our own container, by name and label, with its anonymous volume
        shutil.rmtree(stage, ignore_errors=True)
        if leftover:
            print("FAIL: " + leftover, flush=True)
    return 1 if leftover else result


# ---- the warehouse of record's restore drill from pgBackRest (--pgbackrest STANZA --container NAME; decision 0062) ---------------------------------

WH_DATA = "/var/lib/postgresql/data"
WH_REPO = "/var/lib/pgbackrest"                 # where the live container mounts its repository volume, and the drill, read-only
WH_KEY_ENV = "PGBACKREST_REPO1_CIPHER_PASS"      # the repository's cipher key reaches the drill container by this name, never on a command line
WH_SERVER_LOG = "/tmp/drill_server.log"         # the copy's server log (pg_ctl -l), whose tail a failed psql call in the copy prints
WH_LOG_LINES = 30
WH_SPACE = 1.2                                   # free space on Docker's data root, as a multiple of the newest backup's database size
WH_SHARED_BUFFERS = "shared_buffers=2GB"
WH_CONNECTIONS = next(s for s in dd.SERVER if s.startswith("max_connections="))   # a recovered server must allow at least what the live one did
WH_TIMEOUT = {"restore": 8 * 3600, "recovery": 8 * 3600, "sql": 8 * 3600, "docker": 300}
WH_POLICIES = 14                                 # the warehouse's row-security policies on substation_master (8) and estimation_run (6): record_check.sql's list
WH_FACTS_SQL = """
SELECT 'policies|' || count(*) FROM pg_policies WHERE tablename IN ('substation_master', 'estimation_run');
SELECT 'replay|' || coalesce(extract(epoch FROM pg_last_xact_replay_timestamp())::text, '');
SELECT 'registers|' || count(*) FROM pg_class WHERE relname = 'substation_master' AND relkind IN ('r', 'p');
SELECT 'register_rows|' || coalesce(sum((xpath('/row/n/text()', query_to_xml(format('SELECT count(*) AS n FROM %s', c.oid::regclass::text), false, true, '')))[1]::text::bigint), -1)
  FROM pg_class c WHERE c.relname = 'substation_master' AND c.relkind IN ('r', 'p');
"""
# Every table, as check.sql counts them: ordinary and partitioned tables outside the server's schemas and not an extension's own, each with its row count.
WH_TABLES_SQL = """
SELECT n.nspname || '.' || c.relname || '|' || (xpath('/row/n/text()', query_to_xml(format('SELECT count(*) AS n FROM %I.%I', n.nspname, c.relname), false, true, '')))[1]::text
  FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
 WHERE c.relkind IN ('r', 'p') AND n.nspname NOT IN ('pg_catalog', 'information_schema') AND n.nspname NOT LIKE 'pg_toast%'
   AND NOT EXISTS (SELECT 1 FROM pg_depend d WHERE d.classid = 'pg_class'::regclass AND d.objid = c.oid AND d.deptype = 'e')
 ORDER BY 1;
"""


def wh_run(argv, timeout, what, env=None, errors_first=False):
    """stdout of a Docker command of this drill; a failure stops the drill, naming the step. Nothing of the output is echoed on failure but the tails of
    both streams: pgBackRest writes its errors to stdout (exit 31 of 2026-12-10 printed nothing on stderr). Neither carries the key: pgBackRest redacts it.
    With `errors_first` (Flyway's commands) the two streams go through error_first instead, so the error lines come before the tail (#552)."""
    r = subprocess.run(argv, capture_output=True, timeout=timeout, env=env)
    if r.returncode != 0:
        out, err = r.stdout.decode("utf-8", "replace").strip(), r.stderr.decode("utf-8", "replace").strip()
        if errors_first:
            sys.exit(f"{what} failed (exit {r.returncode}):\n" + error_first("\n".join(t for t in (out, err) if t)))
        tails = " | ".join(t for t in (out[-300:], err[-300:]) if t)
        sys.exit(f"{what} failed (exit {r.returncode}): {tails}")
    return r.stdout.decode("utf-8", "replace")


def wh_sql(container, sql):
    """The rows of a script sent to psql in `container` by psql_run, as the server's own role (named by dt.db.client): the drill counts every table, which a
    session under row security would not see whole. Every session of this drill, in the copy as in the running warehouse, is read-only."""
    code, out, err = psql_run(container, sql.encode("utf-8"), user=dd.SUPERUSER, database=dd.DEFAULT_DB, timeout=WH_TIMEOUT["sql"])
    if code != 0:
        if container == WH_DRILL:
            print_server_log(container)
        sys.exit(f"psql failed in {container}: " + err[-400:])
    return out


def print_server_log(container):
    """Print the last WH_LOG_LINES lines of the copy's server log, so that a failure after pg_ctl start names its cause: `pg_ctl -w` returns once the server
    answers, and the server may stop after that (a recovery that ends early, a setting refused). The log holds no secret: pgBackRest redacts the cipher pass."""
    try:
        r = subprocess.run(["docker", "exec", "-u", "postgres", container, "tail", "-n", str(WH_LOG_LINES), WH_SERVER_LOG],
                           capture_output=True, timeout=WH_TIMEOUT["docker"])
        text = (r.stdout + r.stderr).decode("utf-8", "replace").rstrip()
    except (OSError, subprocess.SubprocessError) as e:
        text = f"(not read: {type(e).__name__})"
    print(f"   the last {WH_LOG_LINES} lines of {WH_SERVER_LOG} in {container}:", flush=True)
    for line in text.splitlines() or ["(empty)"]:
        print("   | " + line, flush=True)


def wh_pairs(text):
    return dict(line.split("|", 1) for line in text.splitlines() if "|" in line)


def newest_backup(info, stanza):
    """(the newest backup of the stanza by its stop time, from `pgbackrest --output=json info`); the drill stops when there is none."""
    entry = next((s for s in info if isinstance(s, dict) and s.get("name") == stanza), None)
    backups = sorted((entry or {}).get("backup") or [], key=lambda b: b["timestamp"]["stop"])
    if not backups:
        sys.exit(f"the stanza {stanza} has no backup in `pgbackrest info`: nothing to restore")
    return backups[-1]


def space_problem(free, size):
    """None when `free` bytes on Docker's data root are at least WH_SPACE times the newest backup's database size `size`, else why the drill must not start."""
    if free is None:
        return "the free space on Docker's data root cannot be measured by this account: refusing to start a restore that may fill the disk"
    if free < WH_SPACE * size:
        return (f"the free space on Docker's data root, {free / 2**30:,.1f} GiB, is under {WH_SPACE} times the newest backup's database size "
                f"({size / 2**30:,.1f} GiB): refusing to start a restore that may fill the disk")
    return None


def restore_argv(container, stanza):
    """The restore, run as postgres in the drill container: the newest backup, then every WAL segment of the archive (pgBackRest's default type, which a
    disaster restore uses), promoted at the end, and archive_mode off in the copy, so that the copy can never write WAL into the live stanza. A recovery to
    a named time is done by hand (RUNBOOK)."""
    return ["docker", "exec", "-u", "postgres", container, "pgbackrest", f"--stanza={stanza}", "--type=default", "--archive-mode=off",
            "restore"]


def drill_run_argv(image, repo_volume):
    """`docker run` of the drill container: labelled throwaway, no network, no published port, an anonymous data volume (the image's own), the live repository volume
    mounted read-only, and only the names of the key and of the data path in the environment. The server is started by the drill after the restore."""
    return ["docker", "run", "-d", "--name", WH_DRILL, "--label", "=".join(THROWAWAY), "--network", "none", "--shm-size=1g",
            "-e", WH_KEY_ENV, "-e", f"PGBACKREST_PG1_PATH={WH_DATA}", "--volume", f"{repo_volume}:{WH_REPO}:ro", "--entrypoint", "sleep", image, "infinity"]


def server_options(rehearse=False):
    """The copy's server settings; a handover rehearsal also has it listen on 127.0.0.1, the loopback of its own network namespace, for Flyway's JDBC."""
    return f"-c {WH_SHARED_BUFFERS} -c {WH_CONNECTIONS} -c archive_mode=off" + (" -c listen_addresses=127.0.0.1" if rehearse else "")


def judge_warehouse(copy, live, start, promoted, restored, live_tables):
    """(failures, notes) of the restored copy against the running warehouse. `copy` and `live` are WH_FACTS_SQL's pairs, `start` and `promoted` are the
    drill's start and the copy's promotion as epoch seconds, `restored` and `live_tables` are {table: rows}. Recovery to the end of the archive keeps reading
    the live repository, so a transaction the warehouse archived during the drill may be replayed: later than the start is a note, later than the promotion
    cannot be and fails. A missing table or more rows in the copy fails; fewer rows is information (writes not yet archived, or made during the drill)."""
    failures, notes = [], []
    if copy.get("policies") != str(WH_POLICIES):
        failures.append(f"{copy.get('policies')} row-security policies on substation_master and estimation_run in the copy, not {WH_POLICIES}")
    if not copy.get("replay"):
        notes.append("no transaction was replayed after the backup: the copy is the backup's own state")
    elif float(copy["replay"]) > promoted:
        failures.append("the copy's last replayed transaction is later than its promotion")
    elif float(copy["replay"]) > start:
        notes.append("the copy replayed a transaction the warehouse archived during the drill")
    if copy.get("registers") != "1" or live.get("registers") != "1":
        failures.append(f"the register substation_master is {copy.get('registers')} table(s) in the copy and {live.get('registers')} in the running warehouse, not one each")
    elif copy.get("register_rows") != live.get("register_rows"):
        failures.append(f"the register has {copy.get('register_rows')} rows in the copy and {live.get('register_rows')} in the running warehouse")
    more, info = compare(restored, live_tables)
    return failures + more, notes + info


def warehouse_drill(a, step):
    stanza, live_name = a.pgbackrest, a.container
    if live_name == WH_DRILL:
        sys.exit(f"--container names the drill container {WH_DRILL}: the drill compares its copy with the running warehouse")
    if a.rehearse_handover and not flyway_pinned():
        sys.exit(f"--rehearse-handover: FLYWAY_DIGEST in {pathlib.Path(__file__).name} is not the sha256 digest of flyway/flyway:{FLYWAY_VERSION}; "
                 "the rehearsal never runs an image by its tag alone")
    docker_answers()
    exec_live = ["docker", "exec", "-u", "postgres", live_name]
    info = json.loads(wh_run([*exec_live, "pgbackrest", f"--stanza={stanza}", "--output=json", "info"], WH_TIMEOUT["docker"], f"pgbackrest info in {live_name}"))
    newest = newest_backup(info, stanza)
    size = newest["info"]["size"]
    root = wh_run(["docker", "info", "--format", "{{.DockerRootDir}}"], WH_TIMEOUT["docker"], "docker info").strip()
    try:
        free = shutil.disk_usage(root).free
    except OSError:
        free = None
    problem = space_problem(free, size)
    if problem:
        sys.exit(problem)
    image = wh_run(["docker", "inspect", "--format", "{{.Config.Image}}", live_name], WH_TIMEOUT["docker"], f"docker inspect of {live_name}").strip()
    repo = wh_run(["docker", "inspect", "--format", '{{range .Mounts}}{{if eq .Destination "' + WH_REPO + '"}}{{.Name}}{{end}}{{end}}', live_name],
                  WH_TIMEOUT["docker"], f"docker inspect of {live_name}").strip()
    if not repo:
        sys.exit(f"{live_name} has no volume mounted at {WH_REPO}: its pgBackRest repository is not a named volume the drill can mount")
    try:
        key = ap.read_password(a.env_file or paths.setting(ap.KEY_FILE_SETTING))
    except paths.Unset as e:
        sys.exit(str(e))
    leftover = remove_drill(WH_DRILL)
    if leftover:
        sys.exit(leftover)
    t0 = time.monotonic()
    start = datetime.datetime.now(datetime.UTC)
    print(f"stanza {stanza} in {live_name}: newest backup {newest['label']} ({newest['type']}, database {size:,} bytes); free space {free / 2**30:,.1f} GiB; "
          f"drill start {start:%Y-%m-%d %H:%M:%S} UTC, recovery to the end of the archive; image {image}; repository volume {repo}, read-only", flush=True)
    try:
        t = time.monotonic()
        wh_run(drill_run_argv(image, repo), WH_TIMEOUT["docker"], f"docker run of {WH_DRILL}", env=dict(os.environ, **{WH_KEY_ENV: key}))
        t = step(f"container {WH_DRILL} up from {image}, no network, repository read-only", t)
        wh_run(restore_argv(WH_DRILL, stanza), WH_TIMEOUT["restore"], "pgbackrest restore")
        restore_s = time.monotonic() - t
        t = step("pgbackrest restore of the newest backup, recovery to the end of the archive, promote, archive_mode off", t)
        wh_run(["docker", "exec", "-u", "postgres", WH_DRILL, "pg_ctl", "-D", WH_DATA, "-w", "-t", "3600", "-l", WH_SERVER_LOG, "-o", server_options(a.rehearse_handover), "start"],
               WH_TIMEOUT["docker"] + 3600, "pg_ctl start of the copy")
        deadline = time.monotonic() + WH_TIMEOUT["recovery"]
        while wh_sql_pair(WH_DRILL, "SELECT 'recovery|' || pg_is_in_recovery()::text;", "recovery") != "false":
            if time.monotonic() > deadline:
                sys.exit(f"the copy was still in recovery after {WH_TIMEOUT['recovery']} s")
            time.sleep(10)
        recovery_s = time.monotonic() - t
        promoted = time.time()
        t = step("server started, recovered to the end of the archive and promoted", t)
        copy, live = wh_pairs(wh_sql(WH_DRILL, WH_FACTS_SQL)), wh_pairs(wh_sql(live_name, WH_FACTS_SQL))
        restored, live_tables = wh_pairs(wh_sql(WH_DRILL, WH_TABLES_SQL)), wh_pairs(wh_sql(live_name, WH_TABLES_SQL))
        restored, live_tables = ({k: int(v) for k, v in d.items()} for d in (restored, live_tables))
        failures, notes = judge_warehouse(copy, live, start.timestamp(), promoted, restored, live_tables)
        checks_s = time.monotonic() - t
        step(f"counted {len(restored)} restored tables against {len(live_tables)} in {live_name}, read-only on the running side", t)
        for n in notes:
            print("   note: " + n)
        for f in failures:
            print("   FAIL: " + f)
        total = time.monotonic() - t0
        replay = float(copy["replay"]) if copy.get("replay") else None
        rpo = f"{max(0.0, start.timestamp() - replay) / 60:.1f} min" if replay is not None else "not measured (no transaction replayed)"
        print(f"RTO: restore {restore_s:.0f} s, recovery {recovery_s:.0f} s, checks {checks_s:.0f} s, total {total:.0f} s ({total / 60:.1f} min); "
              f"RPO: {rpo} (the drill's start minus the copy's last replayed transaction; on a quiet warehouse, the time since its last write)")
        what = "warehouse restore drill"
        if a.rehearse_handover:
            what += " and handover rehearsal"
            if failures:
                print("   handover rehearsal: not run, the restore did not come back whole")
            else:
                print(f"handover rehearsal: {', '.join(rehearse_handover(step)) or 'nothing'} applied by Flyway on {WH_DRILL}")
        print(f"{what} of {stanza} {'FAILED' if failures else 'clean'}: {sum(restored.values()):,} rows in {len(restored)} tables")
        result = 1 if failures else 0
    finally:
        leftover = remove_drill(WH_DRILL)                 # only our own container, by name and label, with its anonymous volume
        if leftover:
            print("FAIL: " + leftover, flush=True)
    return 1 if leftover else result


def wh_sql_pair(container, sql, key):
    return wh_pairs(wh_sql(container, sql)).get(key)


# ---- the rehearsal of the Flyway handover on the warehouse drill copy (--rehearse-handover; decision 0064, #552) ------------------------------------

HANDOVER = HERE.parent / "flyway" / "handover_warehouse.sql"
FLYWAY_VERSION = "13.13.0"                       # orchestration/host/install_user_env.sh's FLYWAY_VERSION (a test holds them equal)
# The digest of the official image flyway/flyway:<FLYWAY_VERSION> on Docker Hub: its OCI image index (amd64 and arm64), as
# `docker buildx imagetools inspect flyway/flyway:13.13.0` prints it (read 2026-12-11). A version bump changes both lines together; an
# empty or malformed digest makes --rehearse-handover refuse before anything is restored, and a unit test refuses it first.
FLYWAY_DIGEST = "53b3979ee3928ffab3019aadac89704dc939d54489e02dc3a600d86a4afb110c"
FLYWAY_IMAGE = f"flyway/flyway:{FLYWAY_VERSION}@sha256:{FLYWAY_DIGEST}"
FLYWAY_PASSWORD_ENV = "FLYWAY_PASSWORD"          # Flyway reads its password from this environment name; only the name is on the command line
FLYWAY_SQL, FLYWAY_CONF = "/flyway/sql", "/flyway/conf/warehouse.toml"
WH_PORT = 5432
HISTORY_SQL = "SELECT type || '|' || coalesce(version, '') FROM metadata.flyway_schema_history WHERE success ORDER BY installed_rank;"
LEDGER_SQL = "SELECT 'version|' || version FROM metadata.schema_migrations ORDER BY 1;"
LEDGER_KIND_SQL = "SELECT 'kind|' || relkind::text FROM pg_class WHERE oid = 'metadata.schema_migrations'::regclass;"
# The statements below name db/flyway/migrate.py's MIGRATOR_ROLE as written, pgdt_migrator, so that none is built by string formatting (lint_ratchet's
# database ratchet); a test holds the name equal to MIGRATOR_ROLE.
# What pgdt_migrator owns per schema after the handover (it owned nothing before: the handover creates it): relations, functions and schemas.
OWNED_SQL = """
SELECT n.nspname || '|' || count(*) FROM (
  SELECT relnamespace AS ns FROM pg_class WHERE relowner = 'pgdt_migrator'::regrole
  UNION ALL SELECT pronamespace FROM pg_proc WHERE proowner = 'pgdt_migrator'::regrole
  UNION ALL SELECT oid FROM pg_namespace WHERE nspowner = 'pgdt_migrator'::regrole) o
  JOIN pg_namespace n ON n.oid = o.ns GROUP BY n.nspname ORDER BY 1;
"""
# The throwaway password, set without its value in the statement text: psql reads it from the environment name FLYWAY_PASSWORD_ENV (\getenv, psql 15 and
# later; the copy runs 16), and the session turns statement logging off first, so the copy's server log never records it.
PASSWORD_SQL = r"""
SET log_statement = 'none';
SET log_min_duration_statement = -1;
\getenv migrator_password FLYWAY_PASSWORD
ALTER ROLE pgdt_migrator PASSWORD :'migrator_password';
"""


def flyway_pinned():
    return re.fullmatch(r"[0-9a-f]{64}", FLYWAY_DIGEST) is not None


# Flyway's report of a failed migration: `ERROR: Migration <file> failed`, then `SQL State  : ...`, `Error Code : ...`, `Message    : ERROR: ...`,
# `Location   : ...`, `Line       : ...`, the statement, and `Caused by: ...`. The statement can be a whole DO block, which pushes the rest out of a tail.
FLYWAY_ERROR_LINE = re.compile(r"^\s*(?:Message|SQL State|Caused by|Location|Line)\s*:")


def error_first(err, tail=600):
    """The error lines first, then the tail: a long statement echoed after the error must never push the error itself out of the message
    (2026-12-11, #552: the rehearsal printed the last 600 characters and the ERROR line was cut off). psql's lines (ERROR:, HINT:) and
    Flyway's (FLYWAY_ERROR_LINE) both count."""
    errors = [line for line in err.splitlines() if "ERROR:" in line or line.startswith("HINT:") or FLYWAY_ERROR_LINE.match(line)][:8]
    return ("\n".join(errors) + "\n...\n" + err[-tail:]) if errors else err[-tail:]


def wh_write(sql, what, secret=None, env=None):
    """Run `sql` in the drill copy, and only there, as the server's role in one transaction (psql_run with write, -1, ON_ERROR_STOP): the one session of this
    drill that may write. `env` reaches psql by name only. A failure stops the drill naming `what`; `secret` is blanked from what is printed."""
    code, out, err = psql_run(WH_DRILL, sql.encode("utf-8"), single_transaction=True, user=dd.SUPERUSER, database=dd.DEFAULT_DB, timeout=WH_TIMEOUT["sql"],
                              write=True, env=env)
    if code != 0:
        sys.exit(f"{what} failed on {WH_DRILL} (exit {code}): " + error_first(err.replace(secret, "***") if secret else err))
    return out


def flyway_argv(command, location):
    """`docker run` of the pinned Flyway image in the drill copy's network namespace: it reaches the copy on 127.0.0.1 and nothing else, publishes no port,
    reads the staged files and warehouse.toml read-only, and gets the password by environment name. Each command carries the flags the release step
    gives it (db/flyway/migrate.py's release_flags; #552: the release's validate admits pending migrations), so the rehearsal fails where the release would."""
    return ["docker", "run", "--rm", "--label", "=".join(THROWAWAY), "--network", f"container:{WH_DRILL}",
            "-e", FLYWAY_PASSWORD_ENV, "-e", "REDGATE_DISABLE_TELEMETRY=true",
            "--volume", f"{location}:{FLYWAY_SQL}:ro", "--volume", f"{flyway_migrate.TARGETS['warehouse']['config']}:{FLYWAY_CONF}:ro",
            FLYWAY_IMAGE, f"-configFiles={FLYWAY_CONF}", f"-locations=filesystem:{FLYWAY_SQL}",
            f"-url=jdbc:postgresql://127.0.0.1:{WH_PORT}/{dd.DEFAULT_DB}", f"-user={flyway_migrate.MIGRATOR_ROLE}",
            *flyway_migrate.release_flags(command), command]


def admit_tcp_roles():
    """The pg_hba.conf step on the copy, by production's own code (db/dev_database.py's admit_tcp_roles, which `archive_warehouse.py record
    admit-tcp-roles` runs on pgdt-db): the restored data folder carries the record's pg_hba.conf, which may reject pgdt_migrator and
    pgdt_engine over TCP. Its statements run in the copy's own read-only superuser session (wh_sql), where production's go through dt.db's
    logged superuser route."""
    try:
        return dd.admit_tcp_roles(dd.Docker("docker"), WH_DRILL, lambda line, err=False: print("   " + line, flush=True), lambda sql: wh_sql(WH_DRILL, sql))
    except Failure as e:
        print_server_log(WH_DRILL)
        sys.exit(f"the TCP roles' pg_hba.conf lines failed on {WH_DRILL}: {e}")


def history():
    """[(type, version as a number)] of Flyway's successful rows on the copy, in the order they were installed."""
    rows = [line.split("|", 1) for line in wh_sql(WH_DRILL, HISTORY_SQL).splitlines() if "|" in line]
    return [(k, int(v)) for k, v in rows]


def ledger():
    return {line.split("|", 1)[1] for line in wh_sql(WH_DRILL, LEDGER_SQL).splitlines() if line.startswith("version|")}


def rehearse_handover(step):
    """Rehearse #552 on the drill copy (the docstring's steps 6 to 10). Every failure stops the drill naming its step; the caller removes the copy."""
    base = flyway_migrate.baseline_of(flyway_migrate.TARGETS["warehouse"]["config"])
    files = flyway_migrate.files_above_baseline("warehouse")
    expected = [int(flyway_migrate.TARGETS["warehouse"]["pattern"].match(f.name).group(1)) for f in files]
    print(f"rehearsal of the Flyway handover on {WH_DRILL}: baseline {base:03d}, then {', '.join(f'{v:03d}' for v in expected) or 'nothing'}; "
          f"Flyway {FLYWAY_IMAGE}", flush=True)
    t = time.monotonic()
    before = ledger()
    wh_write(HANDOVER.read_text(encoding="utf-8"), f"the handover ({HANDOVER.name})")
    owned = wh_pairs(wh_sql(WH_DRILL, OWNED_SQL))
    t = step(f"{HANDOVER.name} as {dd.SUPERUSER}, one transaction: pgdt_migrator owns " + (", ".join(f"{s} {n}" for s, n in sorted(owned.items())) or "nothing"), t)
    admit_tcp_roles()
    t = step(f"pg_hba.conf admits {flyway_migrate.MIGRATOR_ROLE} and pgdt_engine over TCP (dev_database.admit_tcp_roles, "
             f"production's `record admit-tcp-roles`)", t)
    password = secrets.token_urlsafe(32)
    wh_write(PASSWORD_SQL, "the throwaway password of pgdt_migrator", secret=password, env={FLYWAY_PASSWORD_ENV: password})
    t = step(f"a throwaway password for {flyway_migrate.MIGRATOR_ROLE}, on the copy only", t)
    env = dict(os.environ, **{FLYWAY_PASSWORD_ENV: password})
    with tempfile.TemporaryDirectory(prefix="pgdt_wh_flyway_") as tmp:
        location = pathlib.Path(tmp)
        location.chmod(0o755)                          # the image's user reads the staged files through the bind mount
        flyway_migrate.stage("warehouse", location)

        def flyway(command, label):
            out = wh_run(flyway_argv(command, location), WH_TIMEOUT["sql"], f"Flyway {label}", env=env, errors_first=True)
            return out.replace(password, "***")

        for line in flyway("info", "info (before the baseline)").splitlines():
            print("   | " + line)
        t = step("Flyway info", t)
        flyway("baseline", "baseline")
        got = history()
        if got != [("BASELINE", base)]:
            sys.exit(f"Flyway baseline: the history holds {got}, expected the one baseline row {base:03d}")
        t = step(f"Flyway baseline at {base:03d}", t)
        # From here the release's own sequence (governance/host_tasks.py MIGRATE_STEPS), each command with the release's flags (flyway_argv).
        flyway("validate", "validate (the release's, pending admitted)")
        t = step(f"Flyway validate with the release's flags ({' '.join(flyway_migrate.release_flags('validate'))})", t)
        flyway("migrate", "migrate")
        applied = [v for k, v in history() if k == "SQL"]
        if applied != expected:
            sys.exit(f"Flyway migrate: applied {[f'{v:03d}' for v in applied]}, expected {[f'{v:03d}' for v in expected]}")
        t = step(f"Flyway migrate: applied {', '.join(f'{v:03d}' for v in applied)}", t)
        for line in flyway("info", "info (after migrate)").splitlines():
            print("   | " + line)
        t = step("Flyway info", t)
        first = history()
        flyway("migrate", "migrate run a second time")
        if history() != first:
            sys.exit("Flyway migrate run a second time applied something")
        t = step("Flyway migrate a second time: nothing applied", t)
    kind = wh_sql_pair(WH_DRILL, LEDGER_KIND_SQL, "kind")
    after = ledger()
    missing = sorted((before | {f"{v:03d}" for v in expected}) - after)
    if kind != "v" or missing:
        sys.exit(f"metadata.schema_migrations after the rehearsal: relkind {kind!r} (a view is 'v'), missing {missing}")
    step(f"metadata.schema_migrations is a view: {len(before)} rows of before plus {len(expected)} of Flyway", t)
    return [f"{v:03d}" for v in expected]


# ---- a small store's restic drill (--restic KIND; decision 0071) ------------------------------------------------------------------------------

def restic_restore_argv(kind):
    """`pg_restore` in the kind's drill copy, reading the dump from its standard input (restic dump streams it there)."""
    d = RESTIC_DRILLS[kind]
    return ["docker", "exec", "-i", d["drill"], "pg_restore", "-U", d["user"], "-d", d["db"], "--exit-on-error"]


def restic_tables(container, d):
    """{table: rows} of every table (WH_TABLES_SQL) in `container`, as the kind's role in a read-only session (psql_run's guard)."""
    code, out, err = psql_run(container, WH_TABLES_SQL.encode("utf-8"), user=d["user"], database=d["db"])
    if code != 0:
        sys.exit(f"psql failed in {container}: " + err[-400:])
    return {k: int(v) for k, v in wh_pairs(out).items()}


def restic_drill(a, step, store=None):
    kind = a.restic
    d = RESTIC_DRILLS[kind]
    docker_answers()
    store = store or restic_store.Store(restic_store.read_key(a.env_file))
    start = datetime.datetime.now(datetime.UTC)
    snaps = store.snapshots(kind)
    if not snaps:
        sys.exit(f"the restic repository {store.repository} holds no snapshot of {kind}: nothing to restore")
    newest = snaps[-1]
    rpo = max(0.0, (start - newest.time).total_seconds())
    image = wh_run(["docker", "inspect", "--format", "{{.Config.Image}}", d["live"]], WH_TIMEOUT["docker"], f"docker inspect of {d['live']}").strip()
    leftover = remove_drill(d["drill"])
    if leftover:
        sys.exit(leftover)
    t0 = time.monotonic()
    size = "?" if newest.size is None else f"{newest.size:,}"
    print(f"restic snapshot {newest.id} of {kind} in {store.repository} ({size} bytes, taken {newest.time:%Y-%m-%d %H:%M} {newest.time:%z}, "
          f"{rpo / 3600:.1f} h before the drill's start); image {image}", flush=True)
    try:
        t = time.monotonic()
        start_drill(d["drill"], image, {"POSTGRES_PASSWORD": secrets.token_hex(16), "POSTGRES_USER": d["user"], "POSTGRES_DB": d["db"]})
        t = step(f"container {d['drill']} up from {image}, no network", t)
        source, sink, source_err, sink_err = store.dump_into(kind, restic_restore_argv(kind))
        if source != 0:
            sys.exit(f"restic dump of {kind} failed (exit {source}): {source_err}")
        if sink != 0:
            sys.exit("pg_restore failed: " + sink_err[-800:])
        restore_s = time.monotonic() - t
        t = step(f"restic dump of {newest.id} streamed into pg_restore", t)
        restored, live = restic_tables(d["drill"], d), restic_tables(d["live"], d)
        checks_s = time.monotonic() - t
        step(f"counted {len(restored)} restored tables against {len(live)} in {d['live']}, read-only on the running side", t)
        failures, notes = compare(restored, live)
        if not restored:
            failures.append("the restored copy holds no table")
        for n in notes:
            print("   note: " + n)
        for f in failures:
            print("   FAIL: " + f)
        total = time.monotonic() - t0
        print(f"RTO: restore {restore_s:.0f} s, checks {checks_s:.0f} s, total {total:.0f} s ({total / 60:.1f} min); "
              f"RPO: {rpo / 60:.1f} min (the drill's start minus the snapshot's time)")
        print(f"restic restore drill of {kind} {'FAILED' if failures else 'clean'}: {sum(restored.values()):,} rows in {len(restored)} tables")
        result = 1 if failures else 0
    finally:
        leftover = remove_drill(d["drill"])               # only our own container, by name and label, with its anonymous volume
        if leftover:
            print("FAIL: " + leftover, flush=True)
    return 1 if leftover else result


# ---- the publication database drill ---------------------------------------------------------------------------------------------------------

def docker(cmd, timeout, what):
    """A Docker command that writes only the drill container; a failure stops the drill, naming the step."""
    r = subprocess.run(cmd, capture_output=True, timeout=timeout)
    if r.returncode != 0:
        sys.exit(f"{what} failed (exit {r.returncode}): {r.stderr.decode('utf-8', 'replace').strip()[-300:]}")


def pub_drill(a, step):
    live_name = apply_pub.container()
    if live_name in DRILL_CONTAINERS:
        sys.exit(f"DT_PUB_CONTAINER names the drill container {live_name}: the drill compares its copy with the running database, which it never removes")
    seven = ap.find_seven_zip()
    try:                                                  # the folder and the key file are archive_pub's host settings (dt/paths.py)
        archive = pathlib.Path(a.archive) if a.archive else newest_archive(pathlib.Path(paths.setting(ap.DIR_SETTING)))
        env_file = a.env_file or paths.setting(ap.KEY_FILE_SETTING)
    except paths.Unset as e:
        sys.exit(str(e))
    password = ap.read_password(env_file)
    docker_answers()
    leftover = remove_drill(DRILL)
    if leftover:
        sys.exit(leftover)
    stage = pathlib.Path(a.stage or tempfile.mkdtemp(prefix="pgdt_pub_drill_"))
    t0 = time.monotonic()
    written, age = archive_age(archive)
    try:
        print(f"archive {archive.name} ({archive.stat().st_size:,} bytes, written {written:%Y-%m-%d %H:%M} UTC, {age:.1f} h ago), staging in {stage}", flush=True)
        t = time.monotonic()
        open_archive(seven, password, archive, stage)     # the key on 7-Zip's stdin
        t = step("opened the archive with the key", t)
        manifest = json.loads((stage / "manifest.json").read_text(encoding="utf-8"))
        dump = next(stage.glob("pgdt_pub_*.dump"))
        if ap.sha256_of(dump) != manifest["dump_sha256"]:
            sys.exit("the dump's sha256 does not match manifest.json: the backup is damaged")
        t = step(f"dump {dump.stat().st_size:,} bytes, the sha256 manifest.json gives", t)
        image = manifest["image"]
        start_drill(DRILL, image, {"POSTGRES_PASSWORD": secrets.token_hex(16), "POSTGRES_DB": DATABASE})
        t = step(f"container {DRILL} up from {image}, no network", t)
        psql_in(DRILL, data=(stage / "roles.sql").read_bytes())
        docker(["docker", "cp", str(dump), f"{DRILL}:/tmp/pub.dump"], 1800, "docker cp of the dump")
        r = subprocess.run(["docker", "exec", DRILL, "pg_restore", "-U", apply_pub.ADMIN, "-d", DATABASE, "--exit-on-error", "/tmp/pub.dump"], capture_output=True, timeout=7200)
        if r.returncode != 0:
            sys.exit("pg_restore failed: " + r.stderr.decode("utf-8", "replace")[-800:])
        t = step("roles created and dump restored", t)
        done = apply_pub.applied(DRILL)
        repo = {apply_pub.version_of(f): functools.partial(apply_pub.recorded_form, path=f) for f in apply_pub.files()}
        mfailures, mnotes = compare_migrations(done, manifest.get("migrations"), repo)
        t = step(f"read {len(done)} recorded migrations from the restored database", t)
        live = {tb: count(live_name, tb) for tb in tables(live_name)}
        restored = {tb: count(DRILL, tb) for tb in tables(DRILL)}
        t = step(f"counted {len(restored)} restored tables against {len(live)} in {live_name}", t)
        failures, notes = compare(restored, live)
        failures += mfailures
        notes += mnotes
        for n in notes:
            print("   note: " + n)
        if a.rehearse_pending:
            if failures:
                print("   rehearsal: not run, the restore did not come back whole")
            else:
                failures += rehearse(done, recorded(live_name), live_name, step)
        for f in failures:
            print("   FAIL: " + f)
        total = time.monotonic() - t0
        what = "restore drill and rehearsal" if a.rehearse_pending else "restore drill"
        print(f"{what} {'FAILED' if failures else 'clean'}: {sum(restored.values()):,} rows in {len(restored)} tables; the whole run took {total:.0f} s "
              f"({total / 60:.1f} min); the archive was {age:.1f} h old")
        result = 1 if failures else 0
    finally:
        leftover = remove_drill(DRILL)                    # only our own container, by name and label, with its anonymous volume
        shutil.rmtree(stage, ignore_errors=True)
        if leftover:
            print("FAIL: " + leftover, flush=True)
    return 1 if leftover else result


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split(chr(10))[0])
    p.add_argument("--keycloak", metavar="STACK", choices=akc.stacks(), help="drill the newest Keycloak archive of this stack (prd on ESI) instead of the publication database")
    p.add_argument("--pgbackrest", metavar="STANZA", help="drill the warehouse of record's pgBackRest repository: restore to the end of the archive into a throwaway "
                                                          "(pgdt_wh_drill) and check it against the running container named by --container")
    p.add_argument("--restic", metavar="KIND", choices=sorted(RESTIC_DRILLS), help="drill the newest restic snapshot of a small store (airflow) into its "
                                                                                   "throwaway and check it against the running container")
    p.add_argument("--container", default=None, help="--pgbackrest: the running warehouse's container (pgdt-db on ESI)")
    p.add_argument("--archive", default=None)
    p.add_argument("--stage", default=None)
    p.add_argument("--env-file", default=None)
    p.add_argument("--rehearse-pending", action="store_true", help="after the restore, rehearse the migrations newer than the archive on the drill copy")
    p.add_argument("--rehearse-handover", action="store_true", help="--pgbackrest: after the restore, rehearse the Flyway handover (handover_warehouse.sql, "
                                                                     "baseline, migrate) on the drill copy")
    a = p.parse_args(argv)
    if a.rehearse_handover and not a.pgbackrest:
        p.error("--rehearse-handover rehearses the warehouse's Flyway handover on a pgBackRest restore: it needs --pgbackrest")
    if a.keycloak and a.rehearse_pending:
        p.error("--rehearse-pending rehearses the publication database's migrations; it does not go with --keycloak")
    if a.pgbackrest and not a.container:
        p.error("--pgbackrest needs --container, the running warehouse the copy is checked against")
    if a.container and not a.pgbackrest:
        p.error("--container is for --pgbackrest")
    if a.pgbackrest and (a.keycloak or a.rehearse_pending or a.archive or a.stage):
        p.error("--pgbackrest restores from the repository: it does not go with --keycloak, --rehearse-pending, --archive or --stage")
    if a.restic and (a.pgbackrest or a.keycloak or a.container or a.rehearse_pending or a.rehearse_handover or a.archive or a.stage):
        p.error("--restic restores from the restic repository: it goes with --env-file only")
    marks = []

    def step(label, since):
        marks.append((label, time.monotonic() - since))
        print(f"{len(marks)}. {label}: {marks[-1][1]:.0f} s", flush=True)
        return time.monotonic()

    try:
        return (restic_drill if a.restic else warehouse_drill if a.pgbackrest else keycloak_drill if a.keycloak else pub_drill)(a, step)
    except Failure as e:                                  # archive_keycloak's and archive_warehouse's steps
        print(f"FAIL: {e}", flush=True)
        return 1
    except SystemExit as e:                               # a step that stopped the drill, with its reason; argparse's own exits pass through
        if not isinstance(e.code, str):
            raise
        print(f"FAIL: {e.code}", flush=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
