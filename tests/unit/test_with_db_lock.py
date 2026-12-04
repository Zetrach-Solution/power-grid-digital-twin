"""orchestration/with_db_lock.py: a nightly job runs under the database lock, and does not run when the lock is not free."""
import importlib.util
import pathlib
import sys

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("with_db_lock", REPO / "orchestration" / "with_db_lock.py")
wl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wl)
from dt.db import lock as dblock  # noqa: E402


@pytest.fixture(autouse=True)
def _state(tmp_path, monkeypatch):
    monkeypatch.setenv(dblock.ENV, str(tmp_path))


def test_the_command_runs_while_the_lock_is_held_and_the_lock_is_free_after():
    code = f"import sys; sys.path.insert(0, {str(REPO)!r}); from dt.db import lock; s = lock.status(); sys.exit(0 if s['state'] == 'live' and s['info']['kind'] == 'backup' else 3)"
    assert wl.run([sys.executable, "-c", code], tool="t", wait=0) == 0
    assert dblock.status()["state"] == "free"


def test_the_commands_exit_code_is_the_scripts_and_the_lock_is_released_after_a_failure():
    assert wl.run([sys.executable, "-c", "import sys; sys.exit(7)"], wait=0) == 7
    assert dblock.status()["state"] == "free"


def test_a_lock_that_is_not_free_in_time_means_the_command_is_not_run(tmp_path):
    marker = tmp_path / "ran"
    token = dblock.acquire("a_gate", kind="gate")
    try:
        assert wl.run([sys.executable, "-c", f"open({str(marker)!r}, 'w').close()"], wait=0) == wl.NOT_RUN
    finally:
        dblock.release(token)
    assert not marker.exists()
