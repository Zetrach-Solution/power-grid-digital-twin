"""No path of one host in the repository's code or configuration (Zetrach-Solution/power-grid-dt-history#1841, the Linux-first move, step 3).

A folder outside the repository is a host setting (dt/paths.py, listed in conf/deploy/host.env.template), never a literal. This
check reads every tracked file of code or configuration and fails on a literal of the forms that bind a checkout to one Windows
host: a path on the D drive (backslash or slash), a path under a Users folder of any drive, and a Windows drive as WSL mounts it
(/mnt/ and one letter). Contract C16a runs it, so CI fails on a new one.

Out of scope, by rule rather than by list: documents (Markdown, pictures, diagrams) and data files (.csv and the like), which
are not code; any path with a folder named archive (history); docs/changelog. A file that must keep such a literal is named in
ALLOW below with the reason. The list only shrinks: an entry whose file holds no host path any more, or is gone, fails too.

The patterns are built so that this file holds no literal of its own: a drive letter is followed by a character class here,
never by a slash.

    python governance/host_paths.py      lists every literal found, and exits 1 if there is one
"""
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]

_NOT_AFTER = r"(?<![A-Za-z0-9_$\\])"          # not a word that ends in d (id:/), not an escape such as \d, not a variable such as $PWD
HOST_PATH = re.compile(
    _NOT_AFTER + r"[Dd]:[\\/]"                                    # the D drive
    + "|" + _NOT_AFTER + r"[A-Za-z]:[\\/]{1,2}Users[\\/]"        # a user profile on any drive
    + "|" + r"/mnt/[A-Za-z](?![A-Za-z0-9_])"                      # a Windows drive as WSL mounts it
)

CODE_SUFFIXES = {".py", ".pyi", ".sh", ".bash", ".ps1", ".psm1", ".cmd", ".bat", ".sql", ".yml", ".yaml", ".toml", ".ini", ".cfg",
                 ".conf", ".json", ".env", ".template", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".html", ".css", ".dockerignore"}
CODE_NAMES = {"Dockerfile", "Makefile", "Caddyfile", ".gitignore", ".gitattributes", ".env.example"}

# path -> why it may keep a host path literal. Every entry is a debt or a rule of history, and the list only shrinks.
ALLOW = {
    "db/migrate_010_smartmeter_proprietary.sql": "an applied migration: db/apply_migrations.py --verify compares its recorded sha256, so its comments cannot change",
    "db/migrate_022_drop_staging_leftovers.sql": "an applied migration: db/apply_migrations.py --verify compares its recorded sha256, so its comments cannot change",
    "orchestration/research_candidates.yaml": "the frozen Paper A baseline's files; frozen-baseline paths stay as they are (#1841, not in scope)",
    "data/flow_sources.yaml": "provenance comments that name where the 2026-10-29 collection was kept; data/MANIFEST.yaml fingerprints the file, "
                              "so its owner (the Data Engineer) rewrites them with a new fingerprint (#1841 follow-up)",
    "tests/unit/test_staging_deploy.py": "asserts that a generated script holds no host path: the literal is what it looks for",
    "tests/unit/test_staging_web.py": "asserts that a generated script holds no host path: the literal is what it looks for",
    "orchestration/setup_pgdt_env.ps1": "looks for uv.exe under every user profile with a wildcard, as the installers place it; no path of one host",
    "tests/unit/test_bash_support.py": "the places Windows installs bash, which the finder must tell apart (a launcher under a user profile among them); "
                                       "no path of this host",
}


def in_scope(path):
    """True for a tracked file of code or configuration that this check reads."""
    p = pathlib.PurePosixPath(path)
    if "archive" in p.parts[:-1] or path.startswith("docs/changelog"):
        return False
    return p.suffix.lower() in CODE_SUFFIXES or p.name in CODE_NAMES or p.name.startswith("Dockerfile")


def literals(text):
    """[(line number, the literal up to the next space, at most 60 characters)] for each host path literal in `text`."""
    return [(n, line[m.start():].split()[0][:60]) for n, line in enumerate(text.splitlines(), 1) for m in HOST_PATH.finditer(line)]


def tracked(root=ROOT):
    """The tracked files, as git lists them. A failure raises: a check that cannot list the files must not report none."""
    p = subprocess.run(["git", "ls-files", "-z"], cwd=root, capture_output=True, timeout=120)
    if p.returncode != 0:
        raise RuntimeError("git ls-files failed: " + p.stderr.decode("utf-8", "replace").strip()[-200:])
    return [f for f in p.stdout.decode("utf-8").split("\0") if f]


def scan(root=ROOT, files=None, allow=None):
    """(hits, stale): `path:line: literal` for each literal outside the allow-list, and each allow-list entry that holds none or is gone."""
    allow = ALLOW if allow is None else allow
    files = tracked(root) if files is None else files
    hits, held = [], set()
    for f in files:
        if not in_scope(f):
            continue
        try:
            text = (pathlib.Path(root) / f).read_text(encoding="utf-8", errors="replace")
        except (FileNotFoundError, IsADirectoryError):
            continue                                   # tracked but deleted in the working tree: nothing to read
        found = literals(text)
        if f in allow:
            if found:
                held.add(f)
            continue
        hits += [f"{f}:{n}: {lit}" for n, lit in found]
    listed = set(files)
    stale = [f"{f}: allow-listed in governance/host_paths.py but " + ("not tracked" if f not in listed else "holds no host path")
             for f in sorted(allow) if f not in held]
    return hits, stale


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    hits, stale = scan()
    for line in hits + stale:
        print(line)
    print(f"{len(hits)} host path literal(s) in code or configuration, {len(stale)} stale allow-list entr{'y' if len(stale) == 1 else 'ies'}")
    return 1 if hits or stale else 0


if __name__ == "__main__":
    sys.exit(main())
