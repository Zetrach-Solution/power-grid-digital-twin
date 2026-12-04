"""Shared test setup.

PGDT_STATE_DIR points at a throwaway directory for every test, so no test ever reads or writes the real
database lock file ($PGDT_STATE_DIR/locks/pgdt-db.lock, decision 0021 section 6, IWA-150), and the
process-level lock state a writer's tests leave behind is cleared between tests.

The temp directory is redirected into pytest's tmp_path too, so whatever a test creates with `tempfile`
(a scratch directory, a named temp file) lives and dies with the test run instead of piling up in the
real %TEMP%: a reviewer's runs had left 52 `persist_stage2_*` directories there.
"""
import copy
import importlib
import pathlib
import sys
import tempfile

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def _isolated_db_lock(tmp_path, monkeypatch):
    monkeypatch.setenv("PGDT_STATE_DIR", str(tmp_path / "pgdt_state"))
    from dt.db import lock
    lock._held.clear()
    lock._process_token.clear()
    yield
    for t in list(lock._held):
        lock.release(t)
    lock._process_token.clear()


@pytest.fixture(autouse=True)
def _no_host_env_file(tmp_path, monkeypatch):
    """PGDT_HOST_ENV names a file that does not exist, so no test reads this host's own settings (dt/paths.py, conf/deploy/host_env.sh):
    a test that needs a host setting sets it, in the environment or in a host env file of its own."""
    monkeypatch.setenv("PGDT_HOST_ENV", str(tmp_path / "no_host.env"))


@pytest.fixture(autouse=True)
def _temp_files_stay_in_tmp_path(tmp_path, monkeypatch):
    scratch = tmp_path / "tempdir"
    scratch.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(scratch))


@pytest.fixture(autouse=True)
def _loader_tests_do_not_ask_the_database_whether_the_run_is_sealed(request, monkeypatch):
    """Every loader calls apply_pub.refuse_if_sealed before it writes (db/pub/apply_pub.py). The loaders' own tests fake psql for the SQL they know, so they do not see that
    question; the guard is tested for real, in every loader, in tests/unit/test_seal_run.py, and in any test whose name says "sealed" (both leave it alone)."""
    import sys
    apply_pub = sys.modules.get("apply_pub")
    if apply_pub is not None and not (request.module.__name__.endswith("test_seal_run") or "sealed" in request.node.name):
        monkeypatch.setattr(apply_pub, "refuse_if_sealed", lambda run, name=None: None)


# ---- a test that writes or creates in a database needs a named throw-away target --------------------------------------------------
# 2026-10-30, 11:08: a test run with no DT_DB_CONTAINER fell back to dt/db's default container, pgdt-db, and about 30 superuser transactions of
# test_flow_reload.py (CREATE SCHEMA ... ROLLBACK) reached it while the merge gate held the lock. A database test therefore never uses the default: it takes the
# `throwaway_db` fixture, which needs PGDT_TEST_DB to name a container that starts with `pgdt_test` and is not a live or frozen one. With the variable unset
# the test skips; with a protected or unlike name it fails before anything connects. The fixture then points DT_DB_CONTAINER at that container and removes DT_DSN.
THROWAWAY_PREFIX = "pgdt_test"
NEVER_A_TEST_TARGET = ("pgdt-db",)


def throwaway_target(env):
    """(name, None) for a usable target; (None, reason) when unset (skip); raises ValueError for a name that must never be used."""
    name = (env.get("PGDT_TEST_DB") or "").strip()
    if not name:
        return None, "PGDT_TEST_DB is not set: a database test needs an explicitly named throw-away container (its name starts with pgdt_test), never the default"
    # the warehouse and the frozen baseline by the names this host gives them, which the tree does not write
    from dt.db import retired_names

    low = name.lower()
    never = {n.lower() for n in (*NEVER_A_TEST_TARGET, *retired_names.names_of("pgdt-db"), *retired_names.frozen_names())}
    if low in never or "frozen" in low or low.startswith("pgdt_pub") or not low.startswith(THROWAWAY_PREFIX):
        raise ValueError(f"PGDT_TEST_DB={name!r} is not a throw-away target: it must start with {THROWAWAY_PREFIX} and may not name a live, frozen or publication database")
    return name, None


@pytest.fixture(scope="module")
def throwaway_db():
    import os
    try:
        name, why = throwaway_target(os.environ)
    except ValueError as e:
        pytest.fail(str(e), pytrace=False)
    if name is None:
        pytest.skip(why)
    mp = pytest.MonkeyPatch()
    mp.setenv("DT_DB_CONTAINER", name)
    mp.delenv("DT_DSN", raising=False)                  # the DSN route would bypass the container
    yield name
    mp.undo()


# ---- work several test files repeat on the repository as committed: done once per test process ------------------------------------------
# Each test process (an xdist worker) computes these the first time a test asks for one, and every later test of that process gets the same
# answer. Both read the repository as committed, which no test changes: a test that plants something does it in its own tmp_path and runs the
# real function again for the planted answer.
def _repository_module(folder, name):
    if str(REPO / folder) not in sys.path:
        sys.path.insert(0, str(REPO / folder))
    return importlib.import_module(name)


@pytest.fixture(scope="session")
def _clean_firewall_audit():
    return _repository_module("governance", "firewall_scope").audit()


@pytest.fixture
def clean_firewall_audit(_clean_firewall_audit):
    """governance/firewall_scope.py's audit() of the repository as committed, nothing planted: (violations, allowed, closure, undeclared).
    About 1.5 s each time, and the same answer for every test that asks before it plants, so it is made once per process; a copy per test."""
    return copy.deepcopy(_clean_firewall_audit)
