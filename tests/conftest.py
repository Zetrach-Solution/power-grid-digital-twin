"""The whole test tree's option: `--ci-shard I/N` runs only the test files of shard I of N (tests/ci_shard.py), which gates.yml's `unit_pytest` jobs use to split the
suite across containers. The other shards' files are skipped before pytest imports them. Without the option every file is collected, as before.

The shared fixtures are tests/unit/conftest.py's.
"""
import pathlib

import ci_shard
import pytest


def pytest_addoption(parser):
    parser.addoption("--ci-shard", default=None, metavar="I/N",
                     help="run only the test files of shard I of N, a partition of tests/ by a stable hash of each file's path (tests/ci_shard.py)")


def pytest_configure(config):
    spec = config.getoption("--ci-shard")
    if spec is not None:
        try:
            config.ci_shard = ci_shard.parse(spec)
        except ValueError as e:
            raise pytest.UsageError(str(e)) from None


def pytest_ignore_collect(collection_path, config):
    shard = getattr(config, "ci_shard", None)
    if shard is None or not ci_shard.is_test_file(collection_path.name) or not collection_path.is_file():
        return None
    try:
        rel = pathlib.Path(collection_path).resolve().relative_to(ci_shard.ROOT).as_posix()
    except ValueError:
        return None
    return True if ci_shard.shard_of(rel, shard[1]) != shard[0] else None
