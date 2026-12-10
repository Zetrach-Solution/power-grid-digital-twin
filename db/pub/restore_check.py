#!/usr/bin/env python3
"""Restore check for the publication database: dump it, restore the dump into a throwaway container on a second port, prove the restored copy.

    DT_PUB_CONTAINER=pgdt_pub python db/pub/restore_check.py [--run-id RUN] [--require-key-numbers] [--results-jsonl PATH]

The source is the container DT_PUB_CONTAINER names, or, when the host setting PGDT_PUB_DSN is set, the database that DSN names (apply_pub.target()): then the dump is the
account's own pg_dump over the DSN, the source is read in read-only sessions, and the throwaway's image is the host setting PGDT_PUB_RESTORE_IMAGE.

Steps (each prints one line):
  1. pg_dump -Fc of the schemas pub, metadata and tenancy of database pgdt_pub from the source (read-only; the image adds PostGIS schemas of its own, which are not content).
  2. a throwaway container (pgdt_pub_restore_check, 127.0.0.1:55498, no volume, removed at the end) is started from the source container's image.
  3. the four roles are created from db/pub/grants.yml (roles live outside a database dump), then the dump is restored.
  4. the restored copy is compared with the source: the same migrations recorded (names and hashes) and the same table privileges for every pub_* role.
     (migrate_pub_003 can no longer be re-applied to a copy: later migrations moved tables it names.)
  5. docs/key_numbers.json is flattened and compared with pub.key_number for the run (--run-id; the newest run that has key numbers when none is named). An empty key_number table is reported as "not compared",
     and it is a failure only with --require-key-numbers (the build that fills it comes later).
--results-jsonl PATH writes one check-result row per step (dt/publish/check_result.py, subject 'publication', source 'restore'), also when a step stops the run; db/pub/load_check_results.py appends them
to the check-result table. Key numbers not compared are status 'skipped' ('fail' with --require-key-numbers), and only that row names the run it judged.
Only the throwaway container is ever stopped, by its own name. The source container is only read.
"""
import argparse
import json
import pathlib
import secrets
import subprocess
import sys
import tempfile
import time

import yaml

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
THROWAWAY = "pgdt_pub_restore_check"
PORT = 55498
DATABASE = "pgdt_pub"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT))
import apply_pub  # noqa: E402


def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, timeout=kw.pop("timeout", 900), **kw)
    if r.returncode != 0:
        shown = [apply_pub.DSN_ROUTE if i and cmd[i - 1] == "-d" and a != DATABASE else a for i, a in enumerate(cmd[:6])]   # the DSN is never printed
        sys.exit(f"failed: {' '.join(shown)} ...\n{r.stderr.decode('utf-8', 'replace')[-1500:]}")
    return r.stdout


def flatten(doc, prefix=""):
    """{dotted.key: value} for the leaves of docs/key_numbers.json, skipping the keys that start with an underscore (provenance)."""
    out = {}
    for k, v in doc.items():
        if k.startswith("_"):
            continue
        key = f"{prefix}{k}"
        if isinstance(v, dict):
            out.update(flatten(v, key + "."))
        elif isinstance(v, (int, float, str, bool)) or v is None:
            out[key] = v
    return out


def published_leaves(path):
    """flatten() of the file, kept to the keys the member role may read (dt/core/disclosure_rules.py KEY_NUMBERS_PUBLISHED): the keys pub.key_number holds. The held-back figures are
    in the file and not in the table, so a comparison with the whole file would report them missing."""
    from dt.core import disclosure_rules
    return {k: v for k, v in flatten(json.loads(pathlib.Path(path).read_text(encoding="utf-8"))).items()
            if disclosure_rules.key_number_listed(k, disclosure_rules.KEY_NUMBERS_PUBLISHED)}


def same_value(published, stored):
    """The stored text equals the published leaf: numbers by value (1 and 1.0 and '1' agree), everything else by text."""
    try:
        return float(published) == float(stored)
    except (TypeError, ValueError):
        return str(published) == str(stored)


def compare(published, stored):
    """(missing_in_db, differing, extra_in_db) of the published flat dict against pub.key_number's {key: value}."""
    missing = sorted(k for k in published if k not in stored)
    differing = sorted(k for k in published if k in stored and not same_value(published[k], stored[k]))
    extra = sorted(k for k in stored if k not in published)
    return missing, differing, extra


IMAGE_SETTING = "PGDT_PUB_RESTORE_IMAGE"


def pg_dump_argv(source):
    """pg_dump of the publication database, up to its own options: in the source container, or the account's own pg_dump over the DSN."""
    cmd = apply_pub.client("pg_dump", source)
    return cmd if source == apply_pub.DSN_ROUTE else ["docker", "exec"] + cmd


def image_of(source):
    """The image the throwaway starts from: the source container's own, or on the DSN route (where the source is another account's container,
    which this account's Docker cannot inspect) the host setting PGDT_PUB_RESTORE_IMAGE."""
    if source == apply_pub.DSN_ROUTE:
        from dt import paths
        try:
            return paths.setting(IMAGE_SETTING)
        except paths.Unset as e:
            sys.exit(str(e))
    return run(["docker", "inspect", "--format", "{{.Config.Image}}", source]).decode().strip()


def psql_in(container, sql=None, data=None, variables=None):
    """Run SQL in the container, or over the DSN when `container` is apply_pub.DSN_ROUTE (read-only there: the source is only read). A -c string is sent on
    stdin so psql variables work in it; values go in as -v name=value and are used as :'name' (quoted by psql), never written into the SQL text."""
    cmd, env = apply_pub.psql_argv(container, read_only=container == apply_pub.DSN_ROUTE)
    for k, v in (variables or {}).items():
        cmd += ["-v", f"{k}={v}"]
    cmd += ["-f", "-"]
    return run(cmd, input=sql.encode("utf-8") if sql is not None else data, **({"env": env} if env else {})).decode("utf-8")


def newest_run_with_key_numbers(container):
    """The run a restore is judged against when none is named: the newest by built_at that has key numbers. Every sealed run keeps the figures it published,
    so merging the runs would call a key that a later file dropped "extra" (display_floor_mw, removed 2026-11-13, is still in the first run)."""
    out = psql_in(container, "SELECT run_id FROM metadata.build_info WHERE run_id IN (SELECT run_id FROM pub.key_number) ORDER BY built_at DESC, run_id DESC LIMIT 1")
    return out.strip() or None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--run-id", default=None)
    ap.add_argument("--require-key-numbers", action="store_true")
    ap.add_argument("--results-jsonl", default=None)
    args = ap.parse_args(argv)
    steps = []
    try:
        code = _run(args, steps)
    except SystemExit as stop:                                                      # a step that failed ends the run with its message
        steps.append(("stopped", "fail", str(stop.code)[:500], args.run_id))
        _write(args, steps)
        raise
    _write(args, steps)
    return code


def _write(args, steps):
    """The steps as check-result rows, when --results-jsonl names a file. A step is (check, status, detail, run_id): the run is named only on the step that judged one
    (the key numbers); the dump, the restore and the privileges are about the whole database."""
    if not args.results_jsonl:
        return
    from dt.publish import check_result
    who = check_result.producer("restore_check")
    out = [check_result.restore_result(check, status, who, detail, run_id) for check, status, detail, run_id in steps]
    pathlib.Path(args.results_jsonl).write_text(check_result.dumps(out), encoding="utf-8", newline="\n")


def _run(args, steps):
    """The five steps; each appends its (check, status, detail, run_id) to `steps` (the caller's list: it is never rebound here). Returns the exit code."""
    source = apply_pub.target()                                                     # the DSN of PGDT_PUB_DSN when it is set, else the container
    spec = yaml.safe_load((HERE / "grants.yml").read_text(encoding="utf-8"))["roles"]
    with tempfile.TemporaryDirectory() as tmp:
        dump = pathlib.Path(tmp) / "pub.dump"
        data = run(pg_dump_argv(source) +["-Fc", "-Z", "6", "-n", "pub", "-n", "pub_internal", "-n", "metadata", "-n", "tenancy"])
        dump.write_bytes(data)
        print(f"1. dumped {DATABASE} from {source}: {len(data):,} bytes")
        steps.append(("dump", "pass", f"dumped {len(data):,} bytes", None))
        subprocess.run(["docker", "rm", "-f", THROWAWAY], capture_output=True)       # only our own throwaway, by name
        # A random password, not trust authentication: the port is published on loopback, and a password costs nothing on a throwaway. Commands inside
        # the container use its local socket, which the image leaves open to the container's own user.
        run(["docker", "run", "-d", "--rm", "--name", THROWAWAY, "-e", f"POSTGRES_PASSWORD={secrets.token_hex(16)}", "-e", f"POSTGRES_DB={DATABASE}",
             "-p", f"127.0.0.1:{PORT}:5432", image_of(source)])
        try:
            for _ in range(90):                                                      # the image restarts its server once while it initialises
                logs = subprocess.run(["docker", "logs", THROWAWAY], capture_output=True).stdout + subprocess.run(
                    ["docker", "logs", THROWAWAY], capture_output=True).stderr
                if logs.count(b"ready to accept connections") >= 2:
                    break
                time.sleep(2)
            else:
                sys.exit("the throwaway container did not come up")
            print(f"2. throwaway container {THROWAWAY} is up on 127.0.0.1:{PORT}")
            for role, s in spec.items():
                psql_in(THROWAWAY, f"CREATE ROLE {role} {'LOGIN' if s.get('login') else 'NOLOGIN'};")
            run(["docker", "cp", str(dump), f"{THROWAWAY}:/tmp/pub.dump"])
            run(["docker", "exec", THROWAWAY, "pg_restore", "-U", apply_pub.ADMIN, "-d", DATABASE, "--exit-on-error", "/tmp/pub.dump"])
            print("3. roles created and dump restored")
            steps.append(("restored", "pass", "roles created and dump restored", None))
            if apply_pub.applied(THROWAWAY) != apply_pub.applied(source):
                sys.exit("the restored copy records other migrations than the source")
            grants = ("SELECT grantee || '|' || table_schema || '.' || table_name || '|' || privilege_type FROM information_schema.role_table_grants "
                      "WHERE grantee LIKE 'pub%' ORDER BY 1")
            if sorted(psql_in(THROWAWAY, grants).splitlines()) != sorted(psql_in(source, grants).splitlines()):
                sys.exit("the restored copy grants the pub roles other table privileges than the source")
            print("4. the restored copy records the source's migrations and gives every pub role the source's table privileges")
            steps.append(("migrations_and_privileges", "pass", "same migrations, same table privileges", None))
            run_id = args.run_id or newest_run_with_key_numbers(THROWAWAY)
            if run_id:
                stored_lines = psql_in(THROWAWAY, "SELECT key || '|' || value FROM pub.key_number WHERE run_id = :'run'", variables={"run": run_id}).splitlines()
            else:
                stored_lines = psql_in(THROWAWAY, "SELECT key || '|' || value FROM pub.key_number").splitlines()
            stored = dict(r.split("|", 1) for r in stored_lines if r)
            if not stored:
                print("5. pub.key_number is empty: key numbers not compared (the build fills it)")
                steps.append(("key_numbers", "fail" if args.require_key_numbers else "skipped", "pub.key_number is empty: not compared", run_id))
                return 1 if args.require_key_numbers else 0
            published = published_leaves(ROOT / "docs" / "key_numbers.json")
            missing, differing, extra = compare(published, stored)
            print(f"5. key numbers: {len(published)} published, {len(stored)} stored; missing {len(missing)}, differing {len(differing)}, extra {len(extra)}")
            for label, keys in (("missing", missing), ("differing", differing), ("extra", extra)):
                for k in keys[:20]:
                    print(f"   {label}: {k}")
            steps.append(("key_numbers", "fail" if (missing or differing or extra) else "pass",
                         f"{len(published)} published, {len(stored)} stored; missing {len(missing)}, differing {len(differing)}, extra {len(extra)}", run_id))
            return 1 if (missing or differing or extra) else 0
        finally:
            subprocess.run(["docker", "rm", "-f", THROWAWAY], capture_output=True)


if __name__ == "__main__":
    sys.exit(main())
