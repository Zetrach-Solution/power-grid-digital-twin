"""pgdt_dbt: PGDT's dbt project, by hand (IWA-123), and after each load Airflow runs for what reads the loaded tables (issue #743).

**The prod target.** Every dbt command of this DAG runs with `--target prod`, so it builds the schema `dbt_prod`, the one production
objects read (`public_data.input_coverage` is a view over `dbt_prod.input_coverage`, migrate_062). It is the only caller of that target:
`dbt/macros/guards.sql` refuses prod unless AIRFLOW_CTX_DAG_ID, which Airflow sets for each task, is this DAG's id. An agent's manual
run takes the profile's default target, dev, and builds `dbt_dev` (dbt/profiles.yml).

Three tasks. The two after dbt_build both depend on it and not on each other, and a red dbt_build skips both:

1. **dbt_build**: `dbt deps` (the locked packages, `dbt/package-lock.yml`, which the build needs), then
   `dbt build` in `dbt/`: the models, then their tests, only while the development database lock is FREE
   (a gate, a migration or a writer outside Airflow that holds it makes the task red). A run started by a
   load selects what reads the loaded sources, pgdt_loaders.dbt_selection(): `source:<name>+` for each dbt
   source of DBT_FEEDS (the flow input among them, so the model input_coverage, a materialized view that dbt
   refreshes in place and never replaces, so the view `public_data.input_coverage` over it survives). The
   models write the `dbt_prod` schema and nothing else. There is no proof task after it: every hand-built
   table a model was compared with is a view over that model now (the last, canonical.substation_pv, since
   migrate_070). It runs in the Airflow pool of the loaders (pgdt_loaders.POOL), so it never starts while a
   loader writes.
2. **confirm_fresh**: `dt/ingest/coverage_refresh.py --check`: red unless the coverage is fresh now.
3. **source_freshness**: `dbt source freshness`, through the same helper and in the same pool as dbt_build, over every source
   with a `freshness` block (the rule is in dbt/models/sources_inputs.yml; #493, slice 3). It reports pass, warn or error for each source:
   a warn leaves the task green, and an error makes it red (dbt's own exit code). It is a sibling of confirm_fresh, so a late
   source never hides the coverage check.

**Scheduled on the loaders' assets, not a clock** (decision 0049, slice 7; issue #743). The public-data
loaders run as Airflow DAGs, `pgdt_load_<family>` (orchestration/pgdt_loaders.py), and each loader task
declares the tables it writes as asset outlets. This DAG's schedule is any update of a table a dbt source
reads (pgdt_loaders.DBT_FEEDS: public_data.flow_measured, the census and the climate mesh tables), so a
green load starts a build; events that arrive while a run is queued or running start one more run after it
(max_active_runs 1). A run's kind is read from `AIRFLOW_CTX_DAG_RUN_ID`, which Airflow gives every task:
only `manual__...` is manual and builds the whole project; any other value, an asset-triggered run or an
unknown one, builds the selection, so a run never builds the whole project by surprise. A load run by hand,
outside Airflow, records no asset event: `public_data.input_coverage` is then stale (contract C15 and the
freshness check say so) until a manual run of this DAG. Two dbt runs at once can exceed dbt_runner's
connection limit; the pool keeps this DAG's builds one at a time.

**Its own environment.** dbt is not in `requirements_lock.txt` (dbt-adapters needs protobuf<7, the
engine's lock has protobuf 7). It has its own uv project, `dbt/pyproject.toml` + `dbt/uv.lock`,
built with `cd dbt && uv sync --frozen`, and the dbt tasks call that venv's `dbt`, never the
engine's Python; `confirm_fresh` runs the engine's Linux Python, which reads pgdt-db through
dt/db as the default read-only role (DT_DB_CONTAINER pinned to it). Like pgdt_verify, no task runs
through Windows interop (decision 0009).

**Where it writes.** The connection is DBT_PORT (default 15432, the warehouse of record's port, dbt's `pinned_port`), DBT_USER (dbt_runner) and DBT_DBNAME
(lab_database), each overridable from the scheduler's environment; DBT_HOST defaults to 127.0.0.1.
None of them is a secret. Before any model, `dbt/macros/guards.sql` refuses any server but the warehouse of record, a
schema other than the target's own (`dbt_prod` here), and a non-local host. DT_DSN and ALLOW_DB_WRITE are pinned empty so
neither arrives from whoever started Airflow (the same pins as pgdt_verify).

**The password** is read by the task itself, at run time, from a file by path (the host setting
`PGDT_DBT_PASSWORD_FILE` of dt/paths.py, from the environment or the host env file: a file outside the
repository; unset, the tasks refuse). It is never taken from the scheduler's environment
(DBT_ENV_SECRET_PASSWORD is pinned empty, so an inherited value cannot be used), never an argument of any
command, never printed, and never in the task's logged command, which holds only the path. A missing,
unreadable or empty file stops the task before dbt starts (fail closed). Reading a file on a Windows drive is not
running Windows code through interop (decision 0009 is about programs). The state folder the lock is read
in is the host setting `PGDT_DAG_STATE_DIR`, the one orchestration/pgdt_pins.py pins; unset, the tasks refuse.

**How a task is judged.** By its exit code alone: 0 succeeds, anything else fails.
"""

import datetime
import os
import pathlib
import sys

import pendulum
from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import DAG, Asset, AssetAny

# The host settings (dt/paths.py), loaded once by orchestration/pgdt_pins.py, and the loaders' assets, declared in orchestration/pgdt_loaders.py:
# neither is a DAG file.
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import pgdt_loaders  # noqa: E402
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
)  # the engine's, for the lock check and `confirm_fresh`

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
# DT_DB_CONTAINER and DT_DB_SUPERUSER are the pins of the dt/db route (orchestration/pgdt_pins.py): `confirm_fresh` reads pgdt-db through it as the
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

# A run's kind, from the run id Airflow gives every task: manual=1 for `manual__...` only; anything else, an empty value included, is a run a load started.
RUN_KIND = 'case "${AIRFLOW_CTX_DAG_RUN_ID:-}" in manual__*) manual=1 ;; *) manual=0 ;; esac'
# The schedule: an update of any table a dbt source reads, recorded by a loader task's outlet (the docstring's "Scheduled on the loaders' assets").
FEEDS = [
    Asset(name=pgdt_loaders.asset_name(t), uri=pgdt_loaders.asset_uri(t))
    for t in pgdt_loaders.DBT_FEEDS
]
TARGET = "prod"  # dbt/profiles.yml: the prod target, schema dbt_prod; this DAG is its only caller (dbt/macros/guards.sql)
AFTER_LOAD = (
    pgdt_loaders.dbt_selection()
)  # what a run a load started builds: every node downstream of each dbt source a loader feeds
COVERAGE_CHECK = "dt/ingest/coverage_refresh.py --check"  # exit 0 fresh, 1 stale, 2 cannot be judged (its FRESH, STALE, UNREADABLE)


def dbt_step(task_id, args, minutes, scheduled=None):
    """`dbt deps`, then one dbt command, from the dbt project's folder, judged by its exit code, in the loaders' pool. `scheduled`, when given, is the
    command a run that is not manual runs instead."""
    if REFUSED:
        command = (
            f'echo "refusing to run: {REFUSED}. dbt runs in its own Linux venv, never through '
            f'interop (decision 0009)" >&2; exit 1'
        )
    elif UNSET:
        command = (
            f'echo "refusing to run: the host setting {" and ".join(UNSET)} is not set, in the environment or in the '
            f'host env file (conf/deploy/host.env.template)" >&2; exit 1'
        )
    else:
        command = (
            f'cd "{DBT_DIR}" && '
            f'if [ ! -x "{DBT}" ]; then '
            f'echo "no dbt environment at {DBT}: run  cd dbt && uv sync --frozen" >&2; exit 1; fi && '
            f"{CHECK_LOCK} && "
            f"{READ_PASSWORD} && "
            f'"{DBT}" deps && '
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
        pool=pgdt_loaders.POOL,  # one at a time with the loaders: a build never starts while a loader writes
    )


def engine_step(task_id, body, minutes):
    """A command of the engine's Linux Python from the checkout's root (the dt/db route to pgdt-db)."""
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
        skip_on_exit_code=None,
        execution_timeout=datetime.timedelta(minutes=minutes),
    )


with DAG(
    dag_id="pgdt_dbt",
    description="dbt build into dbt_prod (the prod target), models and their tests, then source freshness: the whole project by hand, and what reads the loaded sources after each load Airflow runs (IWA-123, #743)",
    schedule=AssetAny(*FEEDS),
    start_date=pendulum.datetime(2026, 11, 28, tz="Asia/Tokyo"),
    catchup=False,
    max_active_runs=1,
    default_args={"owner": OWNER},
    tags=["pgdt", "data-platform", "dbt"],
    doc_md=__doc__,
):
    build = dbt_step("dbt_build", "build", 20, scheduled=f"build --select {AFTER_LOAD}")
    confirm = engine_step("confirm_fresh", f'"{PYTHON}" {COVERAGE_CHECK}', 5)
    freshness = dbt_step("source_freshness", "source freshness", 10)
    build >> confirm
    build >> freshness
