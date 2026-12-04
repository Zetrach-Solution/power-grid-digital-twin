"""mypy over the named modules (governance/typecheck.py): it bites, the list only grows, and the named modules are at zero errors."""

import os
import subprocess

import pytest

from governance import typecheck

# The legacy set as it was when the list was made. A module may leave the legacy set only by being annotated and marked strict; none may join it.
LEGACY_FROZEN = {
    "dt/engine/__init__.py", "dt/engine/interface.py", "dt/engine/registry.py", "dt/engine/mlflow_registry.py",
}


def covered(path, listed):
    """Whether `path` is still checked: listed itself, or under a listed package directory (mypy walks it)."""
    return any(path == p or path.startswith(p.rstrip("/") + "/") for p in listed)


def test_a_type_error_is_found_and_an_untyped_def_is_refused_only_where_strict(tmp_path):
    p = tmp_path / "m.py"
    p.write_text("def f(x):" + chr(10) + "    return x" + chr(10) + chr(10) + chr(10) + "y: int = 'a'" + chr(10), newline=chr(10))
    n, text = typecheck.run_mypy([str(p)])
    assert n == 1 and "Incompatible types in assignment" in text, text
    n, text = typecheck.run_mypy([str(p)], typecheck.STRICT_FLAGS)
    assert n == 2 and "missing a type annotation" in text, text


def test_every_listed_path_exists():
    legacy, strict = typecheck.read_list()
    listed = set(legacy) | set(strict)
    assert len(listed) == len(legacy) + len(strict), "a path is listed twice"
    missing = [p for p in listed if not (typecheck.REPO / p).exists()]
    assert not missing, missing


def test_the_legacy_set_never_widens():
    legacy, _ = typecheck.read_list()
    assert set(legacy) <= LEGACY_FROZEN, sorted(set(legacy) - LEGACY_FROZEN)


def test_a_package_line_covers_the_modules_under_it_and_nothing_beside_it():
    assert covered("dt/api/app.py", {"dt/api"}) and covered("dt/api/routes/meta.py", {"dt/api"}) and covered("dt/api", {"dt/api"})
    assert not covered("dt/apiary.py", {"dt/api"}) and not covered("dt/api/app.py", {"dt/db"})


def test_the_list_only_grows_against_main():
    base = "origin/main"
    git = ["git", "show", base + ":governance/typed_modules.txt"]
    have = subprocess.run(["git", "rev-parse", "--verify", "--quiet", base], cwd=typecheck.REPO, capture_output=True).returncode == 0
    if not have:
        if os.environ.get("GITHUB_ACTIONS") == "true":
            pytest.fail("no origin/main in a workflow run: the checkout must fetch the history (fetch-depth: 0)")
        pytest.skip("no origin/main here, so there is no earlier list to compare with")
    done = subprocess.run(git, cwd=typecheck.REPO, capture_output=True, text=True, encoding="utf-8")
    if done.returncode != 0:
        pytest.skip("main has no typed_modules.txt yet (this is the change that adds it)")
    tmp = typecheck.REPO / "governance" / ".typed_modules.base.txt"
    try:
        tmp.write_text(done.stdout, encoding="utf-8", newline=chr(10))
        was = set(sum(typecheck.read_list(tmp), []))
    finally:
        tmp.unlink(missing_ok=True)
    now = set(sum(typecheck.read_list(), []))
    gone = sorted(p for p in was if not covered(p, now))
    assert not gone, "removed from the list: " + str(gone)


def test_the_named_modules_are_at_zero_errors():
    legacy, strict = typecheck.read_list()
    for files, flags in ((legacy, []), (strict, typecheck.STRICT_FLAGS)):
        n, text = typecheck.run_mypy(files, flags)
        assert n == 0, text
