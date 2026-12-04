"""Where the repository is. One definition, so a script does not carry its own copy.

`repo_root()` walks up from a file (default: this one) to the folder that holds pyproject.toml. It fails, rather than spinning, at the filesystem root (IWA-66).
Twenty-six scripts each had their own copy of this; none of them differs in what it returns.

The database container is resolved by `dt.db.container()`; that is the one place the rule lives.
"""

from __future__ import annotations

import pathlib


def repo_root(_p: str | pathlib.Path | None = None) -> pathlib.Path:
    """The repository root above `_p`, a file or folder (default: this module's own file)."""
    d = pathlib.Path(__file__ if _p is None else _p).resolve()
    while not (d / "pyproject.toml").exists():
        if d.parent == d:
            raise RuntimeError(
                "repository root (pyproject.toml) not found above " + str(_p or __file__)
            )
        d = d.parent
    return d
