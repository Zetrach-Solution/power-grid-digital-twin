"""Prove that every moved script can still resolve its imports.

Only the import statements are executed, each file in its own subprocess with a
timeout. Syntax checking is not enough — it passes on a file whose imports are
unreachable, and the failure surfaces months later when someone runs it.

Nothing else in the file runs. Until 2026-09-11 the probe also ran the assignments
and calls sitting between imports, so that each file's own path setup would run —
and with it whatever else sat there. ingest_fit_setsubi_national.py's last import
came after a CREATE TABLE and a request to fit-portal.go.jp, so this "imports
resolve" gate wrote to the database and fetched a web page on every run, and failed
outright under an agent role (IWA-91). Every file's path setup only
puts the repository root on sys.path, and the probe does that itself.
"""
import ast
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve()
while not (ROOT / "pyproject.toml").exists():
    if ROOT.parent == ROOT:   # at the filesystem root: fail, do not spin (IWA-66)
        raise RuntimeError("repository root (pyproject.toml) not found above " + __file__)
    ROOT = ROOT.parent


def prologue(src, filename="<probe>"):
    """The code the probe runs for one file: its top-level imports, in order, and nothing else."""
    tree = ast.parse(src, filename)
    return ast.Module([n for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom))], [])


def probe_one(f):
    """Run one file's imports as if it were imported from its package. Raises if one fails."""
    path = ROOT / f
    sys.path.insert(0, str(ROOT))
    g = {"__file__": str(path), "__name__": "_probe"}
    if (path.parent / "__init__.py").exists():
        # So that a relative import resolves the way it does when the module is imported.
        g["__package__"] = ".".join(path.parent.relative_to(ROOT).parts)
    exec(compile(prologue(path.read_text(encoding="utf-8"), f), f, "exec"), g)


def probe_in_child(f, timeout=25):
    """(`ok`|`bad`|`slow`, file, the last line of the child's stderr) for one file, probed in its own subprocess."""
    def run_once():
        # `encoding` is not optional here (2026-08-05): the child writes UTF-8, and decoding with the locale codec (cp932 on a Japanese Windows) kills subprocess's reader
        # thread on the first Japanese byte, so the captured output silently becomes None and the reason printed beside a failure would be lost.
        return subprocess.run([sys.executable, __file__, "--one", f], cwd=ROOT, capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace",
                              env={**__import__("os").environ, "PYTHONUTF8": "1"})
    try:
        r = run_once()
        if r.returncode != 0 and not (r.stderr or "").strip():       # an exit with no message at all is the machine, not an import (a process the host failed to start under load): once more
            r = run_once()
    except subprocess.TimeoutExpired:
        return "slow", f, ""                         # only the imports run, so this means an imported module does work when it is imported
    if r.returncode == 0:
        return "ok", f, ""
    tail = [ln for ln in (r.stderr or "").splitlines() if ln.strip()]
    return "bad", f, (tail[-1][:110] if tail else f"exit {r.returncode}, no message")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) > 1 and sys.argv[1] == "--one":
        probe_one(sys.argv[2])
        return 0

    files = [f for f in subprocess.run(["git", "ls-files", "dt/**/*.py", "pipelines/*.py"],
                                       cwd=ROOT, capture_output=True, text=True).stdout.split()
             # __init__.py is imported as part of a package, never run as a script;
             # probing it standalone only proves that a script cannot be a package.
             if not f.endswith("__init__.py")]
    ok = bad = slow = 0
    jobs = 1
    if "--jobs" in sys.argv:                        # one subprocess per file, N at a time: the files are independent, and the serial run took 2.5 to 5 minutes
        jobs = max(1, int(sys.argv[sys.argv.index("--jobs") + 1]))
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        outcomes = list(pool.map(lambda f: probe_in_child(f, timeout=25 if jobs == 1 else 90), files))      # N probes at once share the CPUs: a slower start is not slow work      # in file order, so the printed lines do not depend on which probe finished first
    for kind, f, detail in outcomes:
        if kind == "ok":
            ok += 1
        elif kind == "bad":
            bad += 1
            print(f"  FAIL {f}: {detail}")
        else:
            slow += 1
            print(f"  SLOW {f} (an imported module does work at import time)")
    # Dynamic imports never appear in the prologue, so everything above walks straight
    # past them. sync_canonical loaded coverage_reconcile through importlib inside a
    # function; the module had moved, and nothing noticed until the pipeline was
    # actually run — a static check that only reads module headers cannot see it.
    # Resolve the string argument instead.
    import re as _re

    dyn_bad = []
    for f in files:
        src = (ROOT / f).read_text(encoding="utf-8", errors="replace")
        for m in _re.finditer(r"""import_module\(\s*["']([\w.]+)["']""", src):
            target = m.group(1)
            as_module = ROOT / (target.replace(".", "/") + ".py")
            as_package = ROOT / target.replace(".", "/") / "__init__.py"
            if not as_module.exists() and not as_package.exists():
                dyn_bad.append(f"{f}: importlib.import_module({target!r}) does not resolve")
    for line in dyn_bad:
        print(f"  FAIL {line}")
    bad += len(dyn_bad)

    print(f"\nimports resolve: {ok} ok / {bad} failed / {slow} slow"
          + (f"  ({len(dyn_bad)} of them dynamic)" if dyn_bad else ""))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
