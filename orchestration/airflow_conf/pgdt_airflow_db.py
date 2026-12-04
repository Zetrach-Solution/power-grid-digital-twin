"""The connection to Airflow's metadata database, made from the host settings (backlog row 22, the architecture review of 2026-11-26).

Airflow keeps its own state (DAGs, DAG runs, task instances, its users' sessions) in PostgreSQL: the container pgdt_airflow_db of
docker-compose.yml (service airflow_db, profile airflow), published on 127.0.0.1 only. HOST, PORT, DATABASE and USER below are the
compose file's (tests/unit/test_airflow_metadata_db.py holds the two together); none of them is a secret. The port is the host setting
PGDT_AIRFLOW_DB_PORT when it is set (the data platform account pgdt-svc's unit pgdt-airflow-db.service publishes the container there,
conf/deploy/host_tasks.yaml), else PORT, the compose file's. The password is the one
secret: it is read, every time, from the file the host setting PGDT_AIRFLOW_DB_PASSWORD_FILE names (dt/paths.py: the environment,
else the host env file; conf/deploy/host.env.template), and it is never kept anywhere else.

    python3 -I orchestration/airflow_conf/pgdt_airflow_db.py

prints the SQLAlchemy URL, password included, with no newline, and exits 0; or says on stderr why it cannot, naming the setting or
the file and never a value, and exits 1. orchestration/wsl/airflow_env.sh names this command in
AIRFLOW__DATABASE__SQL_ALCHEMY_CONN_CMD, so Airflow runs it whenever it reads [database] sql_alchemy_conn: the URL is in no
environment variable, no airflow.cfg and no command line. Airflow derives the URL of its async engine (the API server's) from it,
postgresql+asyncpg.

It uses the standard library only and loads dt/paths.py by its file, because Airflow's own Python has no PGDT package; it runs
nothing when imported.
"""
import importlib.util
import pathlib
import sys
import urllib.parse

HOST = "127.0.0.1"
PORT = 55434                              # the default: the compose file's; the host setting PORT_SETTING wins when set
DATABASE = "airflow"
USER = "airflow"
DRIVER = "postgresql+psycopg2"            # Airflow's documented driver for PostgreSQL; the async engine gets postgresql+asyncpg
PASSWORD_SETTING = "PGDT_AIRFLOW_DB_PASSWORD_FILE"
PORT_SETTING = "PGDT_AIRFLOW_DB_PORT"
CONTAINER = "pgdt_airflow_db"             # container_name in docker-compose.yml
SERVICE = "airflow_db"                    # its service name there


class Unavailable(RuntimeError):
    """The connection cannot be made: the setting is unset, or its file is missing, unreadable or empty. The message names no value."""


def _paths():
    """dt/paths.py of the checkout this file is in, as a module."""
    spec = importlib.util.spec_from_file_location("pgdt_host_paths", pathlib.Path(__file__).resolve().parents[2] / "dt" / "paths.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def read_password(path):
    """The first line of the password file, a UTF-8 byte order mark and the line end dropped. Missing, unreadable or empty raises."""
    try:
        text = pathlib.Path(path).read_text(encoding="utf-8-sig")
    except OSError as e:
        raise Unavailable(f"the password file {path} (host setting {PASSWORD_SETTING}) cannot be read: {e.strerror or type(e).__name__}") from e
    lines = text.splitlines()
    password = lines[0].strip() if lines else ""
    if not password:
        raise Unavailable(f"the password file {path} (host setting {PASSWORD_SETTING}) is empty")
    return password


def port(paths, environ=None):
    """The host setting PORT_SETTING as a TCP port, or PORT when it is unset. Anything but a whole number from 1 to 65535 raises."""
    value = paths.setting(PORT_SETTING, required=False, environ=environ)
    if value is None:
        return PORT
    if not value.isdigit() or not 1 <= int(value) <= 65535:
        raise Unavailable(f"the host setting {PORT_SETTING} is {value!r}, not a TCP port (a whole number from 1 to 65535)")
    return int(value)


def params(environ=None):
    """{host, port, dbname, user, password}: the libpq keywords of the connection."""
    paths = _paths()
    try:
        file = paths.setting(PASSWORD_SETTING, environ=environ)
    except paths.Unset as e:
        raise Unavailable(str(e)) from e
    return {"host": HOST, "port": port(paths, environ), "dbname": DATABASE, "user": USER, "password": read_password(file)}


def url(environ=None):
    """The SQLAlchemy URL Airflow reads as [database] sql_alchemy_conn, the password quoted for a URL."""
    p = params(environ)
    return f"{DRIVER}://{p['user']}:{urllib.parse.quote(p['password'], safe='')}@{p['host']}:{p['port']}/{p['dbname']}"


def main(argv=None, environ=None):
    if argv:
        print("usage: python3 -I orchestration/airflow_conf/pgdt_airflow_db.py   (no arguments)", file=sys.stderr)
        return 2
    try:
        value = url(environ)
    except Unavailable as e:
        print(f"pgdt_airflow_db: {e}", file=sys.stderr)
        return 1
    sys.stdout.write(value)                # no newline: Airflow takes the command's output as the URL itself
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
