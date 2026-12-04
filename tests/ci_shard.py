"""Which shard of the unit tests a test file belongs to, for `pytest tests --ci-shard I/N` (tests/conftest.py; gates.yml's `unit_pytest` jobs), so that N containers
run the whole suite once between them.

Every file that pytest collects from tests/ by its default rule (pyproject.toml sets no other: test_*.py and *_test.py) belongs to exactly one shard, chosen by a stable
hash of its repository-relative path (sha256), so the shards are a partition of the suite on every runner and a file keeps its shard while other files come and go. A
file is the unit, not a test: tests/conftest.py tells pytest to skip the other shards' files before it imports them, so each shard imports only its own files, where a
split by test would have every shard collect the whole suite first. Inside a shard pytest-xdist spreads the tests over the container's CPUs as before.

The mainstream tool for this is pytest-split, which balances shards by recorded durations; it is not in requirements_lock.txt, and a split by hash needs no record to
keep fresh. Standard library only.
"""
import fnmatch
import hashlib
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
FOLDER = "tests"
PATTERNS = ("test_*.py", "*_test.py")       # pytest's default python_files
SPEC = re.compile(r"^([1-9]\d*)/([1-9]\d*)$")


def is_test_file(name):
    return any(fnmatch.fnmatchcase(name, p) for p in PATTERNS)


def test_files(root=ROOT, folder=FOLDER):
    """Every test file under `folder`, repository-relative with forward slashes, sorted."""
    base = pathlib.Path(root) / folder
    found = {p for pattern in PATTERNS for p in base.rglob(pattern) if p.is_file() and "__pycache__" not in p.parts}
    return sorted(p.relative_to(root).as_posix() for p in found)


def shard_of(path, of):
    """The shard (1 to `of`) a repository-relative path belongs to. Pure: the same path gives the same shard on every machine."""
    return int(hashlib.sha256(path.encode("utf-8")).hexdigest()[:16], 16) % of + 1


def files_of(shard, of, files):
    return [f for f in files if shard_of(f, of) == shard]


def parse(spec):
    """(I, N) from "I/N" with 1 <= I <= N; ValueError otherwise."""
    m = SPEC.match(str(spec or "").strip())
    if not m or not 1 <= int(m.group(1)) <= int(m.group(2)):
        raise ValueError(f"--ci-shard takes I/N with 1 <= I <= N, not {spec!r}")
    return int(m.group(1)), int(m.group(2))
