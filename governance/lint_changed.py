"""Hold the defect rules, and the rule families the repository is clean for, at zero on every Python file a change touches.

    python governance/lint_changed.py                # files changed since the merge-base with origin/main
    python governance/lint_changed.py --base REF     # ... since another base
    python governance/lint_changed.py --files A B    # exactly these files (what the pre-commit hook passes)

The mechanism is a changed-files check. A file that a change touches must have none of the rules below, whatever it had before; a file
nobody touches is never judged. So a legacy file is not rewritten to satisfy a check that is not about it, and a file that is touched
cannot get worse. There is no baseline file to keep in step: the baseline is the repository itself, and it shrinks by touching.

The rules are the ones that name a defect rather than a style: an undefined name (F821), a redefined unused name (F811), a local that is
assigned and never used (F841), a bare except (E722), a mutable or call default (B006, B008), a closure over a loop variable (B023), a
raise inside an except that loses its cause (B904), an unused import (F401).

The families the repository is already clean for are held the same way (Zetrach-Solution/power-grid-dt-history#1942): import order (I), bugbear (B), syntax upgrades
(UP) and the banned imports of pyproject.toml (TID251). UP040 and UP047 stay off, as in pyproject.toml. The files Zetrach-Solution/power-grid-dt-history#1943 left as they
were keep exact per-file ignores in pyproject.toml, which this check honours. Other style rules (E701/E702 and the rest) are not here;
they belong to the formatting steps, one package at a time. FORMATTED is the one list of what ruff format has reached, packages and
single files: a changed file under a package of it, or named in it, must also be in `ruff format`'s form. A test holds every entry wholly
formatted and lets the list only grow against origin/main. Each formatting commit is in .git-blame-ignore-revs (git config
blame.ignoreRevsFile .git-blame-ignore-revs).

ruff is pinned in requirements_lock.txt, and this script runs the one in the environment it is started from.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DEFECT_RULES = "F821,F811,F841,E722,B006,B008,B023,B904,F401"
HELD_FAMILIES = "I,B,UP,TID251"
OFF = "UP040,UP047"   # as pyproject.toml: a choice for the typed modules, not a defect; --select on the command line would bring them back
# What ruff format has reached: a package (ending in "/") or a single file. The tuple only grows; an entry joins it in the pull request that formats it.
FORMATTED = (
    "dt/api/", "dt/db/", "dt/registry/", "dt/core/", "dt/publish/", "dt/foundation/", "dt/ingest/", "dt/grid/", "orchestration/dags/",
    "dt/calib/", "dt/validate/", "dt/disclosure/", "dt/engine/",
    "dt/__init__.py", "dt/__main__.py", "dt/config.py", "dt/paths.py",
    "tests/unit/srcnorm.py",
)


def _git(*args: str) -> str:
    done = subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True, encoding="utf-8")
    if done.returncode != 0:
        raise RuntimeError("git " + " ".join(args) + " failed: " + done.stderr.strip())
    return done.stdout


def changed_files(base: str) -> list[str]:
    """Python files added, copied, modified or renamed since the merge-base of `base` and HEAD (deleted files are not judged)."""
    mb = _git("merge-base", base, "HEAD").strip()
    out = _git("-c", "core.quotepath=false", "diff", "--name-only", "--diff-filter=ACMR", mb, "HEAD")
    return sorted(p for p in out.splitlines() if p.endswith(".py"))


def run_ruff(files: list[str]) -> tuple[int, str]:
    """(violation count, one line per violation); the count is -1 when ruff itself failed. --force-exclude keeps pyproject's exclude list in force for named files."""
    if not files:
        return 0, ""
    done = subprocess.run(
        [sys.executable, "-m", "ruff", "check", "--select", DEFECT_RULES + "," + HELD_FAMILIES, "--ignore", OFF, "--force-exclude", "--no-cache",
         "--output-format", "json", *files],
        cwd=REPO, capture_output=True, text=True, encoding="utf-8",
    )
    if done.returncode not in (0, 1):
        return -1, (done.stdout + done.stderr).strip()
    try:
        found = json.loads(done.stdout or "[]")
    except ValueError:
        return -1, (done.stdout + done.stderr).strip()
    lines = [f"{v['filename']}:{v['location']['row']}: {v['code']} {v['message']}" for v in found]
    return len(found), chr(10).join(lines)


def formatted(files: list[str]) -> list[str]:
    """The files of the list under a package of FORMATTED or named in it (a path is read with either slash)."""
    packages = tuple(p for p in FORMATTED if p.endswith("/"))
    return [f for f in files if f.replace(chr(92), "/").startswith(packages) or f.replace(chr(92), "/") in FORMATTED]


def run_format(files: list[str]) -> tuple[int, str]:
    """(count of files `ruff format` would change, one line per file); the count is -1 when ruff itself failed. The caller picks the files."""
    if not files:
        return 0, ""
    done = subprocess.run(
        [sys.executable, "-m", "ruff", "format", "--check", "--force-exclude", "--no-cache", "--output-format", "json", *files],
        cwd=REPO, capture_output=True, text=True, encoding="utf-8",
    )
    if done.returncode not in (0, 1):
        return -1, (done.stdout + done.stderr).strip()
    try:
        found = json.loads(done.stdout or "[]")
    except ValueError:
        return -1, (done.stdout + done.stderr).strip()
    lines = [f"{v['filename']}: not in ruff format's form (python -m ruff format <file>)" for v in found]
    return len(found), chr(10).join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", default="origin/main")
    ap.add_argument("--files", nargs="*")
    args = ap.parse_args(argv)
    files = [f for f in args.files if f.endswith(".py")] if args.files is not None else changed_files(args.base)
    n, text = run_ruff(files)
    held = formatted(files)
    m, unformatted = run_format(held)
    if n < 0 or m < 0:
        print("lint_changed: ruff did not run:\n" + (text if n < 0 else unformatted), file=sys.stderr)
        return 2
    if n:
        print(text)
        print(f"lint_changed: {n} finding(s) in {len(files)} changed file(s); the rules are {DEFECT_RULES} and the families {HELD_FAMILIES}"
              f" (but {OFF}), and a touched file holds none of them", file=sys.stderr)
    if m:
        print(unformatted)
        print(f"lint_changed: {m} of the {len(held)} changed file(s) held by FORMATTED not in ruff format's form", file=sys.stderr)
    if n or m:
        return 1
    print(f"lint_changed: {len(files)} changed Python file(s), no defect rule or held family broken; {len(held)} under a formatted package, all formatted")
    return 0


if __name__ == "__main__":
    sys.exit(main())
