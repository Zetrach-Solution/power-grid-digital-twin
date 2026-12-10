"""The pgdt_check_results DAG (orchestration/dags/pgdt_check_results.py, backlog row 30), without Airflow.

CI has no Airflow, so the DAG file is loaded against small stand-ins for the names it imports, and the tasks it builds are inspected: what each runs, the
environment it gets, and how it is judged. A producer task's command is also run in bash against a stand-in Python, to show that the rows are loaded whatever the
producer's exit code and that only the loader is given the write opt-in.
"""
import importlib.util
import os
import pathlib
import re
import shutil
import subprocess
import sys
import types

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
DAG_FILE = REPO / "orchestration" / "dags" / "pgdt_check_results.py"


class _Task:
    made: list = []
    edges: list = []

    def __init__(self, task_id, **kw):
        self.task_id = task_id
        self.kw = kw
        _Task.made.append(self)

    def __rshift__(self, other):
        _Task.edges.append((self.task_id, other.task_id))
        return other


class _Dag:
    seen: dict = {}

    def __init__(self, **kw):
        _Dag.seen = kw

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _load(monkeypatch):
    stubs = {
        "airflow": {},
        "airflow.providers": {},
        "airflow.providers.standard": {},
        "airflow.providers.standard.operators": {},
        "airflow.providers.standard.operators.bash": {"BashOperator": _Task},
        "airflow.sdk": {"DAG": _Dag},
        "pendulum": {"datetime": lambda *a, **k: None},
    }
    for name, attrs in stubs.items():
        mod = types.ModuleType(name)
        for k, v in attrs.items():
            setattr(mod, k, v)
        monkeypatch.setitem(sys.modules, name, mod)
    monkeypatch.delitem(sys.modules, "pgdt_pins", raising=False)    # the pins are read from the environment at import
    _Task.made, _Task.edges = [], []
    spec = importlib.util.spec_from_file_location("pgdt_check_results_under_test", DAG_FILE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module, {t.task_id: t for t in _Task.made}


@pytest.fixture(autouse=True)
def _state_dir_stand_in(monkeypatch):
    monkeypatch.setenv("PGDT_DAG_STATE_DIR", "/srv/pgdt_state")
    for name in ("PGDT_REPO", "PGDT_PYTHON"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def dag(monkeypatch):
    return _load(monkeypatch)


def test_the_clone_is_synced_then_both_producers_run_then_the_ping(dag):
    _, tasks = dag
    assert list(tasks) == ["sync_clone", "ping_alive", "freshness", "restore_check"]
    assert sorted(_Task.edges) == sorted([("sync_clone", "freshness"), ("freshness", "ping_alive"), ("sync_clone", "restore_check"), ("restore_check", "ping_alive")])
    assert "orchestration/wsl/sync_clone.sh" in tasks["sync_clone"].kw["bash_command"] and "flock" in tasks["sync_clone"].kw["bash_command"]
    assert "orchestration/liveness_ping.py check-results" in tasks["ping_alive"].kw["bash_command"]


def test_the_schedule_is_daily_at_0400_and_a_missed_night_is_not_caught_up(dag):
    module, _ = dag
    assert _Dag.seen["schedule"] == "0 4 * * *" == module.SCHEDULE and _Dag.seen["dag_id"] == "pgdt_check_results"
    assert _Dag.seen["catchup"] is False and _Dag.seen["max_active_runs"] == 1


def _start_minute(schedule):
    minute, hour = schedule.split()[:2]
    return int(hour) * 60 + int(minute)


def test_the_longest_path_ends_before_pgdt_verify_moves_the_clone(dag):
    """The clone lock covers the sync alone, so every task here must end before pgdt_verify's sync_clone: its limits along the longest path, summed."""
    module, tasks = dag
    limit = {t: tasks[t].kw["execution_timeout"].total_seconds() / 60 for t in tasks}
    longest = limit["sync_clone"] + max(limit[t] for t, _, _ in module.PRODUCERS) + limit["ping_alive"]
    verify = re.search(r'^HEARTBEAT = "([^"]+)"', (DAG_FILE.parent / "pgdt_verify.py").read_text(encoding="utf-8"), re.M).group(1)
    assert longest == 44 and _start_minute(module.SCHEDULE) + longest + 15 <= _start_minute(verify)   # 04:44 at the latest, at least 15 minutes before 05:00


def test_the_producers_are_the_ones_check_result_lists(dag):
    from dt.publish import check_result as cr

    module, tasks = dag
    mine = {s for s in cr.producers() if cr.schedule_of(s, {}, cr.read_dags())[1] == "pgdt_check_results"}   # the hand-back's row is pgdt_pipeline's
    assert {script for _, script, _ in module.PRODUCERS} == mine == set(cr.producers()) - {cr.HAND_BACK_PRODUCER}
    for task_id, script, _ in module.PRODUCERS:
        cmd = tasks[task_id].kw["bash_command"]
        assert f"{script} {cr.RESULTS_FLAG} " in cmd and f"{module.LOADER} " in cmd and "--apply" in cmd, task_id
    assert module.RESULTS_FLAG == cr.RESULTS_FLAG


def test_the_targets_are_pinned_and_only_the_loader_is_given_the_write_opt_in(dag, monkeypatch):
    monkeypatch.setenv("ALLOW_DB_WRITE", "1")
    monkeypatch.setenv("DT_PUB_CONTAINER", "pgdt_pub_restore_check")
    monkeypatch.setenv("PGDT_PUB_DSN", "host=elsewhere dbname=pgdt_pub user=someone")
    module, tasks = _load(monkeypatch)
    for t in tasks.values():
        merged = {**os.environ, **t.kw["env"]}                    # what append_env=True hands the task
        assert merged["ALLOW_DB_WRITE"] == "" and merged["DT_DSN"] == "" and merged["DT_DB_SUPERUSER"] == "", t.task_id
        assert merged["DT_DB_CONTAINER"] == "pgdt-db" and merged["DT_PUB_CONTAINER"] == "pgdt_pub", t.task_id
        assert merged["PGDT_PUB_DSN"] == "", t.task_id                # the loader's DSN comes from the account's host env file alone
        assert {"DT_PUB_CONTAINER", "PGDT_PUB_DSN", "ALLOW_DB_WRITE", "DT_DSN"} <= set(merged["WSLENV"].split(":")), t.task_id
        assert t.kw["skip_on_exit_code"] is None and t.kw["append_env"] is True and t.kw["execution_timeout"].total_seconds() > 0, t.task_id
        cmd = t.kw["bash_command"]
        assert cmd.count("ALLOW_DB_WRITE=1") == (1 if t.task_id in ("freshness", "restore_check") else 0), t.task_id
        if "ALLOW_DB_WRITE=1" in cmd:                             # after the producer's command, on the loader's own
            assert cmd.index(module.RESULTS_FLAG) < cmd.index("ALLOW_DB_WRITE=1") < cmd.index(module.LOADER), t.task_id


def test_an_override_into_windows_or_an_unset_state_dir_makes_every_task_refuse(monkeypatch):
    monkeypatch.setenv("PGDT_PYTHON", "/home/someone/bin/python.exe")
    module, tasks = _load(monkeypatch)
    assert module.REFUSED and all("refusing to run" in t.kw["bash_command"] and "load_check_results" not in t.kw["bash_command"] for t in tasks.values())
    monkeypatch.delenv("PGDT_PYTHON")
    monkeypatch.delenv("PGDT_DAG_STATE_DIR")
    monkeypatch.setenv("PGDT_HOST_ENV", str(REPO / "no_such_host.env"))
    module, tasks = _load(monkeypatch)
    assert "PGDT_DAG_STATE_DIR" in module.REFUSED and all("refusing to run" in t.kw["bash_command"] for t in tasks.values())


def _bash():
    if os.name == "nt":
        for p in (r"C:\Program Files\Git\bin\bash.exe", r"C:\Program Files\Git\usr\bin\bash.exe"):
            if os.path.exists(p):
                return p
        return None
    return shutil.which("bash")


BASH = _bash()
STAND_IN = """#!/usr/bin/env bash
# a stand-in for the Linux project Python: the producer writes rows and exits PRODUCER_RC; the loader logs its opt-in and exits LOADER_RC
script="$1"; shift
if [ "$script" = "{loader}" ]; then
  echo "load ALLOW_DB_WRITE=${{ALLOW_DB_WRITE:-}} $*" >> "{log}"; exit "${{LOADER_RC:-0}}"
fi
echo "produce ALLOW_DB_WRITE=${{ALLOW_DB_WRITE:-}} $script" >> "{log}"
while [ $# -gt 0 ]; do
  if [ "$1" = "--results-jsonl" ] && [ "${{ROWS:-1}}" = "1" ]; then echo '{{"row": 1}}' > "$2"; fi
  shift
done
exit "${{PRODUCER_RC:-0}}"
"""


def _run(monkeypatch, tmp_path, task_id, **env):
    log = tmp_path / "calls.log"
    python = tmp_path / "python"
    module, _ = _load(monkeypatch)
    python.write_text(STAND_IN.format(loader=module.LOADER, log=log.as_posix()), encoding="utf-8", newline="\n")
    python.chmod(0o755)
    monkeypatch.setenv("PGDT_REPO", tmp_path.as_posix())
    monkeypatch.setenv("PGDT_PYTHON", python.as_posix())
    module, tasks = _load(monkeypatch)
    assert not module.REFUSED
    r = subprocess.run([BASH, "-c", tasks[task_id].kw["bash_command"]], capture_output=True, text=True, timeout=60,
                       env={**os.environ, **tasks[task_id].kw["env"], **env})
    return r, log.read_text(encoding="utf-8").splitlines() if log.exists() else []


@pytest.mark.skipif(BASH is None, reason="no POSIX bash on this host")
@pytest.mark.parametrize("task_id", ["freshness", "restore_check"])
def test_a_producer_that_fails_still_has_its_rows_loaded_and_the_task_is_red(monkeypatch, tmp_path, task_id):
    r, calls = _run(monkeypatch, tmp_path, task_id, PRODUCER_RC="1")
    assert r.returncode == 1, r.stderr
    assert [c.split(" ", 2)[:2] for c in calls] == [["produce", "ALLOW_DB_WRITE="], ["load", "ALLOW_DB_WRITE=1"]]   # the producer never sees the opt-in
    assert calls[1].endswith("--apply")


@pytest.mark.skipif(BASH is None, reason="no POSIX bash on this host")
def test_a_green_run_loads_and_passes_and_a_failed_load_or_no_rows_is_red(monkeypatch, tmp_path):
    r, calls = _run(monkeypatch, tmp_path, "restore_check")
    assert r.returncode == 0 and len(calls) == 2, r.stderr
    (tmp_path / "calls.log").unlink()
    r, calls = _run(monkeypatch, tmp_path, "restore_check", LOADER_RC="2")
    assert r.returncode == 1 and len(calls) == 2
    (tmp_path / "calls.log").unlink()
    r, calls = _run(monkeypatch, tmp_path, "freshness", ROWS="0")
    assert r.returncode == 1 and "wrote no rows" in r.stderr and [c.split(" ")[0] for c in calls] == ["produce"]   # nothing to load
