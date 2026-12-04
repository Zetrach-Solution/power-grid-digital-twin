"""A database test needs an explicitly named throw-away target and never the default container (the 2026-10-30 11:08 incident, see tests/unit/conftest.py)."""
import os
import pathlib
import subprocess
import sys

import pytest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import conftest  # noqa: E402

REPO = HERE.parents[1]


def test_unset_means_skip_not_the_default():
    assert conftest.throwaway_target({})[0] is None
    assert conftest.throwaway_target({"PGDT_TEST_DB": "  "})[0] is None


@pytest.mark.parametrize("name", ["pgdt-db", "frozen_baseline", "PGDT-DB", "pgdt-db-anything", "pgdt_pub", "pgdt_pub_rehearsal", "lab_db", "test_db", "prod"])
def test_a_live_frozen_publication_or_unlike_name_is_refused(name):
    with pytest.raises(ValueError):
        conftest.throwaway_target({"PGDT_TEST_DB": name})


def test_a_pgdt_test_name_is_accepted():
    assert conftest.throwaway_target({"PGDT_TEST_DB": "pgdt_test_flow"}) == ("pgdt_test_flow", None)


def test_every_module_that_defines_live_db_takes_the_throwaway_fixture():
    for path in sorted(HERE.glob("test_*.py")):
        if path.name == pathlib.Path(__file__).name:
            continue
        text = path.read_text(encoding="utf-8")
        if "def live_db(" in text:
            assert "def live_db(throwaway_db)" in text, f"{path.name}: live_db must depend on throwaway_db"


def _run(env_extra):
    env = {k: v for k, v in os.environ.items() if k not in ("PGDT_TEST_DB", "DT_DSN")}
    env.update({"DT_DB_CONTAINER": "none-no-db", "PYTHONDONTWRITEBYTECODE": "1", **env_extra})
    return subprocess.run([sys.executable, "-m", "pytest", "tests/unit/test_flow_reload.py", "-q", "-k", "a_reload_replaces_one_leaf", "-rs", "-p", "no:cacheprovider"],
                          cwd=REPO, env=env, capture_output=True, text=True, timeout=120)


def test_planting_the_default_skips_the_database_tests_and_planting_a_live_name_fails_them_before_any_connection():
    # DT_DB_CONTAINER is set to a container that does not exist, so even a test that wrongly connected could reach nothing real.
    r = _run({"DT_DB_CONTAINER": "pgdt-db_PLANTED_NO_SUCH_CONTAINER"})
    assert "1 skipped" in r.stdout and "PGDT_TEST_DB is not set" in r.stdout, r.stdout[-400:]
    r = _run({"PGDT_TEST_DB": "pgdt-db"})
    assert r.returncode != 0 and "not a throw-away target" in r.stdout + r.stderr, r.stdout[-400:]
