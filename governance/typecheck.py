"""Run mypy over the named modules and hold them at zero errors (decision 0037 point 4).

    python governance/typecheck.py

The modules are the lines of governance/typed_modules.txt, not the repository: a legacy module is never a reason to relax the check, and
widening it means naming more modules. A line may name a package directory, which covers every module under it (mypy walks it).
A line marked 'strict' is checked with --disallow-untyped-defs and --disallow-incomplete-defs
(a new module is written fully annotated); the unmarked lines are the legacy set, checked with the settings in pyproject.toml.
Exit 0 at zero errors, 1 on errors, 2 when mypy did not run.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
LIST = REPO / "governance" / "typed_modules.txt"
STRICT_FLAGS = ["--disallow-untyped-defs", "--disallow-incomplete-defs"]


def read_list(path: Path = LIST) -> tuple[list[str], list[str]]:
    """(legacy paths, strict paths), in file order; comment and blank lines are skipped."""
    legacy: list[str] = []
    strict: list[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) == 2 and parts[1] == "strict":
            strict.append(parts[0])
        elif len(parts) == 1:
            legacy.append(parts[0])
        else:
            raise ValueError("typed_modules.txt: a line is a path, then optionally 'strict': " + raw)
    return legacy, strict


def run_mypy(files: list[str], flags: list[str] | None = None) -> tuple[int, str]:
    """(error count, mypy's output); the count is -1 when mypy itself did not run."""
    if not files:
        return 0, ""
    done = subprocess.run(
        [sys.executable, "-m", "mypy", "--no-incremental", "--show-traceback", "--cache-dir", os.devnull, "--no-error-summary", *(flags or []), *files],
        cwd=REPO, capture_output=True, text=True, encoding="utf-8",
    )
    text = (done.stdout + done.stderr).strip()
    if done.returncode not in (0, 1):
        return -1, text
    return sum(1 for line in text.splitlines() if ": error:" in line), text


def main() -> int:
    legacy, strict = read_list()
    total = 0
    for files, flags in ((legacy, []), (strict, STRICT_FLAGS)):
        n, text = run_mypy(files, flags)
        if n < 0:
            print("typecheck: mypy did not run:" + chr(10) + text, file=sys.stderr)
            return 2
        if n:
            print(text)
        total += n
    if total:
        print(f"typecheck: {total} error(s) in the {len(legacy) + len(strict)} listed path(s)", file=sys.stderr)
        return 1
    print(f"typecheck: {len(legacy) + len(strict)} listed path(s) ({len(strict)} strict), no errors")
    return 0


if __name__ == "__main__":
    sys.exit(main())
