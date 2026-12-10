"""pgdt_check_results: the two check-result producers, run daily at 04:00 Tokyo time, and their rows appended to the check-result table (decision 0049, backlog row 30).

Four tasks; a red sync_clone skips the rest, and ping_alive runs only when every task before it passed:

1. **sync_clone**: `orchestration/wsl/sync_clone.sh` under the clone's lock (orchestration/pgdt_pins.py), as in pgdt_verify, so the producers never run stale code.
2. **freshness**: `dt/publish/freshness_rows.py --results-jsonl`, one row per utility of what is loaded beside what each utility has published. It reads the
   development database (`pgdt-db`, the view `public_data.input_coverage`) as the default read-only role through dt/db. It exits 0 whatever the rows say:
   a `warn` or `fail` row is a result, not a failed run.
3. **restore_check**: `db/pub/restore_check.py --results-jsonl`, one row per step: the publication database is dumped, restored into its own throwaway container
   (`pgdt_pub_restore_check`, 127.0.0.1:55498, no volume, removed at the end) and the copy compared with the source. The source container `pgdt_pub` is only read.
   It exits 1 when a step fails, and then the task is red, after its rows are loaded.
4. **ping_alive**: `orchestration/liveness_ping.py check-results`, the Healthchecks check `pgdt-check-results` of orchestration/healthchecks_sync.py: both
   producers ran, their rows are in the table, and the restore check passed. A red or missed night sends nothing, and the silence is the alarm.

**What each producer task does.** It runs the producer into a JSON lines file in a temporary folder of its own, then appends that file to `metadata.check_result`
in `pgdt_pub` with `db/pub/load_check_results.py --apply`, which needs `ALLOW_DB_WRITE=1`. The flag is set on the loader's command line alone; every task's
environment pins it empty, as in every DAG here, so the producer itself runs without it. The load runs whatever the producer's exit code, when the file holds
rows: a failed step is a row too (restore_check writes `restore.stopped` when a step stops the run). The task's exit code is the loader's when the load fails,
else the producer's. The table is append-only and each row has its own result id, so a retried task adds its new rows and changes none. The folder is removed
when the task ends.

**Where the interval is read.** GET /v1/checks serves each check's expected interval, derived from this DAG's `schedule` (dt/publish/check_result.py
`expected()` reads the DAG files under orchestration/dags as text, beside conf/deploy/host_tasks.yaml). The interval follows a change of SCHEDULE here with
no other change.

**Why 04:00.** After the nightly backups (01:45 to about 03:15, the warehouse backup at 02:00, its seal at 02:30, the publication backup at 02:50) and the
Airflow database backup (03:15, its 30-minute limit ends by 03:45), and early enough to end before pgdt_verify (05:00), which fast-forwards the same clone. The lock is held for the sync
alone, so a task still running at 05:00 would read a clone that moves under it (restore_check reads docs/key_numbers.json at its last step). The
longest path is the sum of its task limits: sync_clone 12, restore_check 30, ping_alive 2, 44 minutes, so a run ends by 04:44 at the latest; a manual run on
2026-11-27 took about 7 minutes. PGDT_Retention (03:40, two-hour limit) may still run at 04:00, as it could at 04:20.

**How it runs.** In Ubuntu, in the Linux clone and its Linux project environment, from the checkout's root; never through WSL interop (decision 0009). Both
producers and the loader reach their database through `docker exec` (Docker Desktop's WSL integration). The publication container is pinned to `pgdt_pub`
(`DT_PUB_CONTAINER`); the development database to `pgdt-db`, with DT_DSN, ALLOW_DB_WRITE, DT_DB_SUPERUSER and BASH_ENV empty, as pgdt_pins.ENV gives them.
On an account whose Docker cannot see `pgdt_pub` (pgdt-svc on ESI), restore_check and the loader reach it over the DSN of the host setting PGDT_PUB_DSN
instead (db/pub/apply_pub.py `target()`; RUNBOOK, "The publication database over a DSN"). It is pinned empty here, so it comes from the account's host env file alone.
"""

import datetime
import pathlib
import sys

import pendulum
from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import DAG

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from pgdt_pins import ENV as PINS_ENV  # noqa: E402
from pgdt_pins import (
    OWNER,
    PINNED,
    PUB_CONTAINER,
    PUB_DSN,
    PYTHON,
    REFUSED,
    REPO,
    SYNC_MINUTES,
    sync_command,
)

ENV = {
    **PINS_ENV,
    "DT_PUB_CONTAINER": PUB_CONTAINER,
    PUB_DSN: "",  # from the account's host env file alone (pgdt_pins.PUB_DSN)
    "WSLENV": ":".join(PINNED + ("DT_PUB_CONTAINER", PUB_DSN)),
}
LOADER = "db/pub/load_check_results.py"
RESULTS_FLAG = "--results-jsonl"  # dt/publish/check_result.py RESULTS_FLAG: a producer writes rows only when it is given this file

# The two producers of dt/publish/check_result.py producers(): (task id, script, minutes).
PRODUCERS = (
    ("freshness", "dt/publish/freshness_rows.py", 10),
    (
        "restore_check",
        "db/pub/restore_check.py",
        30,
    ),  # a dump, a throwaway container and a restore; each of its commands has a 15-minute limit
)

SCHEDULE = "0 4 * * *"


def _refuse(task_id, minutes):
    return BashOperator(
        task_id=task_id,
        bash_command=(
            f'echo "refusing to run: {REFUSED}. Tasks run in the Linux clone and its '
            f'.venv, never through interop (decision 0009)" >&2; exit 1'
        ),
        env=ENV,
        append_env=True,
        skip_on_exit_code=None,
        execution_timeout=datetime.timedelta(minutes=minutes),
    )


def _task(task_id, command, minutes):
    if REFUSED:
        return _refuse(task_id, minutes)
    return BashOperator(
        task_id=task_id,
        bash_command=command,
        env=ENV,
        append_env=True,  # keep PATH and HOME; ENV's values win over the caller's
        skip_on_exit_code=None,  # every non-zero exit fails; 99 must not read as "skipped"
        execution_timeout=datetime.timedelta(minutes=minutes),
    )


def _in_repo(body):
    return (
        f'cd "{REPO}" && '
        f'if [ ! -x "{PYTHON}" ]; then '
        f'echo "no Linux project environment at {PYTHON}: run orchestration/wsl/install_linux_env.sh" >&2; '
        f"exit 1; fi && "
        f'echo "running $(git rev-parse --abbrev-ref HEAD) at $(git rev-parse --short HEAD)" && '
        f"{body}"
    )


def produce_and_load(task_id, script, minutes):
    """The producer into a file of its own temporary folder, then the file appended to the check-result table; see the module's docstring."""
    body = (
        'out="$(mktemp -d)" && trap \'rm -rf "$out"\' EXIT && '
        f'{{ "{PYTHON}" {script} {RESULTS_FLAG} "$out/rows.jsonl"; rc=$?; }}; '
        'if [ ! -s "$out/rows.jsonl" ]; then echo "the producer wrote no rows (exit $rc)" >&2; exit 1; fi; '
        f'ALLOW_DB_WRITE=1 "{PYTHON}" {LOADER} "$out/rows.jsonl" --apply || exit 1; '
        'exit "$rc"'
    )
    return _task(task_id, _in_repo(body), minutes)


with DAG(
    dag_id="pgdt_check_results",
    description="Sync the clone, run the freshness and restore check-result producers and append their rows to pgdt_pub, daily at 04:00 JST",
    schedule=SCHEDULE,
    start_date=pendulum.datetime(2026, 11, 28, tz="Asia/Tokyo"),
    catchup=False,
    max_active_runs=1,
    default_args={"owner": OWNER},
    tags=["pgdt", "data-platform", "check-results"],
    doc_md=__doc__,
) as dag:
    sync = (
        _refuse("sync_clone", SYNC_MINUTES)
        if REFUSED
        else BashOperator(
            task_id="sync_clone",
            bash_command=sync_command(),
            env=ENV,
            append_env=True,
            skip_on_exit_code=None,
            # the lock wait and a possible environment rebuild (pgdt_pins)
            execution_timeout=datetime.timedelta(minutes=SYNC_MINUTES),
        )
    )
    alive = _task(
        "ping_alive", _in_repo(f'"{PYTHON}" orchestration/liveness_ping.py check-results'), 2
    )
    for task_id, script, minutes in PRODUCERS:
        producer = produce_and_load(task_id, script, minutes)
        sync >> producer
        producer >> alive
