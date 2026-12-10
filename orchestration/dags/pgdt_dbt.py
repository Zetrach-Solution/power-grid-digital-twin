"""pgdt_dbt: PGDT's dbt project, by hand (IWA-123), and after each flow load for what reads the flow input (migrate_058).

**The prod target.** Every dbt command of this DAG runs with `--target prod`, so it builds the schema `dbt_prod`, the one production
objects read (`public_data.input_coverage` is a view over `dbt_prod.input_coverage`, migrate_062). It is the only caller of that target:
`dbt/macros/guards.sql` refuses prod unless AIRFLOW_CTX_DAG_ID, which Airflow sets for each task, is this DAG's id. An agent's manual
run takes the profile's default target, dev, and builds `dbt_dev` (dbt/profiles.yml).

Four tasks, in order; a red task skips the ones after it, and so does a skipped `due`:

0. **due**: whether this run builds. A manual run always does. A scheduled run (every 15 minutes) builds
   only when `dt/ingest/coverage_refresh.py --check` says `public_data.input_coverage` is stale, that is
   when a successful flow load is newer than its `refreshed_at`, and is skipped (exit 99) when it is fresh
   or while the development database lock is held (a load or a migration is running; the next run looks
   again). It is red when the lock is stale or unusable, or when the coverage cannot be read (a build would
   not repair a missing view).
1. **firewall_check**: `dbt deps` (the locked packages, `dbt/package-lock.yml`, which the parse and the build
   need), `dbt parse`, then `dbt/firewall_check.py` over the manifest it wrote. Fails if any
   source, any node's SQL or any dependency names a table the validation firewall forbids
   (firewall_scope.FORBIDDEN, the validation and proprietary schemas). It is the second line; the
   first is the database role (dbt/grants.yml). Nothing is built if it fails.
2. **dbt_build**: `dbt build` in `dbt/`: the models, then their tests. A
   scheduled run selects only what reads the flow input, `source:public_data.flow_estimation_input+`
   (today the model input_coverage: a materialized view that dbt refreshes in place and never replaces, so
   the view `public_data.input_coverage` over it survives). The models write the `dbt_prod` schema and
   nothing else. There is no proof task after it: every hand-built table a model was compared with is
   a view over that model now (the last, canonical.substation_pv, since migrate_070).
3. **confirm_fresh**: `dt/ingest/coverage_refresh.py --check` again: red unless the coverage is fresh now.

**Why a schedule and not a trigger.** The flow loaders run by hand, outside Airflow, so no asset event
tells Airflow that a load happened (decision 0049, slice 7, schedules on one once the loaders emit it).
The load record in `metadata.raw_ingestion` does, and `due` reads it. The loaders call nothing: a loader
holds the database lock until it exits, so one build follows a load of several utilities. A run's kind is
read from `AIRFLOW_CTX_DAG_RUN_ID`, which Airflow gives every task: only `manual__...` is manual, and an
unknown value is treated as scheduled, so a run never builds the whole project by surprise. Two dbt runs
at once can exceed dbt_runner's connection limit; the later one fails red, and the next scheduled run
builds again if the coverage is still stale.

**Its own environment.** dbt is not in `requirements_lock.txt` (dbt-adapters needs protobuf<7, the
engine's lock has protobuf 7). It has its own uv project, `dbt/pyproject.toml` + `dbt/uv.lock`,
built with `cd dbt && uv sync --frozen`, and the dbt tasks call that venv's `dbt`, never the
engine's Python; `due` and `confirm_fresh` run the engine's Linux Python, which reads pgdt-db through
dt/db as the default read-only role (DT_DB_CONTAINER pinned to it). Like pgdt_verify, no task runs
through Windows interop (decision 0009).

**Where it writes.** The connection is DBT_PORT (default 15432, the warehouse of record's port, dbt's `pinned_port`), DBT_USER (dbt_runner) and DBT_DBNAME
(lab_database), each overridable from the scheduler's environment; DBT_HOST defaults to 127.0.0.1.
None of them is a secret. Before any model, `dbt/macros/guards.sql` refuses the frozen baseline, a
schema other than the target's own (`dbt_prod` here), and a non-local host. DT_DSN and ALLOW_DB_WRITE are pinned empty so
neither arrives from whoever started Airflow (the same pins as pgdt_verify).

**The password** is read by the task itself, at run time, from a file by path (the host setting
`PGDT_DBT_PASSWORD_FILE` of dt/paths.py, from the environment or the host env file: a file outside the
repository; unset, the two tasks that connect refuse). It is never taken from the scheduler's environment
(DBT_ENV_SECRET_PASSWORD is pinned empty, so an inherited value cannot be used), never an argument of any
command, never printed, and never in the task's logged command, which holds only the path. A missing,
unreadable or empty file stops the task before dbt starts (fail closed). `firewall_check` never
connects, so it gets a placeholder and does not read the file. Reading a file on a Windows drive is not
running Windows code through interop (decision 0009 is about programs). The state folder the lock is read
in is the host setting `PGDT_DAG_STATE_DIR`, the one orchestration/pgdt_pins.py pins; unset, the same two
tasks refuse.

**How a task is judged.** By its exit code alone: 0 succeeds, anything else fails, except `due`'s 99,
which skips the run.
"""

import datetime
import os
import pathlib
import sys

import pendulum
from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import DAG

# The host settings (dt/paths.py), loaded once by orchestration/pgdt_pins.py, which is not a DAG file.
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from pgdt_pins import ENV as PINS_ENV  # noqa: E402
from pgdt_pins import OWNER, paths, read_secret_file
from pgdt_pins import PINNED as PINS_PINNED

REPO = os.environ.get("PGDT_REPO") or str(pathlib.Path(__file__).resolve().parents[2])
DBT_DIR = f"{REPO}/dbt"
DBT = os.environ.get("PGDT_DBT") or f"{DBT_DIR}/.venv/bin/dbt"


def _interop(path):
    """Why `path` would run Windows code through WSL interop, or None (decision 0009 section 1)."""
    p = str(path)
    if p.startswith("/mnt/"):
        return f"{p} is on a Windows drive (/mnt/)"
    if p.lower().endswith(".exe"):
        return f"{p} is a Windows program (.exe)"
    return None


REFUSED = _interop(REPO) or _interop(DBT)

PYTHON = (
    os.environ.get("PGDT_PYTHON") or f"{REPO}/.venv/bin/python"
)  # the engine's, for firewall_check.py (reads yaml and governance/)

STATE_DIR = (
    paths.setting("PGDT_DAG_STATE_DIR", required=False) or ""
)  # the state folder as this host sees it (the same value as pgdt_pins.STATE_DIR)

PASSWORD_FILE = paths.setting("PGDT_DBT_PASSWORD_FILE", required=False) or ""
UNSET = [
    name
    for name, value in (
        ("PGDT_DAG_STATE_DIR", STATE_DIR),
        ("PGDT_DBT_PASSWORD_FILE", PASSWORD_FILE),
    )
    if not value
]

PINNED = tuple(
    dict.fromkeys(
        ("DT_DSN", "ALLOW_DB_WRITE", "DBT_PROFILES_DIR", "DBT_ENV_SECRET_PASSWORD") + PINS_PINNED
    )
)
# DT_DB_CONTAINER and DT_DB_SUPERUSER are the pins of the dt/db route (orchestration/pgdt_pins.py): `due` and `confirm_fresh` read pgdt-db through it as the
# default read-only role. dbt does not read them.
ENV = {
    "DT_DSN": "",
    "ALLOW_DB_WRITE": "",
    "PYTHONUTF8": "1",
    "DBT_PROFILES_DIR": DBT_DIR,
    "DT_DB_CONTAINER": PINS_ENV["DT_DB_CONTAINER"],
    "DT_DB_SUPERUSER": "",
    "BASH_ENV": "",
    "WSLENV": ":".join(PINNED),
    "DBT_PORT": os.environ.get("DBT_PORT") or "15432",
    "DBT_USER": os.environ.get("DBT_USER") or "dbt_runner",
    "DBT_DBNAME": os.environ.get("DBT_DBNAME") or "lab_database",
    "DBT_ENV_SECRET_PASSWORD": "",
}  # pinned empty: only the file below can supply it, never the scheduler's environment

# Read at run time, inside the task's own shell, by the one secret-file reader of orchestration/pgdt_pins.py: exported into dbt's environment,
# never an argument of any command, never traced (set +x). Only the path is in the logged command.
READ_PASSWORD = read_secret_file(
    "DBT_ENV_SECRET_PASSWORD", PASSWORD_FILE, "the dbt_runner password"
)
# A run that connects takes no part while the development database's lock is held: the merge gate, a loader or a migration is using it.
# dt.db.lock --status exits 0 only for FREE (1 held, 2 stale, 3 unusable), so anything else, or a missing Python, stops the task.
CHECK_LOCK = (
    f'cd "{REPO}" && PGDT_STATE_DIR="{STATE_DIR}" "{PYTHON}" -m dt.db.lock --status >&2 || '
    '{ echo "the development database lock is not FREE; refusing to run dbt" >&2; exit 1; }; '
    f'cd "{DBT_DIR}"'
)
NO_PASSWORD = "export DBT_ENV_SECRET_PASSWORD=not-used-by-parse"  # dbt parse renders the profile but never connects

# A run's kind, from the run id Airflow gives every task: manual=1 for `manual__...` only; anything else, an empty value included, is a scheduled run.
RUN_KIND = 'case "${AIRFLOW_CTX_DAG_RUN_ID:-}" in manual__*) manual=1 ;; *) manual=0 ;; esac'
SCHEDULE = "*/15 * * * *"
TARGET = "prod"  # dbt/profiles.yml: the prod target, schema dbt_prod; this DAG is its only caller (dbt/macros/guards.sql)
AFTER_LOAD = "source:public_data.flow_estimation_input+"  # what a scheduled run builds: every node downstream of the flow input
COVERAGE_CHECK = "dt/ingest/coverage_refresh.py --check"  # exit 0 fresh, 1 stale, 2 cannot be judged (its FRESH, STALE, UNREADABLE)
SKIPPED = 99


def dbt_step(task_id, args, minutes, password=True, scheduled=None):
    """One dbt command from the dbt project's folder, judged by its exit code. `scheduled`, when given, is the command a scheduled run runs instead."""
    if REFUSED:
        command = (
            f'echo "refusing to run: {REFUSED}. dbt runs in its own Linux venv, never through '
            f'interop (decision 0009)" >&2; exit 1'
        )
    elif password and UNSET:
        command = (
            f'echo "refusing to run: the host setting {" and ".join(UNSET)} is not set, in the environment or in the '
            f'host env file (conf/deploy/host.env.template)" >&2; exit 1'
        )
    else:
        command = (
            f'cd "{DBT_DIR}" && '
            f'if [ ! -x "{DBT}" ]; then '
            f'echo "no dbt environment at {DBT}: run  cd dbt && uv sync --frozen" >&2; exit 1; fi && '
            f"{(CHECK_LOCK + ' && ') if password else ''}"
            f"{READ_PASSWORD if password else NO_PASSWORD} && "
            + (
                f'"{DBT}" {args} --target {TARGET}'
                if scheduled is None
                else f'{{ {RUN_KIND}; }} && if [ "$manual" = 1 ]; then set -- {args}; else set -- {scheduled}; fi && "{DBT}" "$@" --target {TARGET}'
            )
        )
    return BashOperator(
        task_id=task_id,
        bash_command=command,
        env=ENV,
        append_env=True,
        skip_on_exit_code=None,
        execution_timeout=datetime.timedelta(minutes=minutes),
    )


def firewall_step(minutes):
    """dbt deps (the packages of package-lock.yml, which the parse and the build after it need), dbt parse, then the firewall check over
    its manifest, all from dbt/. No database is read: parse needs only the profile's values, not a connection."""
    refused = REFUSED or _interop(PYTHON)
    if refused:
        return dbt_step("firewall_check", "parse", minutes, password=False)  # refuses, saying why
    return BashOperator(
        task_id="firewall_check",
        bash_command=(
            f'cd "{DBT_DIR}" && '
            f'if [ ! -x "{DBT}" ] || [ ! -x "{PYTHON}" ]; then '
            f'echo "need {DBT} (cd dbt && uv sync --frozen) and {PYTHON}" >&2; exit 1; fi && '
            f"{NO_PASSWORD} && "
            f'"{DBT}" deps && "{DBT}" parse --target {TARGET} && "{PYTHON}" firewall_check.py target/manifest.json'
        ),
        env=ENV,
        append_env=True,
        skip_on_exit_code=None,
        execution_timeout=datetime.timedelta(minutes=minutes),
    )


def engine_step(task_id, body, minutes, skip=None):
    """A command of the engine's Linux Python from the checkout's root (the dt/db route to pgdt-db); `skip` is the exit code Airflow reads as skipped."""
    refused = REFUSED or _interop(PYTHON)
    if refused:
        command = f'echo "refusing to run: {refused}. Tasks run in the Linux clone and its .venv, never through interop (decision 0009)" >&2; exit 1'
    elif UNSET:
        command = (
            f'echo "refusing to run: the host setting {" and ".join(UNSET)} is not set, in the environment or in the '
            f'host env file (conf/deploy/host.env.template)" >&2; exit 1'
        )
    else:
        command = (
            f'cd "{REPO}" || exit 1; '
            f'if [ ! -x "{PYTHON}" ]; then echo "no Linux project environment at {PYTHON}" >&2; exit 1; fi; '
            f'export PGDT_STATE_DIR="{STATE_DIR}"; '  # the state folder every DAG pins (orchestration/pgdt_pins.py)
            f"{body}"
        )
    return BashOperator(
        task_id=task_id,
        bash_command=command,
        env=ENV,
        append_env=True,
        skip_on_exit_code=skip,
        execution_timeout=datetime.timedelta(minutes=minutes),
    )


# Whether this run builds (the docstring's task 0). The lock is read first: a manual run is refused while a load holds it, as dbt_build would refuse it.
DUE = (
    f"{RUN_KIND}; "
    f'PGDT_STATE_DIR="{STATE_DIR}" "{PYTHON}" -m dt.db.lock --status >&2; lock=$?; '
    'if [ "$lock" = 1 ] && [ "$manual" = 1 ]; then echo "the development database lock is held; refusing to run dbt" >&2; exit 1; fi; '
    f'if [ "$lock" = 1 ]; then echo "the development database lock is held (a load or a migration): the next run looks again"; exit {SKIPPED}; fi; '
    'if [ "$lock" != 0 ]; then echo "the development database lock is stale or unusable (exit $lock); refusing to run dbt" >&2; exit 1; fi; '
    'if [ "$manual" = 1 ]; then echo "a manual run: the whole project"; exit 0; fi; '
    f'"{PYTHON}" {COVERAGE_CHECK}; c=$?; '
    f'if [ "$c" = 0 ]; then exit {SKIPPED}; fi; '
    f'if [ "$c" = 1 ]; then echo "stale: building {AFTER_LOAD}"; exit 0; fi; '
    'echo "the coverage cannot be judged (exit $c); a build would not repair it" >&2; exit 1'
)


with DAG(
    dag_id="pgdt_dbt",
    description="dbt build into dbt_prod (the prod target), models and their tests: the whole project by hand, and what reads the flow input after each load (IWA-123, migrate_058)",
    schedule=SCHEDULE,
    start_date=pendulum.datetime(2026, 11, 28, tz="Asia/Tokyo"),
    catchup=False,
    max_active_runs=1,
    default_args={"owner": OWNER},
    tags=["pgdt", "data-platform", "dbt"],
    doc_md=__doc__,
):
    due = engine_step("due", DUE, 5, skip=SKIPPED)
    firewall = firewall_step(5)
    build = dbt_step("dbt_build", "build", 20, scheduled=f"build --select {AFTER_LOAD}")
    confirm = engine_step("confirm_fresh", f'"{PYTHON}" {COVERAGE_CHECK}', 5)
    due >> firewall >> build >> confirm
