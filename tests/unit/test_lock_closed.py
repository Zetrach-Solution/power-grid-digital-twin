"""The lock is closed under its own dependencies.

The lock is compiled with ``--no-deps`` and installed with ``--require-hashes``, which refuses any
requirement that is not pinned with ``==``. A dependency missing from the lock therefore breaks the
image build (issue 575: ``rich``, needed by import-linter). The environment this test runs in is
installed from the lock, so its metadata says what each locked package needs.
"""

import pathlib
import re
from importlib import metadata

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

LOCK = pathlib.Path(__file__).resolve().parents[2] / "requirements_lock.txt"


def _locked() -> set[str]:
    text = LOCK.read_text(encoding="utf-8")
    return {canonicalize_name(m) for m in re.findall(r"^([A-Za-z0-9_.-]+)==", text, re.M)}


def test_every_dependency_of_a_locked_package_is_locked():
    locked = _locked()
    missing = {}
    for dist in metadata.distributions():
        name = canonicalize_name(dist.metadata["Name"] or "")
        if name not in locked:
            continue
        for line in dist.requires or []:
            req = Requirement(line)
            if req.marker is not None and not req.marker.evaluate({"extra": ""}):
                continue
            if canonicalize_name(req.name) not in locked:
                missing.setdefault(req.name, []).append(name)
    assert not missing, f"not in requirements_lock.txt (needed by): {missing}"
