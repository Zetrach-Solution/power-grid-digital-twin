"""The one entry point to Flyway for the warehouse and for pgdt_pub: the CI job's and the operator's.

    python db/flyway/migrate.py --target warehouse|pub info|validate|migrate|baseline

What it does, in this order, and what stops it before Flyway starts:
  1. reads the connection from the DSN file the host setting names (PGDT_MIGRATOR_DSN_FILE for the warehouse, PGDT_PUB_MIGRATOR_DSN_FILE for pub),
     through dt/db's one reader of a DSN file (client.read_only_dsn), which refuses a DSN that carries a password: the password is in the pgpass file;
  2. refuses the frozen baseline through dt/db (client.refuse_frozen_target), then the wrong server: the warehouse must be the warehouse of record
     (system_identifier below), the publication database must be named pgdt_pub;
  3. copies the target's files whose version is above the baseline into a fresh temporary folder, with the script configuration file beside a file
     that has one, so Flyway reads no other file under db/ (db/pub, db/rollback and db/rehearsal are never scanned);
  4. runs the `flyway` executable on PATH with -configFiles and that location, never through a shell, and prints its output.
Flyway is not run against any database by this file's tests.
"""

from __future__ import annotations

import argparse
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib

REPO = pathlib.Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from dt.db import client  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent
COMMANDS = ("info", "validate", "migrate", "baseline")
MIGRATOR_ROLE = "pgdt_migrator"
# The warehouse of record's system_identifier: the pin of migrate_073 and dbt/dbt_project.yml.
WAREHOUSE_SYSTEM_IDENTIFIER = "7715257019992313899"
PUB_DATABASE = "pgdt_pub"

# folder, file-name pattern (group 1 is the version), configuration file, the host setting of the DSN file
TARGETS = {
    "warehouse": {
        "folder": REPO / "db",
        "pattern": re.compile(r"^migrate_(\d+)_.+\.sql$"),
        "config": HERE / "warehouse.toml",
        "setting": "PGDT_MIGRATOR_DSN_FILE",
    },
    "pub": {
        "folder": REPO / "db" / "pub",
        "pattern": re.compile(r"^migrate_pub_(\d+)_.+\.sql$"),
        "config": HERE / "pub.toml",
        "setting": "PGDT_PUB_MIGRATOR_DSN_FILE",
    },
}


def baseline_of(config: pathlib.Path) -> int:
    """The baselineVersion of a configuration file, as a number."""
    return int(tomllib.loads(config.read_text(encoding="utf-8"))["flyway"]["baselineVersion"])


def files_above_baseline(target: str) -> list[pathlib.Path]:
    """The target's migration files whose version is above its baseline, in version order. Only the folder's own files: no subfolder is read."""
    t = TARGETS[target]
    base = baseline_of(t["config"])
    found = []
    for p in t["folder"].iterdir():
        m = t["pattern"].match(p.name)
        if m and p.is_file() and int(m.group(1)) > base:
            found.append((int(m.group(1)), p))
    return [p for _, p in sorted(found)]


def stage(target: str, into: pathlib.Path) -> list[pathlib.Path]:
    """Copy those files, and the script configuration file (`<file>.conf`) beside each that has one, into `into`; the copies."""
    copies = []
    for p in files_above_baseline(target):
        copies.append(pathlib.Path(shutil.copy2(p, into / p.name)))
        conf = p.with_name(p.name + ".conf")
        if conf.is_file():
            shutil.copy2(conf, into / conf.name)
    return copies


def connection(target: str) -> tuple[str, str]:
    """(JDBC URL, user) from the target's DSN file, after the refusals. Stops the process when the setting or the file is wrong, when the server is
    the frozen baseline, or when it is not the right server for the target. Nothing but the DSN's own connection is opened."""
    from psycopg.conninfo import conninfo_to_dict

    setting = TARGETS[target]["setting"]
    dsn = client.read_only_dsn(setting, MIGRATOR_ROLE)
    parts = conninfo_to_dict(dsn)
    dbname = parts.get("dbname") or ""
    if not dbname:
        sys.exit(f"[FATAL] the DSN {setting} names has no dbname. Refusing.")
    # libpq falls back to PGHOST, PGPORT or the Unix socket for what the DSN leaves out, and Flyway's JDBC URL to localhost:5432: the server that
    # is checked below would then not be the one Flyway migrates. So the DSN must name one TCP host and port, and the URL is built from exactly those.
    host = parts.get("host") or ""
    port = parts.get("port") or ""
    if not host or not port:
        sys.exit(f"[FATAL] the DSN {setting} names must give an explicit host and port (no default, no environment fallback). Refusing.")
    if host.startswith("/") or "," in host or "," in port or parts.get("hostaddr") or not port.isdigit():
        sys.exit(f"[FATAL] the DSN {setting} names must give one TCP host and one numeric port (no socket path, no host list, no hostaddr). Refusing.")
    if not parts.get("user"):
        sys.exit(f"[FATAL] the DSN {setting} names has no user. Refusing.")
    if target == "pub" and dbname != PUB_DATABASE:
        sys.exit(f"[FATAL] the DSN {setting} names is for the database {dbname!r}, not {PUB_DATABASE}. Refusing.")
    # dt/db's own refusal of the frozen baseline, on this DSN and as a write (a migration is one), and its reader of the server's identity.
    # DT_DB_CONTAINER (every session sets it) is cleared too, so that no check can read a container's server instead of the DSN's.
    saved = {k: os.environ.get(k) for k in ("DT_DB_ROLE", "DT_DSN", "DT_DB_CONTAINER")}
    os.environ.pop("DT_DB_ROLE", None)
    os.environ.pop("DT_DB_CONTAINER", None)
    os.environ["DT_DSN"] = dsn
    try:
        client.refuse_frozen_target(force=True)
        if target == "warehouse":
            ident = client._server_identity()
            if ident != WAREHOUSE_SYSTEM_IDENTIFIER:
                sys.exit(
                    f"[FATAL] the server {setting} names is not the warehouse of record (its system_identifier is {ident}, "
                    f"expected {WAREHOUSE_SYSTEM_IDENTIFIER}). Refusing."
                )
    finally:  # the process's own environment is not left holding the migrator's DSN
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    jdbc_host = f"[{host}]" if ":" in host else host
    return f"jdbc:postgresql://{jdbc_host}:{port}/{dbname}", parts["user"]


def flyway_argv(target: str, command: str, location: pathlib.Path, url: str, user: str) -> list[str]:
    """The Flyway command line: no shell, and no secret (the password is the pgpass file's)."""
    return [
        "flyway",
        f"-configFiles={TARGETS[target]['config']}",
        f"-locations=filesystem:{location}",
        f"-url={url}",
        f"-user={user}",
        command,
    ]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--target", required=True, choices=sorted(TARGETS))
    ap.add_argument("command", choices=COMMANDS)
    args = ap.parse_args(argv)

    url, user = connection(args.target)
    if shutil.which("flyway") is None:
        sys.exit("[FATAL] the flyway executable is not on PATH. Refusing.")
    with tempfile.TemporaryDirectory(prefix=f"flyway_{args.target}_") as tmp:
        location = pathlib.Path(tmp)
        stage(args.target, location)
        return subprocess.run(flyway_argv(args.target, args.command, location, url, user), check=False).returncode


if __name__ == "__main__":
    sys.exit(main())
