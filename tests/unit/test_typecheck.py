"""mypy over the configured paths (`[tool.mypy]` in pyproject.toml): it bites, the set only grows, and the named paths are at zero errors."""

import os
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]

# The legacy set as it was when the list was made. A module may leave the legacy set only by being annotated and put under the strict override; none may join it.
LEGACY_FROZEN = {
    "dt/engine/__init__.py", "dt/engine/interface.py", "dt/engine/registry.py", "dt/engine/mlflow_registry.py",
}


def config(text=None):
    return tomllib.loads(text if text is not None else (REPO / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["mypy"]


def strict_modules(cfg):
    """The module patterns of the overrides that turn on disallow_untyped_defs."""
    out = []
    for o in cfg.get("overrides", []):
        if o.get("disallow_untyped_defs"):
            mods = o["module"]
            out += [mods] if isinstance(mods, str) else list(mods)
    return out


def module_of(path):
    return path.removesuffix(".py").replace("/", ".")


def in_module(path, patterns):
    """Whether the module of `path` matches a pattern ('a.b' exactly, or 'a.b.*' for everything under it)."""
    mod = module_of(path)
    return any(mod == p or (p.endswith(".*") and mod.startswith(p[:-1])) for p in patterns)


def covered(path, listed):
    """Whether `path` is still checked: listed itself, or under a listed package directory (mypy walks it)."""
    return any(path == p or path.startswith(p.rstrip("/") + "/") for p in listed)


def legacy_paths(cfg):
    """The configured paths that no strict override module covers."""
    strict = strict_modules(cfg)
    return [p for p in cfg["files"] if not in_module(p, strict)]


def run_mypy(*args, cwd=REPO):
    done = subprocess.run([sys.executable, "-m", "mypy", "--no-incremental", "--no-error-summary", *args],
                          cwd=cwd, capture_output=True, text=True, encoding="utf-8")
    return done.returncode, (done.stdout + done.stderr).strip()


def test_a_type_error_is_found_and_an_untyped_def_is_refused_only_under_a_strict_override(tmp_path):
    (tmp_path / "m.py").write_text("def f(x):\n    return x\n\n\ny: int = 'a'\n", newline="\n")
    plain = tmp_path / "plain.toml"
    plain.write_text("[tool.mypy]\ncheck_untyped_defs = true\n", newline="\n")
    strict = tmp_path / "strict.toml"
    strict.write_text("[tool.mypy]\ncheck_untyped_defs = true\n\n[[tool.mypy.overrides]]\nmodule = [\"m\"]\n"
                      "disallow_untyped_defs = true\ndisallow_incomplete_defs = true\n", newline="\n")
    code, text = run_mypy("--config-file", str(plain), str(tmp_path / "m.py"))
    assert code == 1 and text.count(": error:") == 1 and "Incompatible types in assignment" in text, text
    code, text = run_mypy("--config-file", str(strict), str(tmp_path / "m.py"))
    assert code == 1 and text.count(": error:") == 2 and "missing a type annotation" in text, text


def test_every_listed_path_exists_once():
    files = config()["files"]
    assert len(set(files)) == len(files), "a path is listed twice"
    missing = [p for p in files if not (REPO / p).exists()]
    assert not missing, missing


def test_the_legacy_set_never_widens():
    legacy = legacy_paths(config())
    assert set(legacy) <= LEGACY_FROZEN, sorted(set(legacy) - LEGACY_FROZEN)


def test_a_package_entry_covers_the_modules_under_it_and_nothing_beside_it():
    assert covered("dt/api/app.py", {"dt/api"}) and covered("dt/api/routes/meta.py", {"dt/api"}) and covered("dt/api", {"dt/api"})
    assert not covered("dt/apiary.py", {"dt/api"}) and not covered("dt/api/app.py", {"dt/db"})
    assert in_module("dt/api/app.py", ["dt.api.*"]) and in_module("dt/api", ["dt.api"]) and not in_module("dt/apiary.py", ["dt.api.*"])


def test_the_set_only_grows_against_main():
    base = "origin/main"
    have = subprocess.run(["git", "rev-parse", "--verify", "--quiet", base], cwd=REPO, capture_output=True).returncode == 0
    if not have:
        if os.environ.get("GITHUB_ACTIONS") == "true":
            pytest.fail("no origin/main in a workflow run: the checkout must fetch the history (fetch-depth: 0)")
        pytest.skip("no origin/main here, so there is no earlier set to compare with")

    def show(name):
        return subprocess.run(["git", "show", base + ":" + name], cwd=REPO, capture_output=True, text=True, encoding="utf-8")

    main_cfg = None
    done = show("pyproject.toml")
    if done.returncode == 0:
        main_cfg = config(done.stdout)
    if main_cfg is not None and "files" in main_cfg:
        was, was_strict = list(main_cfg["files"]), set(strict_modules(main_cfg))
    else:
        old = show("governance/typed_modules.txt")
        if old.returncode != 0:
            pytest.skip("main has neither mypy `files` nor typed_modules.txt (nothing to compare with)")
        was, was_strict = [], set()
        for raw in old.stdout.splitlines():
            parts = raw.split("#", 1)[0].split()
            if not parts:
                continue
            was.append(parts[0])
            if len(parts) == 2 and parts[1] == "strict":
                stem = module_of(parts[0])
                was_strict |= {stem, stem + ".*"}
    cfg = config()
    gone = sorted(p for p in was if not covered(p, cfg["files"]))
    assert not gone, "removed from `files`: " + str(gone)
    now_strict = set(strict_modules(cfg))
    dropped = sorted(was_strict - now_strict)
    assert not dropped, "no longer strict: " + str(dropped)


def test_mypy_with_no_argument_is_at_zero_errors():
    code, text = run_mypy()
    assert code == 0, text
