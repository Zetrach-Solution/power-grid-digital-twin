#!/usr/bin/env python3
"""Restore drill for the publication database backup: open the newest archive, restore it into a throwaway container, count what came back, time every step.

    python db/pub/restore_drill.py [--archive FILE] [--stage DIR] [--rehearse-pending]

A backup nobody has restored is a hope. This does RUNBOOK.md's "Restore" end to end and says how long it took, so the recovery time is measured, not guessed:
  1. open the archive with the key (7-Zip), into a staging folder;
  2. check the dump's sha256 against manifest.json;
  3. start a container from the image the manifest names (pgdt_pub_drill, 127.0.0.1:55499, no volume), create the roles from roles.sql, pg_restore the dump;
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
Only the drill container is ever written, started or removed, by its own name; the staging folder is deleted at the end. The running pgdt_pub is only read,
in read-only sessions (default_transaction_read_only, given to the container as apply_pub's read-only mode gives it).
"""
import argparse
import collections
import csv
import hashlib
import io
import json
import os
import pathlib
import secrets
import shutil
import subprocess
import sys
import tempfile
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import apply_pub  # noqa: E402  (it puts the repository root on the path)
import archive_pub as ap  # noqa: E402

from dt import paths  # noqa: E402

DRILL = "pgdt_pub_drill"
PORT = 55499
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


def psql_run(container, data, quiet=False, single_transaction=False):
    """(exit code, stdout, stderr) of a script sent on stdin. A session in any container but the drill's is read-only: the server refuses a write in it."""
    guard = [] if container == DRILL else ["-e", apply_pub.READ_ONLY_OPTIONS]
    cmd = ["docker", "exec", "-i"] + guard + [container, "psql", "-U", apply_pub.ADMIN, "-d", DATABASE, "-X", "-At", "-v", "ON_ERROR_STOP=1"]
    cmd += (["-q"] if quiet else []) + (["-1"] if single_transaction else []) + ["-f", "-"]
    r = subprocess.run(cmd, input=data, capture_output=True, timeout=1800)
    return r.returncode, r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace")


def psql_in(container, sql=None, data=None):
    code, out, err = psql_run(container, sql.encode("utf-8") if sql is not None else data)
    if code != 0:
        sys.exit(f"psql failed in {container}: " + err[-600:])
    return out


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


def newest_archive(folder):
    """The newest pgdt_pub_YYYYMMDD_HHMMSS.7z in the folder, by the stamp in its name."""
    found = [f for f in folder.iterdir() if ap.ARCHIVE.match(f.name)]
    if not found:
        sys.exit(f"no archive pgdt_pub_YYYYMMDD_HHMMSS.7z in {folder}")
    return max(found, key=lambda f: f.name)


def compare(restored, live):
    """(failures, notes) from {table: rows} of the restored copy and of the running database."""
    failures = [f"{t}: not in the restored copy" for t in sorted(live) if t not in restored]
    failures += [f"{t}: {restored[t]:,} rows restored but only {live[t]:,} in the running database" for t in sorted(restored) if t in live and restored[t] > live[t]]
    notes = [f"{t}: {live[t] - restored[t]:,} more rows in the running database than in the archive" for t in sorted(restored) if t in live and live[t] > restored[t]]
    return failures, notes


def compare_migrations(done, manifest_migrations, repo):
    """(failures, notes): {version: sha256} the restored database records, manifest.json's `version|sha256` lines, and {version: sha256} of the repository's files."""
    recorded = {f"{v}|{h}" for v, h in done.items()}
    listed = {str(m) for m in manifest_migrations or []}
    failures = []
    if not listed:
        failures.append("manifest.json lists no migrations")
    elif recorded != listed:
        failures.append(f"the restored database records {sorted(recorded - listed)} that manifest.json does not list, and lacks {sorted(listed - recorded)}")
    failures += [f"{v}: recorded with a different hash than the file in this repository" for v in sorted(done) if v in repo and repo[v] != done[v]]
    notes = [f"{v}: in this repository, not in the archive: a recovery applies it next" for v in sorted(repo) if v not in done]
    notes += [f"{v}: recorded in the archive, with no file in this checkout" for v in sorted(done) if v not in repo]
    return failures, notes


# ---- the rehearsal of the migrations written after the archive (--rehearse-pending) ----------------------------------------------------------------

def file_hashes(path):
    """(sha256 of the bytes on disk, sha256 of those bytes with CRLF made LF, the git blob id of the LF bytes). apply_pub records the first. In a checkout
    with CRLF line ends (Windows, core.autocrlf) the first differs from the second, which is what GitHub and an LF checkout hold."""
    disk = path.read_bytes()
    lf = disk.replace(b"\r\n", b"\n")
    blob = hashlib.sha1(b"blob %d\0" % len(lf) + lf, usedforsecurity=False).hexdigest()
    return hashlib.sha256(disk).hexdigest(), hashlib.sha256(lf).hexdigest(), blob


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


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split(chr(10))[0])
    p.add_argument("--archive", default=None)
    p.add_argument("--stage", default=None)
    p.add_argument("--env-file", default=None)
    p.add_argument("--rehearse-pending", action="store_true", help="after the restore, rehearse the migrations newer than the archive on the drill copy")
    a = p.parse_args(argv)
    live_name = apply_pub.container()
    if live_name == DRILL:
        sys.exit(f"DT_PUB_CONTAINER names the drill container {DRILL}: the drill compares its copy with the running database, which it never removes")
    seven = ap.find_seven_zip()
    try:                                                  # the folder and the key file are archive_pub's host settings (dt/paths.py)
        archive = pathlib.Path(a.archive) if a.archive else newest_archive(pathlib.Path(paths.setting(ap.DIR_SETTING)))
        env_file = a.env_file or paths.setting(ap.KEY_FILE_SETTING)
    except paths.Unset as e:
        sys.exit(str(e))
    password = ap.read_password(env_file)
    stage = pathlib.Path(a.stage or tempfile.mkdtemp(prefix="pgdt_pub_drill_"))
    marks = []
    t0 = time.monotonic()

    def step(label, since):
        marks.append((label, time.monotonic() - since))
        print(f"{len(marks)}. {label}: {marks[-1][1]:.0f} s", flush=True)
        return time.monotonic()

    try:
        print(f"archive {archive.name} ({archive.stat().st_size:,} bytes), staging in {stage}", flush=True)
        t = time.monotonic()
        ap.run([seven, "x", f"-o{stage}", "-y", str(archive)], 3600, "7z x", secret=True, feed=ap.key_stdin(password))   # the key on 7-Zip's stdin
        t = step("opened the archive with the key", t)
        manifest = json.loads((stage / "manifest.json").read_text(encoding="utf-8"))
        dump = next(stage.glob("pgdt_pub_*.dump"))
        if ap.sha256_of(dump) != manifest["dump_sha256"]:
            sys.exit("the dump's sha256 does not match manifest.json: the backup is damaged")
        t = step(f"dump {dump.stat().st_size:,} bytes, the sha256 manifest.json gives", t)
        subprocess.run(["docker", "rm", "-f", DRILL], capture_output=True)
        image = manifest["image"]
        subprocess.run(["docker", "run", "-d", "--name", DRILL, "-e", f"POSTGRES_PASSWORD={secrets.token_hex(16)}", "-e", f"POSTGRES_DB={DATABASE}",
                        "-p", f"127.0.0.1:{PORT}:5432", image], check=True, capture_output=True, timeout=300)
        for _ in range(120):                              # the image restarts its server once while it initialises
            logs = subprocess.run(["docker", "logs", DRILL], capture_output=True)
            if (logs.stdout + logs.stderr).count(b"ready to accept connections") >= 2:
                break
            time.sleep(2)
        else:
            sys.exit("the drill container did not come up")
        t = step(f"container {DRILL} up from {image} on 127.0.0.1:{PORT}", t)
        psql_in(DRILL, data=(stage / "roles.sql").read_bytes())
        subprocess.run(["docker", "cp", str(dump), f"{DRILL}:/tmp/pub.dump"], check=True, capture_output=True, timeout=1800)
        r = subprocess.run(["docker", "exec", DRILL, "pg_restore", "-U", apply_pub.ADMIN, "-d", DATABASE, "--exit-on-error", "/tmp/pub.dump"], capture_output=True, timeout=7200)
        if r.returncode != 0:
            sys.exit("pg_restore failed: " + r.stderr.decode("utf-8", "replace")[-800:])
        t = step("roles created and dump restored", t)
        done = apply_pub.applied(DRILL)
        repo = {apply_pub.version_of(f): apply_pub.sha256(f) for f in apply_pub.files()}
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
        print(f"{what} {'FAILED' if failures else 'clean'}: {sum(restored.values()):,} rows in {len(restored)} tables; the whole run took {total:.0f} s ({total / 60:.1f} min)")
        return 1 if failures else 0
    finally:
        subprocess.run(["docker", "rm", "-f", DRILL], capture_output=True)       # only our own container, by name
        shutil.rmtree(stage, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
