"""Whether a migration file can run in one transaction: the rule the migration tests read over each file.

Flyway applies the migrations (decision 0064, db/flyway/migrate.py) and runs each file in one transaction with its history row. That holds only
for a file with no transaction control of its own (a BEGIN/COMMIT in the file would end Flyway's transaction early) and no statement that
PostgreSQL refuses inside a transaction block. `plan` names which of the three a file is; the tests of each migration assert 'single'.

Pure functions, no IO, so the rule is tested without a database.
"""
import re

OWN_TRANSACTION = re.compile(r"^\s*(BEGIN|START\s+TRANSACTION|COMMIT|END|ROLLBACK)\s*;", re.M | re.I)
NOT_IN_A_TRANSACTION = re.compile(r"CONCURRENTLY|^\s*VACUUM\b|ALTER\s+SYSTEM|CREATE\s+DATABASE|DROP\s+DATABASE|ALTER\s+TYPE\b[^;]*\bADD\s+VALUE|CREATE\s+TABLESPACE",
                                  re.M | re.I)
PSQL_METACOMMAND = re.compile(r"^\s*[\x5c]\w+", re.M)


def code_only(sql):
    """The SQL with block comments and line comments removed, so a word in a comment decides nothing. A `--` inside a string literal is cut too, which can only
    make the answer more cautious (a statement hidden after it is not seen, and `plan` then reports the file as it stands)."""
    sql = re.sub(r"/\*.*?\*/", "", sql, flags=re.S)
    return "\n".join(line.split("--")[0] for line in sql.splitlines())


def plan(sql):
    """'single' (runs in one transaction with its history row), 'own' (the file controls its own transaction) or 'plain' (a statement or a psql command that
    cannot run inside a transaction block). 'own' wins over 'plain': a file that opens its own transaction has already decided."""
    c = code_only(sql)
    if OWN_TRANSACTION.search(c):
        return "own"
    if NOT_IN_A_TRANSACTION.search(c) or PSQL_METACOMMAND.search(c):
        return "plain"
    return "single"
