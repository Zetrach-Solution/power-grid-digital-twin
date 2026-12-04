#!/usr/bin/env python3
"""Which relations does a migration file name? (used by db/rehearsal/migration_rehearsal.sh)

The rehearsal copies only what a migration touches. This reads the SQL text and returns every qualified name
(schema.name) in it, with comments and string literals removed so that a table named in a comment or in a message
is not counted. It also lists unqualified names after FROM / JOIN / INTO / UPDATE / TABLE, which this reading cannot
resolve (they depend on search_path); the caller warns about them rather than guessing.

Reading the text is the cheap half. The other half, which views read which tables, is done by the database catalog
in the throwaway (the script's closure query), because only the catalog knows it.
"""
import re
import sys

_SQL_WORDS = {
    "select", "only", "lateral", "values", "unnest", "generate_series", "jsonb_to_recordset", "json_to_recordset",
    "exists", "not", "if", "as", "set", "the", "a", "and", "or", "pg_catalog", "information_schema", "temp", "temporary",
    "unlogged", "materialized", "view", "table", "function", "index", "schema", "extension", "trigger", "policy",
    "role", "default", "on", "using", "with", "each", "row", "statement", "all", "tables", "in", "from", "to",
}


def strip_sql(text: str) -> str:
    """Remove -- comments, /* */ comments, 'strings' and $$ bodies$$ (their content is not a relation reference)."""
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    text = re.sub(r"--[^\n]*", " ", text)
    text = re.sub(r"\$([A-Za-z_]*)\$.*?\$\1\$", " ", text, flags=re.S)
    text = re.sub(r"'(?:[^']|'')*'", "''", text)
    return text


_QUALIFIED = re.compile(r'(?<![\w."])"?([a-z_][a-z0-9_]*)"?\s*\.\s*"?([a-z_][a-z0-9_]*)"?(?![\w(])', re.I)
_UNQUALIFIED = re.compile(
    r"\b(?:from|join|into|update|table)\s+(?:if\s+(?:not\s+)?exists\s+)?(?:only\s+)?([a-z_][a-z0-9_]*)\b(?!\s*[.(])", re.I)


def qualified_names(sql: str) -> set:
    return {f"{a.lower()}.{b.lower()}" for a, b in _QUALIFIED.findall(strip_sql(sql))}


def unqualified_names(sql: str) -> set:
    names = {m.lower() for m in _UNQUALIFIED.findall(strip_sql(sql))}
    return {n for n in names if n not in _SQL_WORDS}


def main(argv):
    if len(argv) != 3 or argv[1] not in ("qualified", "unqualified"):
        print("usage: migration_touches.py qualified|unqualified FILE", file=sys.stderr)
        return 2
    with open(argv[2], encoding="utf-8") as f:
        sql = f.read()
    for n in sorted(qualified_names(sql) if argv[1] == "qualified" else unqualified_names(sql)):
        print(n)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
