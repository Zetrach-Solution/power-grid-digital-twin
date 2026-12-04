"""Contract C20's rule: which files reach the database without going through dt/db.

dt/db is where the target is resolved (fail-closed inside a frozen bundle), where
DT_DSN picks the route, and where a caller's role comes from (migrate_018). A file
that builds its own `docker exec ... psql` command line bypasses all three.

The rule looks at code only: the word "docker" anywhere in a file's syntax tree.
Comments do not survive the tree, so a note explaining a move onto dt/db is not
flagged; the first, substring-based version flagged exactly that. A file that does
not parse is reported, not skipped: a checker that quietly looks at less is the
failure this project has already paid for once.

Files that still build their own command line are listed in
governance/db_migration_debt.txt, and C20 is a ratchet on that list: a file may
leave it, never join it.

Scanned: dt/ since 2026-08-01, pipelines/ since 2026-09-12 (IWA-111). Until then
pipelines/ was outside the scan, so five scripts there reached the database as the
postgres superuser and no ledger listed them.
"""
import ast
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCANNED = ("dt", "pipelines")
EXEMPT = ("dt", "db")                    # the layer itself
LEDGER = ROOT / "governance" / "db_migration_debt.txt"


def scan(root=ROOT, dirs=SCANNED):
    """(callers, unparsable): repository-relative paths under `dirs`, sorted."""
    root = pathlib.Path(root)
    callers, unparsable = [], []
    for d in dirs:
        for py in sorted((root / d).rglob("*.py")):
            rel = py.relative_to(root)
            if rel.parts[:2] == EXEMPT:
                continue
            try:
                tree = ast.parse(py.read_text(encoding="utf-8", errors="replace"))
            except SyntaxError:
                unparsable.append(rel.as_posix())
                continue
            if "docker" in ast.dump(tree):
                callers.append(rel.as_posix())
    return sorted(callers), sorted(unparsable)


def read_ledger(path=LEDGER):
    """The ledger's file lines; an absent ledger lists nothing, so every caller is new."""
    path = pathlib.Path(path)
    if not path.exists():
        return set()
    return {l.strip() for l in path.read_text(encoding="utf-8").splitlines()
            if l.strip() and not l.startswith("#")}


def ratchet(callers, ledger):
    """(new, gone): callers the ledger does not list, and listed files that no longer qualify."""
    return sorted(set(callers) - set(ledger)), sorted(set(ledger) - set(callers))


# ---- the second rule: nobody spells the superuser by hand (decision 0023, Zetrach-Solution/power-grid-dt-history#183) --------------------
#
# dt.db.client.user() is where a session's database role comes from: pgdt_platform by default, the
# superuser only with DT_DB_SUPERUSER=1, logged. A file that writes `-U postgres` itself skips that, and
# one ad-hoc statement from it can overwrite the source of truth. This is a banned-pattern lint with a
# shrink-only baseline (the semgrep / ruff baseline idea; the same ratchet as C20 and C25): a file may
# leave governance/superuser_literal_debt.txt, never join it. Files that are superuser by nature
# (db/apply_migrations.py, db/tuning.py, the healthcheck) stay on the baseline with their reason.
#
# Python files are read as syntax trees (a docstring or a comment that explains the rule is not a
# violation): a `-U` string followed directly by a `postgres` string in a list, tuple or call, or one
# string that holds `-U postgres`. Shell, PowerShell and YAML files are matched as text. Not scanned:
# tests/ (they plant the pattern on purpose), docs/, and dt/db itself.
SU_SCANNED = ("dt", "pipelines", "governance", "db", "orchestration", ".github")
SU_TOP_FILES = ("docker-compose.yml",)
SU_TEXT_SUFFIXES = (".ps1", ".sh", ".yml", ".yaml", ".bat", ".cmd", ".env", ".toml", ".cfg", ".ini", ".conf", ".json")
SU_EXEMPT = (("dt", "db"),)               # the layer itself
SU_LEDGER = ROOT / "governance" / "superuser_literal_debt.txt"
# Every way this repository could name the superuser as the connecting user (the Reviewer's list on Zetrach-Solution/power-grid-dt-history#187, 2026-10-08):
#   -U postgres  -Upostgres  -U','postgres      the psql / pg_dump flag, spaced, glued or split into list items
#   --username postgres  --username=postgres  the long flag
#   PGUSER=postgres  PGUSER: postgres          the libpq environment variable, in a shell line, a YAML file or a string
#   postgresql://postgres@...                  a URI with the superuser as its user
#   user=postgres  username=postgres           a libpq key/value connection string or a keyword in text
# and, in Python syntax trees, a keyword argument user=/username=/PGUSER= or a dict key of those names holding
# "postgres", and os.environ["PGUSER"] = "postgres". The pattern's left edge keeps POSTGRES_USER and prose words
# from matching, and a name that merely begins with postgres (postgres_ro) does not match.
_SU_FORMS = {                                  # one pattern per spelling, so a test can remove one and watch it go unseen
    "short flag":   r"(?<![\w-])-U[\s\"',]*postgres\b",
    "long flag":    r"(?<![\w])--username[=\s\"',]+postgres\b",
    "environment":  r"(?<![\w])PGUSER\s*[=:]\s*[\"']?postgres\b",
    "uri":          r"postgres(?:ql)?://postgres\b[^@\s/]*@",
    "key/value":    r"(?<![\w])(?:user|username)\s*=\s*[\"']?postgres\b",
}
_SU_TEXT = re.compile("|".join(_SU_FORMS.values()))
_SU_STR = _SU_TEXT
_SU_KEYS = ("user", "username", "PGUSER")


def _docstring_ids(tree):
    ids = set()
    for n in ast.walk(tree):
        if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.body:
            first = n.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                ids.add(id(first.value))
    return ids


def _is_postgres(node):
    return isinstance(node, ast.Constant) and node.value == "postgres"


def _py_names_superuser_by_keyword(n):
    """A keyword argument, a dict entry or an environ assignment that sets the connecting user to postgres."""
    if isinstance(n, ast.keyword) and n.arg in _SU_KEYS and _is_postgres(n.value):
        return True                                                       # psycopg.connect(user="postgres")
    if isinstance(n, ast.Dict):
        for k, v in zip(n.keys, n.values, strict=True):
            if isinstance(k, ast.Constant) and k.value in _SU_KEYS and _is_postgres(v):
                return True                                               # {"user": "postgres"}, env={"PGUSER": "postgres"}
    if isinstance(n, ast.Assign) and _is_postgres(n.value):
        for t in n.targets:
            if isinstance(t, ast.Subscript) and isinstance(t.slice, ast.Constant) and t.slice.value in _SU_KEYS:
                return True                                               # os.environ["PGUSER"] = "postgres"
    return False


def _py_spells_superuser(tree):
    skip = _docstring_ids(tree)
    for n in ast.walk(tree):
        if _py_names_superuser_by_keyword(n):
            return True
        seq = n.elts if isinstance(n, (ast.List, ast.Tuple)) else n.args if isinstance(n, ast.Call) else None
        if seq:
            vals = [e.value if isinstance(e, ast.Constant) and isinstance(e.value, str) else None for e in seq]
            if any(a in ("-U", "--username") and b == "postgres" for a, b in zip(vals, vals[1:], strict=False)):
                return True
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in skip and _SU_STR.search(n.value):
            return True
    return False


def su_files(root=ROOT):
    """Every file the superuser rule considers, before its suffix is looked at (the net itself, so a test can show it is
    not empty: a rule that sees no files reports zero spellers, the way the firewall once reported zero violations)."""
    root = pathlib.Path(root)
    files = [root / f for f in SU_TOP_FILES if (root / f).exists()]
    for d in SU_SCANNED:
        if (root / d).is_dir():
            files += sorted(p for p in (root / d).rglob("*") if p.is_file() and "__pycache__" not in p.parts)
    return files


def scan_superuser(root=ROOT):
    """(spellers, unparsable): repository-relative paths that spell the superuser themselves (any form in _SU_FORMS), sorted."""
    root = pathlib.Path(root)
    spellers, unparsable = [], []
    files = su_files(root)
    for f in files:
        rel = f.relative_to(root)
        if any(rel.parts[:len(e)] == e for e in SU_EXEMPT):
            continue
        if f.suffix == ".py":
            try:
                tree = ast.parse(f.read_text(encoding="utf-8", errors="replace"))
            except SyntaxError:
                unparsable.append(rel.as_posix())
                continue
            if _py_spells_superuser(tree):
                spellers.append(rel.as_posix())
        elif f.suffix in SU_TEXT_SUFFIXES or f.name in SU_TOP_FILES:
            if _SU_TEXT.search(f.read_text(encoding="utf-8", errors="replace")):
                spellers.append(rel.as_posix())
    return sorted(set(spellers)), sorted(unparsable)
