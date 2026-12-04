"""pgdt_research_compare: the research lane's weekly comparison, read-only, weekly
(decision 0019 phase 0, IWA-147).

One task: `orchestration/weekly_compare.py`. It scores every candidate registered in
`orchestration/research_candidates.yaml` against the frozen v6.5 baseline (both by
calling the validator's own scorers in `dt/validate`, truth read from the database
read-only, the candidate's own estimate read straight from its file) and posts a
short markdown summary to Linear (IWA-148, "[research lane] Weekly method comparison
(standing log)") — the metric table, the delta against the baseline, n, and a
provenance line naming each candidate's MLflow run, file hash and scorer commit. The
baseline is always named by its own MLflow run id in the summary, never "latest".
Full detail stays in MLflow; nothing here builds a report page (the project lead's
standing rule, 2026-09-17).

**Idempotent.** A rerun this week does not rescore a candidate whose file and scorer
commit are unchanged since the last run — it reuses that run's numbers. A schedule
catch-up or a manual retrigger is safe.

**Fails loudly, never silently.** A candidate whose file is missing or unreadable is
named, with why, in the summary, and the task itself fails (`weekly_compare.py`
exits non-zero) — a run with an unnoticed skipped candidate is exactly the outcome
this guards against.

**Read-only, throughout**, the same as `pgdt_verify`: nothing here writes to any
database, and nothing here writes to the Paper A workspace or the candidates' own
files — it only reads them.

**How it runs.** In the Linux clone (`~/pgdt/repo`) and its Linux project
environment, from the checkout's root, the same as every other DAG here (decision
0009) — never through WSL interop. It needs the MLflow tracking server up
(`orchestration/wsl/start_mlflow.sh`).

**`LINEAR_API_KEY` missing does not stop the run from being useful** (review of
Zetrach-Solution/power-grid-dt-history#116): this task does not pre-check for it. `weekly_compare.py` already degrades
correctly on its own — it scores every candidate, records the summary as an MLflow
artifact, prints it, and only then tries to post; a missing or bad key fails just
that step, by name, and the task still exits non-zero (Airflow marks it failed,
correctly, since the Linear log did not get its entry) — but every candidate is
still scored and the week's result is not lost. A pre-check here would refuse the
whole run before any of that happened, which is worse than the failure it is
avoiding.
"""

import datetime
import os
import pathlib
import sys

import pendulum
from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import DAG

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from pgdt_pins import OWNER  # noqa: E402  (orchestration/pgdt_pins.py, not a DAG file)

REPO = os.environ.get("PGDT_REPO") or str(pathlib.Path(__file__).resolve().parents[2])
PYTHON = os.environ.get("PGDT_PYTHON") or f"{REPO}/.venv/bin/python"
MLFLOW_TRACKING_URI = os.environ.get("MLFLOW_TRACKING_URI", "http://127.0.0.1:5500")
RESEARCH_ISSUE = os.environ.get("PGDT_RESEARCH_ISSUE", "IWA-148")


def _interop(path):
    p = str(path)
    if p.startswith("/mnt/"):
        return f"{p} is on a Windows drive (/mnt/)"
    if p.lower().endswith(".exe"):
        return f"{p} is a Windows program (.exe)"
    return None


REFUSED = _interop(REPO) or _interop(PYTHON)

# The database side is read-only, the same pin pgdt_verify uses: DT_DSN and
# ALLOW_DB_WRITE are blanked so neither can arrive from whoever started Airflow, and
# WSLENV lists them so an unlisted stray value from the Windows side of a `wsl.exe`
# call cannot substitute in. LINEAR_API_KEY is deliberately NOT in this list: it must
# reach the task from the environment Airflow itself was started with (append_env
# keeps that), and blanking it here would make every run fail to post, quietly
# indistinguishable from the key never having been set at all.
PINNED = ("DT_DB_CONTAINER", "DT_DSN", "ALLOW_DB_WRITE", "PYTHONUTF8", "MLFLOW_TRACKING_URI")
ENV = {
    "DT_DB_CONTAINER": "pgdt-db",
    "DT_DSN": "",
    "ALLOW_DB_WRITE": "",
    "DT_DB_SUPERUSER": "",  # as pgdt_pins.ENV: a caller cannot unlock the superuser
    "PYTHONUTF8": "1",
    "BASH_ENV": "",
    "WSLENV": ":".join(PINNED),
    "MLFLOW_TRACKING_URI": MLFLOW_TRACKING_URI,
    "MLFLOW_DISABLE_AGENT_HINT": "1",
}

if REFUSED:
    _compare = BashOperator(
        task_id="weekly_compare",
        bash_command=(
            f'echo "refusing to run: {REFUSED}. Tasks run in the Linux clone and its '
            f'.venv, never through interop (decision 0009)" >&2; exit 1'
        ),
        env=ENV,
        append_env=True,
        skip_on_exit_code=None,
        execution_timeout=datetime.timedelta(minutes=5),
    )
else:
    _compare = BashOperator(
        task_id="weekly_compare",
        bash_command=(
            f'cd "{REPO}" && '
            f'if [ ! -x "{PYTHON}" ]; then '
            f'echo "no Linux project environment at {PYTHON}: run orchestration/wsl/install_linux_env.sh" >&2; '
            f"exit 1; fi && "
            f'echo "comparing at $(git rev-parse --abbrev-ref HEAD) $(git rev-parse --short HEAD)" && '
            f'"{PYTHON}" orchestration/weekly_compare.py --issue "{RESEARCH_ISSUE}"'
        ),
        env=ENV,
        append_env=True,
        skip_on_exit_code=None,
        execution_timeout=datetime.timedelta(minutes=30),
    )

with DAG(
    dag_id="pgdt_research_compare",
    description="The research lane's weekly comparison against the frozen baseline, read-only (IWA-147)",
    schedule="@weekly",
    start_date=pendulum.datetime(2026, 9, 17, tz="Asia/Tokyo"),
    catchup=False,
    max_active_runs=1,
    default_args={"owner": OWNER},
    tags=["pgdt", "read-only", "research-lane"],
    doc_md=__doc__,
):
    _compare  # noqa: B018  (the operator is built above, outside this DAG context; attaching it changes what Airflow runs, so this lint change leaves it)
