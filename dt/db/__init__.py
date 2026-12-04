"""Database access. Nothing outside this package builds a psql command line."""

from dt.db.client import (
    bind,
    container,
    copy_from_csv,
    describe,
    dsn,
    execute,
    frame,
    psql,
    rows,
    text,
)

__all__ = [
    "text",
    "rows",
    "frame",
    "execute",
    "bind",
    "copy_from_csv",
    "psql",
    "container",
    "dsn",
    "describe",
]
