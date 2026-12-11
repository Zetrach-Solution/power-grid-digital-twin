"""The fast checks of a change (T1), as one command: what an agent job runs before it finishes (.github/onloop/agent_job.prompt.md), and what anyone can run before a push.

    .venv/bin/python -I -c "import sys; sys.path.insert(0, 'governance'); import fast_checks; sys.exit(fast_checks.main())" [--base REF] [--list] [--only ruff,mypy]

--base is the merge-base's other side (origin/main by default; the change counts committed or not), --list prints the plan only (which
checks the change calls for), --only runs a subset by name. No `__main__` guard: the entry-point ratchet takes no new runnable script.

The checks, each only when the change reaches it:
  ruff       `python -m ruff check .` and `python -m ruff format --check .` (pyproject.toml's configuration) when a Python file changed
  mypy       `python -m mypy` (the paths pyproject.toml's [tool.mypy] files hold) when a changed file is under one of them
  pytest     the changed test files, and the test files whose source names a changed module (its dotted name or its file name)
  contracts  governance/check_contracts.py --no-db: the contracts that read no database, whenever anything changed
  web        `npm --prefix web run typecheck` and `npm --prefix web test` when something under web/ changed (and `npm ci` when web/node_modules is missing)

There is no second list: ruff's rules and mypy's paths are pyproject.toml's, the contracts are check_contracts.py's own
--no-db set. The reach of pytest is a floor, not a promise: the pull request's gates run the whole suite.
Exit 0 when every check passed, 1 when one failed. The output of a failed check ends the report, cut to its last lines.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
MAX_TESTS = 80  # pytest files at most; the changed test files come first
TAIL_LINES = 60  # of a failed check's output, in the report
TIMEOUT_S = 900  # per check
PY = sys.executable


@dataclass(frozen=True)
class Check:
    name: str
    argv: tuple[str, ...]
    group: str  # what --only names: ruff, mypy, pytest, contracts, web


def _git(*args: str, root: Path = REPO) -> str:
    done = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, encoding="utf-8")
    if done.returncode != 0:
        raise RuntimeError("git " + " ".join(args) + " failed: " + done.stderr.strip())
    return done.stdout


def changed_files(base: str, root: Path = REPO) -> list[str]:
    """Files added, copied, modified or renamed since the merge-base of `base` and HEAD, the working tree and new untracked files included
    (a session's last edit may not be committed yet). Deleted files are not judged."""
    mb = _git("merge-base", base, "HEAD", root=root).strip()
    tracked = _git("-c", "core.quotepath=false", "diff", "--name-only", "--diff-filter=ACMR", mb, root=root).splitlines()
    new = _git("-c", "core.quotepath=false", "ls-files", "--others", "--exclude-standard", root=root).splitlines()
    return sorted({p for p in tracked + new if p})


def mypy_paths(root: Path = REPO) -> list[str]:
    """The paths pyproject.toml holds mypy at zero for."""
    cfg = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    return [str(p) for p in cfg.get("tool", {}).get("mypy", {}).get("files", [])]


def _under(path: str, entries: list[str]) -> bool:
    return any(path == e or path.startswith(e.rstrip("/") + "/") for e in entries)


def _is_test(path: str) -> bool:
    return path.startswith("tests/") and path.endswith(".py") and Path(path).name.startswith("test_")


def reached_tests(changed: list[str], root: Path = REPO, limit: int = MAX_TESTS) -> list[str]:
    """The test files of a change: those it touches, then those whose text names a changed module (dotted name, repository path or file name)."""
    own = [p for p in changed if _is_test(p)]
    needles: set[str] = set()
    for p in changed:
        if p.endswith(".py") and not p.startswith("tests/"):
            dotted = p[:-3].replace("/", ".")
            dotted = dotted.removesuffix(".__init__")
            needles.update({dotted, p})
            if not p.endswith("__init__.py"):
                needles.add(Path(p).name)
    found: list[str] = []
    if needles:
        for f in sorted((root / "tests").rglob("test_*.py")):
            rel = f.relative_to(root).as_posix()
            if rel in own:
                continue
            try:
                text = f.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if any(n in text for n in needles):
                found.append(rel)
    return (sorted(own) + found)[:limit]


def plan(changed: list[str], root: Path = REPO, cpus: str | None = None) -> list[Check]:
    """The checks the change calls for, in the order they run (the cheap ones first)."""
    out: list[Check] = []
    py = [p for p in changed if p.endswith(".py")]
    if py:
        out.append(Check("ruff check", (PY, "-m", "ruff", "check", "."), "ruff"))
        out.append(Check("ruff format", (PY, "-m", "ruff", "format", "--check", "."), "ruff"))
        if any(_under(p, mypy_paths(root)) for p in py):
            out.append(Check("mypy", (PY, "-m", "mypy"), "mypy"))
    tests = reached_tests(changed, root)
    if tests:
        workers = ["-n", cpus] if cpus and len(tests) > 3 else []
        out.append(Check("pytest", (PY, "-m", "pytest", "-q", "-p", "no:cacheprovider", *workers, *tests), "pytest"))
    if changed:
        out.append(Check("contracts (no database)", (PY, "governance/check_contracts.py", "--no-db"), "contracts"))
    if any(p.startswith("web/") for p in changed):
        if not (root / "web" / "node_modules").is_dir():
            out.append(Check("web install", ("npm", "--prefix", "web", "ci", "--no-audit", "--no-fund"), "web"))
        out.append(Check("web typecheck", ("npm", "--prefix", "web", "run", "typecheck"), "web"))
        out.append(Check("web unit tests", ("npm", "--prefix", "web", "test"), "web"))
    return out


KEEP_ENV = {"PGDT_CPUS"}  # PGDT_* is not a database variable: the worker count of the runner


def check_env(check: Check, environ: dict[str, str] | None = None) -> dict[str, str]:
    """The environment a check runs in. The unit suite runs as the gate `unit tests (no database)` runs it: without DT_DB*, DT_DSN and PG*
    variables (the agent container sets them for the model's read-only role; tests such as test_dsn_route assume none). Only the pytest
    process loses them, and the no-database contracts, which that job also runs with no database to reach; the model's own shell keeps them."""
    env = dict(os.environ if environ is None else environ)
    if check.group in ("pytest", "contracts"):
        for k in list(env):
            if k not in KEEP_ENV and k.startswith(("DT_DB", "DT_DSN", "PG")):
                del env[k]
    return env


def run_check(check: Check, root: Path = REPO, timeout: int = TIMEOUT_S) -> tuple[int, str]:
    """(exit code, combined output); a check that does not end in time, or cannot start, counts as failed."""
    try:
        done = subprocess.run(
            check.argv, cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, stdin=subprocess.DEVNULL,
            env=check_env(check),
        )
    except subprocess.TimeoutExpired:
        return 124, f"timed out after {timeout} s"
    except OSError as e:
        return 127, f"could not start: {e}"
    return done.returncode, (done.stdout + done.stderr).strip()


def tail(text: str, lines: int = TAIL_LINES) -> str:
    return "\n".join(text.splitlines()[-lines:])


def run_plan(checks: list[Check], root: Path = REPO, runner=run_check) -> tuple[bool, str]:
    """(all passed, the report): one line per check, then the tail of the output of each failed one."""
    lines, failures = [], []
    for c in checks:
        code, text = runner(c, root)
        lines.append(f"{'ok  ' if code == 0 else 'FAIL'} {c.name}")
        if code != 0:
            failures.append(f"---- {c.name} (exit {code}): {' '.join(c.argv[:6])}\n{tail(text)}")
    if not checks:
        lines.append("no check applies: nothing changed")
    return not failures, "\n".join(lines + failures)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", default="origin/main")
    ap.add_argument("--only", help="comma-separated groups: ruff, mypy, pytest, contracts, web")
    ap.add_argument("--list", action="store_true", help="print the plan and run nothing")
    args = ap.parse_args(argv)
    try:
        changed = changed_files(args.base)
    except RuntimeError as e:
        print(f"fast_checks: cannot tell what changed: {e}")
        return 1
    checks = plan(changed, cpus=os.environ.get("PGDT_CPUS"))
    if args.only:
        wanted = {w.strip() for w in args.only.split(",")}
        checks = [c for c in checks if c.group in wanted]
    if args.list:
        print("\n".join(f"{c.name}: {' '.join(c.argv)}" for c in checks) or "no check applies")
        return 0
    ok, report = run_plan(checks)
    print(report)
    return 0 if ok else 1
