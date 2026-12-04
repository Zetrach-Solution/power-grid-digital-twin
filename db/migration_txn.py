"""How apply_migrations.py runs one migration file: in a single transaction together with its ledger row, unless the file cannot be.

Before this, a file was sent to psql as it stood and the ledger row went in a second call. A failure partway through a file left a half-migrated schema (ON_ERROR_STOP
stops at the failing statement, and everything before it had already committed), and a failure between the file and the row left the migration applied with no ledger row
(lead audit 2026-11-03, finding 2). Now a file that has no transaction control of its own runs with psql's single-transaction mode and the ledger insert appended to the same
stream, so both happen or neither does. A file that already carries its own BEGIN/COMMIT is atomic in itself and runs as it is; wrapping it would make its COMMIT end the
outer transaction early. A file with a statement that PostgreSQL refuses inside a transaction block is run as before.

It also decides the checksum repair (`apply_migrations.py --repair`, the ledger db/checksum_repairs.txt; the section at the end of this file).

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
    """'single' (run in one transaction with the ledger row), 'own' (the file controls its own transaction) or 'plain' (a statement or a psql command that cannot run
    inside a transaction block). 'own' wins over 'plain': a file that opens its own transaction has already decided."""
    c = code_only(sql)
    if OWN_TRANSACTION.search(c):
        return "own"
    if NOT_IN_A_TRANSACTION.search(c) or PSQL_METACOMMAND.search(c):
        return "plain"
    return "single"


def ledger_sql(version, filename, digest):
    """The ledger insert for one applied file. The three values are read from the repository (a version of digits, a file name, a hex digest), never from outside."""
    for name, value, pattern in (("version", version, r"\d+"), ("filename", filename, r"[\w.\-]+"), ("digest", digest, r"[0-9a-f]+")):
        if not re.fullmatch(pattern, value):
            raise ValueError(f"{name} {value!r} is not in the form the ledger accepts")
    return (f"INSERT INTO metadata.schema_migrations(version, filename, sha256, note)\n"
            f"VALUES ('{version}','{filename}','{digest}','apply_migrations.py')\n"
            f"ON CONFLICT (version) DO UPDATE SET sha256=EXCLUDED.sha256, applied_at=now();\n")


def stream_for(sql_bytes, version, filename, digest):
    """(psql arguments, stdin bytes, ledger_written) for one file. With 'single', the stream is the file followed by the ledger insert and psql gets -1 and -f -, so
    ON_ERROR_STOP rolls the whole thing back. Otherwise the stream is the file alone and the caller records the ledger row afterwards."""
    how = plan(sql_bytes.decode("utf-8"))
    if how == "single":
        tail = b"\n;\n" + ledger_sql(version, filename, digest).encode("ascii")
        return ["-1", "-f", "-"], sql_bytes + tail, True
    return [], sql_bytes, False


# ---- checksum repair (Flyway's `repair`, Liquibase's `clearCheckSums`, made explicit and auditable) -------------------------------------------------------------
#
# apply_migrations.py records sha256(file, CRLF -> LF)[:16] for each applied version, and --verify reads any later edit as tampering. A reviewed edit of an applied
# file that changes no statement (a comment, the text of a message) is realigned by --repair, and only through db/checksum_repairs.txt: one committed line per
# version, `version|old_sha16|new_sha16|reason`. --repair moves a recorded value from old to new only where the database records old and the file hashes to new,
# all versions in one transaction or none. --verify names a version whose database still records old while its file hashes to new as "repair pending", never clean.

REPAIR_LINE = re.compile(r"(\d{3})\|([0-9a-f]{16})\|([0-9a-f]{16})\|(\S.*)")
APPLIED, PENDING, TAMPERED = "applied", "repair pending", "tampered"


def parse_repairs(text):
    """{version: (old, new, reason)} from the text of db/checksum_repairs.txt. Blank lines and lines starting with # are skipped; any other line must be
    `version|old|new|reason` (three digits, two different 16-digit lowercase hex digests, a reason), and a version appears once. Raises ValueError otherwise."""
    out = {}
    for n, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        m = REPAIR_LINE.fullmatch(line)
        if not m:
            raise ValueError(f"line {n}: {line!r} is not version|old_sha16|new_sha16|reason")
        v, old, new, reason = m.groups()
        if old == new:
            raise ValueError(f"line {n}: version {v} has the same old and new digest")
        if v in out:
            raise ValueError(f"line {n}: version {v} is listed twice")
        out[v] = (old, new, reason.strip())
    return out


def checksum_state(recorded, current, repair=None):
    """APPLIED, PENDING or TAMPERED for one applied version. `recorded` is the database's digest ('' or None for a row registered without one), `current` the
    file's (None when there is no file), `repair` the version's ledger entry (old, new, reason) or None. A row or a file with nothing to compare is APPLIED, as
    --verify has always read it."""
    if not recorded or current is None or recorded == current:
        return APPLIED
    if repair and recorded == repair[0] and current == repair[1]:
        return PENDING
    return TAMPERED


def repair_plan(repairs, recorded, current, sealed=()):
    """(updates, skipped, refusals) for --repair. `repairs` is parse_repairs' result, `recorded` {version: digest} of the database's rows, `current` {version:
    digest} of the files. updates: [(version, old, new)] where the database records old and the file hashes to new. skipped: [(version, why)] where there is
    nothing to move (the database records new already, or the version is not applied, so --apply records the file's own digest). refusals: a message for every
    other entry; the caller changes nothing when there is one."""
    updates, skipped, refusals = [], [], []
    for v in sorted(repairs):
        old, new, _ = repairs[v]
        if v in sealed:
            refusals.append(f"{v}: sealed (db/SEALED.txt); a sealed version is never repaired")
        elif current.get(v) is None:
            refusals.append(f"{v}: no db/migrate_{v}_*.sql in this checkout")
        elif current[v] != new:
            refusals.append(f"{v}: the file hashes to {current[v]}, the ledger says {new} (the file changed again, or the line is wrong)")
        elif v not in recorded:
            skipped.append((v, "not applied: --apply records the file's own digest"))
        elif recorded[v] == new:
            skipped.append((v, "already repaired"))
        elif recorded[v] == old:
            updates.append((v, old, new))
        else:
            refusals.append(f"{v}: the database records {recorded[v] or 'no digest'}, the ledger expects {old}")
    return updates, skipped, refusals


# Run with psql -1, so every row moves in one transaction or none does. The ledger lines travel in a psql variable, which psql quotes as a literal, and reach the
# block through a transaction-local setting (psql does not interpolate inside a dollar-quoted body). The block re-reads each row under FOR UPDATE and raises
# unless it still records old, so a row that moved after the plan was made rolls everything back.
REPAIR_SQL = """SELECT set_config('pgdt.checksum_repairs', :'repairs', true);
DO $$
DECLARE
  item text;
  v text;
  old_sha text;
  new_sha text;
  got text;
BEGIN
  FOREACH item IN ARRAY string_to_array(current_setting('pgdt.checksum_repairs'), ',') LOOP
    v := split_part(item, ':', 1);
    old_sha := split_part(item, ':', 2);
    new_sha := split_part(item, ':', 3);
    SELECT sha256 INTO got FROM metadata.schema_migrations WHERE version = v FOR UPDATE;
    IF NOT FOUND OR got IS DISTINCT FROM old_sha THEN
      RAISE EXCEPTION 'checksum repair refused: version % records %, the ledger expects %; nothing was changed', v, coalesce(got, 'no row'), old_sha;
    END IF;
    UPDATE metadata.schema_migrations
       SET sha256 = new_sha,
           note = concat_ws(' | ', note, 'checksum ' || old_sha || ' -> ' || new_sha || ' by apply_migrations.py --repair (db/checksum_repairs.txt)')
     WHERE version = v;
  END LOOP;
END
$$;
"""


def repair_stream(updates):
    """(psql arguments, stdin bytes) that move every (version, old, new) of `updates` in one transaction. Raises ValueError on an empty list or a value that is
    not a three-digit version or a 16-digit hex digest."""
    if not updates:
        raise ValueError("no update to make")
    for v, old, new in updates:
        if not (re.fullmatch(r"\d{3}", v) and re.fullmatch(r"[0-9a-f]{16}", old) and re.fullmatch(r"[0-9a-f]{16}", new)):
            raise ValueError(f"{(v, old, new)!r} is not a version and two 16-digit digests")
    return ["-1", "-f", "-", "-v", "repairs=" + ",".join(":".join(u) for u in updates)], REPAIR_SQL.encode("ascii")
