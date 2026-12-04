"""The language, naming and database ratchet (issue 666, decision 0026, the English-only rule in CLAUDE.md; Zetrach-Solution/power-grid-dt-history#1776 for the database).

    python governance/lint_ratchet.py --check            fail on any disallowed (unmarked) CJK character in a tracked text file, if marked characters
                                                         rise, if a new file is named with a version or a state, or if a
                                                         file's psql shell-outs and SQL built by string formatting rise (the `sql` section), or
                                                         if the runnable files differ from the `entry_points` section
    python governance/lint_ratchet.py --report           per-owner and per-file counts (the rewrite schedule)
    python governance/lint_ratchet.py --ratchet-down     rewrite the baseline with the lower counts; refuses to write a higher one
    python governance/lint_ratchet.py --write-baseline   first baseline only (refuses if one exists)
    python governance/lint_ratchet.py --convert-to-characters   one-time: rewrite a line-count baseline in characters, from a tree that obeys it
    python governance/lint_ratchet.py --write-sql-baseline      one-time: add the `sql` section to a baseline that has none
    python governance/lint_ratchet.py --write-entry-points-baseline   one-time: add the `entry_points` section to a baseline that has none
    python governance/lint_ratchet.py --write-naming-baseline   one-time: add the `naming` section to a baseline that has none

The database ratchet is described where it is defined (SQL_EXEMPT and the functions after it).
Retired names: --check also fails when a file's count of the names the naming registry retires rises (the `naming` section; NAMING_RETIRED and the
functions after it; the registry is the section `names` of docs/architecture/model.yaml).
Forbidden names: --check also fails when any tracked file carries a person's name the registry forbids, in its text or its path (FORBIDDEN_NAMES,
held as digests, and the functions after it); there is no baseline.
Forbidden addresses: --check also fails when any tracked file carries, in its text or its path, an IPv4 address of a network of our own hosts
(FORBIDDEN_NETWORKS, held as digests, and the functions after it); there is no baseline.
Entry points: --check also fails on a new runnable Python file (a __main__ guard) outside the baseline's `entry_points`, and on a listed file that
lost its guard; production work is an Airflow task, a host_tasks.yaml entry or a dbt model (ENTRY_GUARD_LINE and the functions after it).

What is counted. The Japanese and Chinese characters (the same character set as operator/cjk_check.py: kana, CJK ideographs, halfwidth katakana)
on the lines of a tracked text file (a type in TEXT_EXT; the pull request that adds a type records its files' marked characters, which
compare_to_base does not read as a raise), one per character, except:
  * files under EXEMPT below, which is code and not data in governance/lint_baseline.json: a pull request cannot widen it without changing this
    file, and the test compares the baseline with the base branch;
  * a line carrying `cjk-ok: <class>`, where the class is one of ja-ui, source-term, data, professor (an unknown class exempts nothing);
  * lines between `cjk-ok-begin: <class>` and `cjk-ok-end`. A begin and an end on the same line, or a begin with no later end, exempts nothing:
    the marker fails closed, so a stray begin cannot hide the rest of a file.
The rule is absolute (the project lead's ruling before the repository is published): no file may carry a disallowed character, so the baseline's
`cjk` section is empty and check_absolute() refuses any entry in it. Marked characters are counted too, in the baseline's `markers`, and for each file
disallowed plus marked may not rise: marking makes allowed characters visible, it never hides new ones. The unit is the character, not the line, so a formatter
that re-wraps a line cannot move a count (it changes layout, never the characters of a string or a comment) and any added character raises it. The
baseline records its unit (`"unit": "characters"`); a baseline in lines is refused by --check. A new Japanese interface string therefore needs a
deliberate baseline change, reviewed by the baseline's owner.

Naming. A tracked file whose name carries a version or a state (`_v2`, `-new`, `.final`, `_old`, `_bak`, ...) must be listed in the baseline's
`names`; a new such file fails (decision 0026: versions live in tags and changelogs, never in names). Only the file name is looked at, not the folders.

Relative links. Every relative link in a tracked Markdown file (`[text](path)`, `![alt](path)`, `[id]: path`) must name a tracked file or folder,
resolved from the linking file's folder (a leading `/` from the repository root, as GitHub does). Links with a scheme (`https:`, `mailto:`) and
bare `#anchors` are not followed, the anchor of a path is dropped, and fenced code and code spans are skipped. This is not a ratchet: the count
is zero and stays zero (`dead_links()`, run over the repository by tests/unit/test_lint_ratchet.py). A file under an `archive/` folder is
history and is not checked; a link from a living document into one is.

The scanner proves it detects Japanese before it counts anything: `prove_detects()` runs on every scan, and a character class that stopped matching
(the failure of Git Bash grep, which finds nothing and says "clean") raises instead of reporting zero. Git Bash grep cannot be used for this.
This file and its test are written without a single CJK character (code points are built with chr()), and the test scans them.
"""
import argparse
import ast
import fnmatch
import json
import pathlib
import posixpath
import re
import subprocess
import sys
import urllib.parse

ROOT = pathlib.Path(__file__).resolve().parents[1]
BASELINE = ROOT / "governance" / "lint_baseline.json"
BASE_REF = "origin/main"
TEXT_EXT = {".py", ".md", ".sql", ".yaml", ".yml", ".js", ".mjs", ".ts", ".tsx", ".html", ".ps1", ".sh", ".toml", ".txt", ".cfg", ".ini", ".css"}
CJK = re.compile("[" + "".join(chr(a) + "-" + chr(b) for a, b in ((0x3040, 0x30FF), (0x3400, 0x9FFF), (0xFF66, 0xFF9F))) + "]")
CLASSES = ("ja-ui", "source-term", "data", "professor")
MARK = re.compile(r"cjk-ok:\s*(?:" + "|".join(CLASSES) + r")(?![\w-])")
BEGIN = re.compile(r"cjk-ok-begin:\s*(?:" + "|".join(CLASSES) + r")(?![\w-])")
END = "cjk-ok-end"
SAMPLES_YES = tuple("".join(chr(c) for c in cps) for cps in ((0x65E5, 0x672C, 0x8A9E), (0x3072, 0x3089, 0x304C, 0x306A), (0x30AB, 0x30BF, 0x30AB, 0x30CA),
                                                           (0xFF8A, 0xFF9D, 0xFF76, 0xFF78), (0x4E2D, 0x6587)))
SAMPLES_NO = ("ASCII only", "caf" + chr(0xE9) + " " + chr(0xFC) + " " + chr(0xE9) + chr(0xE8), "")
STATE_TOKENS = {"new", "final", "old", "tmp", "temp", "copy", "bak", "backup", "latest", "draft", "wip"}
VERSION_TOKEN = re.compile(r"v\d+[a-z]?")

# The places CLAUDE.md allows Japanese. Code, so widening it is a change to this file and shows in review.
EXEMPT = [
    "docs/GLOSSARY.md",                  # the source-term column: the glossary maps each Japanese source term to the project's English term
    "dt/publish/*.template.html",        # Japanese interface strings in the map's page templates; the code beside them is counted
    "data/**",                           # data identifiers and source values
    "output/vendor/**",                  # third-party minified code shipped beside the map, not ours to rewrite
    "web/src/data/strings.served.ts",    # generated by web/scripts/strings-from-docs.mjs from the copy documents' JA UI copy fences,
    "web/src/data/strings.buildtime.ts", # which are allowed text by rule (JA_COPY_DIRS); the generator itself is counted
]


def prove_detects(rx=None):
    """Raise unless the character class matches Japanese and Chinese samples and rejects ASCII and Latin accents."""
    rx = rx or CJK
    for s in SAMPLES_YES:
        if not rx.search(s):
            raise SystemExit("lint_ratchet: the CJK pattern does not match a Japanese or Chinese sample: refusing to report a count (a blind scanner reports zero)")
    for s in SAMPLES_NO:
        if rx.search(s):
            raise SystemExit("lint_ratchet: the CJK pattern matches ASCII or Latin text: refusing to report a count")


def tracked_files(root=None):
    root = root or ROOT
    p = subprocess.run(["git", "-C", str(root), "ls-files", "-z"], capture_output=True, check=True)
    return sorted(x for x in p.stdout.decode("utf-8").split("\0") if x)


def load_baseline(path=None):
    path = pathlib.Path(path or BASELINE)
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    data.setdefault("markers", {})
    return data


def is_exempt(path, exempt=None):
    return any(fnmatch.fnmatch(path, g) or (g.endswith("/**") and path.startswith(g[:-2])) for g in (EXEMPT if exempt is None else exempt))


# The product copy documents give each Japanese interface string in a fenced block under a line that begins "JA UI copy". In these two folders the
# fenced block is allowed text by rule: it is neither counted nor marked. The rule is narrow on purpose: the folders, the intro line, and the fence.
JA_COPY_DIRS = ("docs/product/copy/", "docs/product/claims/")
JA_COPY_INTRO = re.compile(r"^\s*(?:#+\s*)?JA UI copy(?![\w-])")


def ja_copy_fence_lines(lines):
    """Indexes of the lines inside a fenced block whose nearest preceding non-blank line begins with `JA UI copy` (the fence lines included)."""
    out, i = set(), 0
    while i < len(lines):
        if JA_COPY_INTRO.match(lines[i]):
            j = i + 1
            while j < len(lines) and not lines[j].strip():
                j += 1
            if j < len(lines) and lines[j].lstrip().startswith("```"):
                end = None
                for k in range(j + 1, len(lines)):
                    if lines[k].lstrip().startswith("```"):
                        end = k if lines[k].strip() == "```" else None      # only a bare closing fence closes it; an opening fence (```bash) means unclosed
                        break
                if end is not None:
                    out.update(range(j, end + 1))
                    i = end + 1
                    continue
        i += 1
    return out


def classify_lines(text, path=None):
    """([1-based numbers of disallowed CJK lines], [numbers of marked CJK lines]). A line is marked by `cjk-ok: <class>` or by sitting between a
    `cjk-ok-begin: <class>` line and a later `cjk-ok-end` line; a begin that shares its line with an end, or has no later end, marks nothing.
    With a `path` under JA_COPY_DIRS, the fenced blocks under a `JA UI copy` line are skipped (allowed by rule)."""
    lines = text.splitlines()
    allowed = ja_copy_fence_lines(lines) if path and str(path).replace("\\", "/").startswith(JA_COPY_DIRS) else set()
    in_block, i = set(), 0
    while i < len(lines):
        if BEGIN.search(lines[i]) and END not in lines[i]:
            end = next((j for j in range(i + 1, len(lines)) if END in lines[j]), None)
            if end is not None:
                in_block.update(range(i, end + 1))
                i = end + 1
                continue
        i += 1
    bad, marked = [], []
    for idx, line in enumerate(lines):
        if idx in allowed or not CJK.search(line):
            continue
        (marked if (idx in in_block or MARK.search(line)) else bad).append(idx + 1)
    return bad, marked


def disallowed_line_numbers(text, path=None):
    return classify_lines(text, path)[0]


def classify_chars(text, path=None):
    """(disallowed CJK characters, marked CJK characters) in a text: the CJK characters on the lines classify_lines reports."""
    lines = text.splitlines()
    bad, marked = classify_lines(text, path)
    return (sum(len(CJK.findall(lines[i - 1])) for i in bad), sum(len(CJK.findall(lines[i - 1])) for i in marked))


def count_chars(text, path=None):
    """Number of disallowed CJK characters in a text."""
    return classify_chars(text, path)[0]


def count_lines(text, path=None):
    """Number of disallowed CJK lines in a text."""
    return len(classify_lines(text, path)[0])


def name_problem(path):
    """Why a file name carries a version or a state, or ''. Only the file name, split on _ - and ."""
    name = pathlib.PurePosixPath(path).name
    for tok in re.split(r"[_\-.]", name.lower()):
        if tok in STATE_TOKENS:
            return f"state word {tok!r} in the file name"
        if VERSION_TOKEN.fullmatch(tok):
            return f"version {tok!r} in the file name"
    return ""


def scan(root=None, files=None, exempt=None):
    """({path: disallowed CJK characters}, {path: marked CJK characters}, [paths with a version or state name]); only files above zero are listed."""
    prove_detects()
    root = root or ROOT
    counts, marks, names = {}, {}, []
    for path in (files if files is not None else tracked_files(root)):
        if name_problem(path):
            names.append(path)
        if pathlib.PurePosixPath(path).suffix.lower() not in TEXT_EXT or is_exempt(path, exempt):
            continue
        try:
            text = (pathlib.Path(root) / path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        bad, marked = classify_chars(text, path)
        if bad:
            counts[path] = bad
        if marked:
            marks[path] = marked
    return counts, marks, sorted(names)


# ---- the database ratchet (Zetrach-Solution/power-grid-dt-history#1776): no new psql shell-out, no new SQL built by string formatting -------------------------------------------------
#
# dt/db binds values through the driver and composes identifiers with psycopg.sql. The rest of the repository still has psql shell-outs and SQL put
# together by f-string, and converting it is work for its owners; this keeps it from growing. The baseline's `sql` section holds, per file, the number
# of findings, and like the CJK counts a file's number may only fall (--ratchet-down) and the section is held to the base branch's.
#
# A finding in a Python file (read as a syntax tree, so a comment or a docstring that explains the rule is not one):
#   psql shell-out     the program name as an argument (`["docker", "exec", c, "psql", ...]`, `shutil.which(...)` of it), a string that runs it
#                      with a flag (`"psql -U ..."`, an f-string included), or a call of dt.db's escape hatch (`db.psql(...)`, `psql(...)` imported
#                      from dt.db);
#   formatted SQL      an f-string with an interpolation, a `.format()` or `%` on a string literal, or a `+` concatenation of a string literal and a
#                      value, where the literal text reads as a SQL statement (SQL_STATEMENT, case-insensitive).
# In a shell, PowerShell, YAML or batch file a line that runs the psql client with a flag is a psql shell-out (comments included: such files are
# matched as text). Not scanned: SQL_EXEMPT (the tests plant the patterns on purpose). A Python file that does
# not parse is a failure, not a file skipped. The scanner proves it detects each kind before it counts (prove_sql_detects).
# A statement assembled from fragments that do not read as SQL on their own (`q += f" AND k = {v}"`) is not seen: the ratchet holds what it can see.
SQL_EXEMPT = ["tests/**",
              "governance/lint_ratchet.py"]      # this scanner: its samples (SQL_SAMPLES_YES) are findings on purpose
SQL_SHELL_EXT = {".ps1", ".sh", ".yml", ".yaml", ".bat", ".cmd"}
SQL_STATEMENT = re.compile(
    r"\bSELECT\b[\s\S]*?\bFROM\b|\bINSERT\s+INTO\b|\bUPDATE\s+\S+\s+SET\b|\bDELETE\s+FROM\b|\bTRUNCATE\s+(?:TABLE\s+)?\S"
    r"|\bCOPY\b[\s\S]*?\b(?:FROM|TO)\s+(?:STDIN|STDOUT|PROGRAM|')"
    r"|\b(?:CREATE|ALTER|DROP)\s+(?:(?:OR\s+REPLACE|UNIQUE|TEMP|TEMPORARY|UNLOGGED|MATERIALIZED|IF\s+EXISTS)\s+)*"
    r"(?:TABLE|VIEW|INDEX|SCHEMA|ROLE|FUNCTION|SEQUENCE|EXTENSION|POLICY|TRIGGER|TYPE|DATABASE)\b"
    r"|\b(?:GRANT|REVOKE)\s+(?!ON\b)\S[\s\S]*?\bON\b",
    re.I)
PSQL_PROGRAM = re.compile(r"^(?:.*[\\/])?psql(?:\.exe)?$", re.I)
PSQL_COMMAND = re.compile(r"(?:^|[\s;&|(\"'`=])(?:[^\s\"'`]*[\\/])?psql(?:\.exe)?\s+-", re.I)
SQL_SAMPLES_YES = (("x = f'SELECT a FROM t WHERE k = {k}'\n", "formatted SQL"), ("x = 'DELETE FROM t WHERE k = %s' % k\n", "formatted SQL"),
                   ("x = 'INSERT INTO t VALUES ({})'.format(v)\n", "formatted SQL"), ("x = 'UPDATE t SET a = ' + v\n", "formatted SQL"),
                   ("run(['docker', 'exec', c, 'psql', '-c', q])\n", "psql shell-out"), ("os.system(f'psql -d {d} -c x')\n", "psql shell-out"),
                   ("from dt import db\ndb.psql(['-c', q])\n", "psql shell-out"))
SQL_SAMPLES_NO = ("x = f'selected {n} rows'\n", "x = f'the {s} schema, which has no grant on it'\n","x = 'SELECT 1 FROM t'\n", "q = sql.SQL('SELECT {} FROM {}').format(a, b)\n",
                  "# docker exec c psql -c 'SELECT a FROM t'\n", "x = f'no psql client on {path}'\n", "x = 'SELECT %s FROM t'\nrows(x, params=[v])\n")


def _sql_literal(node):
    """The literal text of a str constant or an f-string (each interpolation read as ` _ `, a value), else None."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(v.value if isinstance(v, ast.Constant) and isinstance(v.value, str) else " _ " for v in node.values)
    return None


def _dt_db_names(tree):
    """(names bound to the dt.db package or dt.db.client, names bound to dt.db's psql function) by this file's imports."""
    mods, fns = set(), set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                if a.name in ("dt.db", "dt.db.client") and a.asname:
                    mods.add(a.asname)
        elif isinstance(n, ast.ImportFrom) and n.module in ("dt", "dt.db", "dt.db.client"):
            for a in n.names:
                bound = a.asname or a.name
                if n.module == "dt" and a.name == "db" or n.module == "dt.db" and a.name == "client":
                    mods.add(bound)
                elif n.module in ("dt.db", "dt.db.client") and a.name == "psql":
                    fns.add(bound)
    return mods, fns


def _dotted(node):
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        return ".".join([node.id] + parts[::-1])
    return None


def sql_findings(text, path="x.py"):
    """[(line, kind)] of the psql shell-outs and the SQL built by string formatting in one file's text; raises SyntaxError for Python that
    does not parse. Kinds: "psql shell-out", "formatted SQL"."""
    if pathlib.PurePosixPath(path).suffix.lower() != ".py":
        return [(i, "psql shell-out") for i, line in enumerate(text.splitlines(), 1) if PSQL_COMMAND.search(line)]
    tree = ast.parse(text)
    parent = {id(c): p for p in ast.walk(tree) for c in ast.iter_child_nodes(p)}
    docstrings = set()
    for n in ast.walk(tree):
        if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.body:
            first = n.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                docstrings.add(id(first.value))
    mods, fns = _dt_db_names(tree)
    out = []
    for n in ast.walk(tree):
        up = parent.get(id(n))
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docstrings and not isinstance(up, ast.JoinedStr):
            holder = parent.get(id(up))
            exported = isinstance(holder, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "__all__" for t in holder.targets)
            argument = isinstance(up, (ast.List, ast.Tuple)) and not exported or isinstance(up, ast.Call) and n in up.args
            if argument and PSQL_PROGRAM.match(n.value.strip()) or PSQL_COMMAND.search(n.value):
                out.append((n.lineno, "psql shell-out"))
        elif isinstance(n, ast.JoinedStr) and not isinstance(up, ast.JoinedStr):
            lit = _sql_literal(n)
            if PSQL_COMMAND.search(lit):
                out.append((n.lineno, "psql shell-out"))
            if any(isinstance(v, ast.FormattedValue) for v in n.values) and SQL_STATEMENT.search(lit):
                out.append((n.lineno, "formatted SQL"))
        elif isinstance(n, ast.Call):
            f = n.func
            if (isinstance(f, ast.Name) and f.id in fns
                    or isinstance(f, ast.Attribute) and f.attr == "psql" and _dotted(f.value) in mods | {"dt.db", "dt.db.client"}):
                out.append((n.lineno, "psql shell-out"))
            elif isinstance(f, ast.Attribute) and f.attr == "format" and SQL_STATEMENT.search(_sql_literal(f.value) or ""):
                out.append((n.lineno, "formatted SQL"))
        elif isinstance(n, ast.BinOp) and isinstance(n.op, ast.Mod) and SQL_STATEMENT.search(_sql_literal(n.left) or ""):
            out.append((n.lineno, "formatted SQL"))
        elif isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add) and not (isinstance(up, ast.BinOp) and isinstance(up.op, ast.Add)):
            operands, stack = [], [n]
            while stack:
                x = stack.pop()
                if isinstance(x, ast.BinOp) and isinstance(x.op, ast.Add):
                    stack += [x.right, x.left]
                else:
                    operands.append(x)
            lits = [_sql_literal(x) for x in operands]
            interpolated = [x for x in operands if isinstance(x, ast.JoinedStr) and any(isinstance(v, ast.FormattedValue) for v in x.values)]
            counted = any(SQL_STATEMENT.search(_sql_literal(x)) for x in interpolated)        # that f-string is the finding already
            valued = interpolated or any(v is None for v in lits)                            # a value joins the text, not only literals
            if not counted and valued and SQL_STATEMENT.search("".join(v if v is not None else " _ " for v in lits)):
                out.append((n.lineno, "formatted SQL"))
    return sorted(out)


def prove_sql_detects():
    """Raise unless sql_findings finds each kind in its samples and nothing in the samples that are not findings."""
    for src, kind in SQL_SAMPLES_YES:
        if kind not in [k for _, k in sql_findings(src)]:
            raise SystemExit(f"lint_ratchet: the database scan does not find {kind!r} in {src!r}: refusing to report a count (a blind scanner reports zero)")
    for src in SQL_SAMPLES_NO:
        if sql_findings(src):
            raise SystemExit(f"lint_ratchet: the database scan finds something in {src!r}, which is not a finding: refusing to report a count")
    if not sql_findings("psql -U x -c 'select 1'\n", "run.sh"):
        raise SystemExit("lint_ratchet: the database scan does not find a psql shell-out in a shell line: refusing to report a count")


def scan_sql(root=None, files=None, exempt=None):
    """({path: findings}, [Python files that do not parse]): only files above zero are listed."""
    prove_sql_detects()
    root = root or ROOT
    counts, unparsable = {}, []
    for path in (files if files is not None else tracked_files(root)):
        suffix = pathlib.PurePosixPath(path).suffix.lower()
        if suffix != ".py" and suffix not in SQL_SHELL_EXT or is_exempt(path, SQL_EXEMPT if exempt is None else exempt):
            continue
        try:
            text = (pathlib.Path(root) / path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        try:
            n = len(sql_findings(text, path))
        except SyntaxError:
            unparsable.append(path)
            continue
        if n:
            counts[path] = n
    return counts, sorted(unparsable)


def check_sql(counts, unparsable, baseline):
    """Failure lines: a file's findings above its baseline (a file the `sql` section does not list is at 0), or a Python file that does not parse."""
    base = baseline.get("sql", {})
    out = [f"{p}: {n} psql shell-outs and formatted SQL statements, baseline {base.get(p, 0)} ({'new file' if p not in base else 'count rose'}); "
           f"bind values with dt.db's params= and compose identifiers with psycopg.sql (#1776)" for p, n in sorted(counts.items()) if n > base.get(p, 0)]
    return out + [f"{p}: does not parse, so the database scan cannot read it" for p in unparsable]


def compare_sql_to_base(current, base):
    """Failure lines when the committed `sql` section is higher than the base branch's for any file. A base branch without the section is the
    section's introduction (Zetrach-Solution/power-grid-dt-history#1776), so there is nothing to compare."""
    if base is None or "sql" not in base:
        return []
    cur, old = current.get("sql", {}), base["sql"]
    return [f"baseline raised against {BASE_REF}: {p}: {n} database findings, baseline {old.get(p, 0)} ({'new file' if p not in old else 'count rose'})"
            for p, n in sorted(cur.items()) if n > old.get(p, 0)]


# ---- the entry-point ratchet (convergence plan, row "Entry points"; the project lead's rule of 2026-11-30): no new runnable script -------------
#
# New work goes only on the target path: production work is an Airflow task (orchestration/dags/), an entry of conf/deploy/host_tasks.yaml or a dbt
# model, not one more program a person starts by hand. A runnable entry point is a tracked Python file with an `if __name__ == "__main__":` guard,
# read as a syntax tree (either operand order; a string or a comment that names the guard is not one, nor is a test that runs another file as
# __main__); a file that does not parse is read as lines. The baseline's `entry_points` lists those of 2026-11-30, sorted. The check fails on a file
# the list does not hold, and on a listed file that is gone or has lost its guard, so the list shrinks in the pull request that retires one
# (--ratchet-down drops it); the section is held to the base branch's. Tests are judged like any other file. History is not scanned (is_history:
# any `archive` folder, where a finished one-off belongs by CLAUDE.md's discipline 7).
ENTRY_GUARD_LINE = re.compile(r"""^\s*if\s+(?:__name__\s*==\s*(['"])__main__\1|(['"])__main__\2\s*==\s*__name__)\s*:""", re.M)
ENTRY_POINT_HOME = ("production work goes into an Airflow task (orchestration/dags/), an entry of conf/deploy/host_tasks.yaml or a dbt model; "
                    "a finished one-off goes under an archive/ folder, which is not scanned")


def is_history(path):
    """True for a path inside an `archive` folder: frozen history that no check of the living tree reads."""
    return "archive" in pathlib.PurePosixPath(path).parts[:-1]


def _is_main_guard(test):
    if not (isinstance(test, ast.Compare) and len(test.ops) == 1 and isinstance(test.ops[0], ast.Eq)):
        return False
    pair = (test.left, test.comparators[0])
    return any(isinstance(a, ast.Name) and a.id == "__name__" and isinstance(b, ast.Constant) and b.value == "__main__" for a, b in (pair, pair[::-1]))


def has_main_guard(text):
    """True when a Python text carries an `if __name__ == "__main__":` guard (a text that does not parse is read as lines)."""
    if "__main__" not in text:
        return False
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return bool(ENTRY_GUARD_LINE.search(text))
    return any(isinstance(n, ast.If) and _is_main_guard(n.test) for n in ast.walk(tree))


def scan_entry_points(root=None, files=None):
    """[tracked Python files with a __main__ guard], sorted, history left out."""
    root = root or ROOT
    out = []
    for path in (files if files is not None else tracked_files(root)):
        if pathlib.PurePosixPath(path).suffix.lower() != ".py" or is_history(path):
            continue
        try:
            text = (pathlib.Path(root) / path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if has_main_guard(text):
            out.append(path)
    return sorted(out)


def new_entry_points(found, baseline):
    listed = set(baseline.get("entry_points", []))
    return [p for p in found if p not in listed]


def check_entry_points(found, baseline):
    """Failure lines: a list that is not sorted and unique, a runnable file the list does not hold (a baseline without the section holds none), or a
    listed file that is gone or has lost its guard."""
    listed, have = baseline.get("entry_points", []), set(found)
    out = [] if listed == sorted(set(listed)) else ["the baseline's entry_points is not sorted and unique: rewrite it with --ratchet-down"]
    out += [f"{p}: a new runnable entry point (an `if __name__ == \"__main__\":` guard), not in the baseline's entry_points; {ENTRY_POINT_HOME}"
            for p in new_entry_points(found, baseline)]
    return out + [f"{p}: listed in the baseline's entry_points, but it is gone or has no __main__ guard any more: delete it from the list in this "
                  f"pull request (--ratchet-down); the list only shrinks" for p in listed if p not in have]


def compare_entry_points_to_base(current, base):
    """Failure lines for an entry of the committed `entry_points` that the base branch's does not hold. A base branch without the section is the
    section's introduction, so there is nothing to compare."""
    if base is None or "entry_points" not in base:
        return []
    old = set(base["entry_points"])
    return [f"baseline raised against {BASE_REF}: new entry point {p}" for p in current.get("entry_points", []) if p not in old]


# ---- the naming ratchet (migration step A11; the project lead's enterprise naming ruling of 2026-11-25): no new person or academic name ---------
#
# No name in PGDT carries a person or an academic setting. The naming registry, the section `names` of docs/architecture/model.yaml, lists each
# retired name in use today with its target and the stage that renames it. Until that stage lands, code and documents must keep naming the real
# object, so the retired names cannot be refused outright; instead the baseline's `naming` section holds, per file, the number of matches of
# NAMING_RETIRED (in the text, plus one when the file's own path matches), and like the other sections a file's number may only fall
# (--ratchet-down) and the section is held to the base branch's. A file the section does not list is at 0, so a new file may carry none.
# Not counted:
#   NAMING_EXEMPT     records that are never rewritten (applied migrations and their rollback SQL, sha256-pinned once applied, so a change is a new
#                     migration, which names the live schema until stage 3; decision records, changelogs, incidents; docs/knowledge, the archive of
#                     what was true then), generated output, data, and this scanner and its test, which spell the names on purpose;
#                     any `archive` folder (is_history);
#   the registry      the lines of the section `names` of NAMING_REGISTRY: the one place the retired names are written down on purpose;
#   the alias map     the lines between NAMING_ALIAS_BEGIN and NAMING_ALIAS_END in NAMING_ALIASES (stage 2): the one place code maps each
#                     pgdt name to the retired name its object carries until the cut-over. Only the map's own string literals may stand
#                     there (alias_block_strays), the test holds every pair to the registry, and a begin with no end exempts nothing;
# A person's name is not counted here: it is refused outright (FORBIDDEN_NAMES, below).
# The scanner proves it detects each family before it counts (prove_naming_detects); tests/unit/test_lint_ratchet.py holds the registry and this
# pattern to each other (every retired name it marks as counted is a match, every path it keeps unchanged is exempt here).
NAMING_RETIRED = re.compile(r"lab_database|lab_data|lab-db|lab_?stack|\blab\b", re.I)
NAMING_EXT = TEXT_EXT | {".json", ".ts", ".tsx", ".jsx", ".template", ".env", ".bat", ".cmd"}
NAMING_REGISTRY = "docs/architecture/model.yaml"
NAMING_ALIASES = "dt/db/retired_names.py"
NAMING_ALIAS_BEGIN, NAMING_ALIAS_END = "# naming-aliases-begin", "# naming-aliases-end"
NAMING_EXEMPT = ["db/migrate_*.sql", "db/pub/migrate_pub_*.sql", "db/rollback/**",                 # applied migrations and their rollbacks
                 "docs/decisions/**", "docs/changelog/**", "contracts/CHANGELOG.md", "docs/incidents.md", "docs/knowledge/**",   # records
                 "output/**", "artifacts/**", "data/**",                                             # generated output, data
                 "governance/lint_ratchet.py", "tests/unit/test_lint_ratchet.py", "governance/lint_baseline.json"]   # the scanner, its test, its counts
NAMING_SAMPLES_YES = (("-d " + "lab_" + "database", 1),
                      ("lab_" + "data.substation_master", 1), ("the " + "lab" + " database", 1), ("account " + "lab" + "-db", 1),
                      ("PGDT_Start" + "Lab" + "Stack", 1), ("start_" + "lab" + "_stack.ps1", 1))
NAMING_SAMPLES_NO = ("label = 1", "the collaboration", "lab" + "el", "pgdt-db", "pgdt_db")


def registry_line_numbers(text):
    """0-based indexes of the lines of the section `names` of a model.yaml text: its key line and every line up to the next top-level key."""
    lines = text.splitlines()
    start = next((i for i, ln in enumerate(lines) if re.match(r"names:[ \t]*(?:#.*)?$", ln)), None)
    if start is None:
        return set()
    end = next((i for i in range(start + 1, len(lines)) if lines[i] and not lines[i][0].isspace() and not lines[i].startswith("#")), len(lines))
    return set(range(start, end))


def alias_block_line_numbers(text):
    """0-based indexes of the lines from NAMING_ALIAS_BEGIN to the first NAMING_ALIAS_END after it, both included; none without both."""
    lines = [ln.strip() for ln in text.splitlines()]
    start = next((i for i, ln in enumerate(lines) if ln == NAMING_ALIAS_BEGIN), None)
    end = None if start is None else next((i for i in range(start + 1, len(lines)) if lines[i] == NAMING_ALIAS_END), None)
    return set() if end is None else set(range(start, end + 1))


def alias_block_strays(text):
    """Retired names in the alias map's lines that are not the map's own string literals (its comments, say): each such line, 1-based."""
    out = []
    for i in sorted(alias_block_line_numbers(text)):
        line = re.sub(r'"[^"]*"', "", text.splitlines()[i])
        if NAMING_RETIRED.search(line):
            out.append(i + 1)
    return out


def _naming_skip(text, path):
    if path == NAMING_REGISTRY:
        return registry_line_numbers(text)
    if path == NAMING_ALIASES:
        return alias_block_line_numbers(text)
    return set()


def naming_count(text, path="x.md"):
    """Matches of NAMING_RETIRED in a file's text (outside the registry's section in NAMING_REGISTRY and the alias map in NAMING_ALIASES),
    plus one when its path matches."""
    lines = text.splitlines()
    skip = _naming_skip(text, path)
    n = sum(len(NAMING_RETIRED.findall(ln)) for i, ln in enumerate(lines) if i not in skip)
    return n + (1 if NAMING_RETIRED.search(path) else 0)


def naming_line_numbers(text, path="x.md"):
    """1-based numbers of the lines that carry a retired name (outside the registry's section and the alias map)."""
    skip = _naming_skip(text, path)
    return [i + 1 for i, ln in enumerate(text.splitlines()) if i not in skip and NAMING_RETIRED.search(ln)]


def prove_naming_detects():
    """Raise unless the pattern finds each family of retired names in its samples and nothing in the kept name and the words that only look alike."""
    for src, want in NAMING_SAMPLES_YES:
        if len(NAMING_RETIRED.findall(src)) != want:
            raise SystemExit(f"lint_ratchet: the naming scan finds {len(NAMING_RETIRED.findall(src))} retired names in {src!r}, not {want}: refusing to report a count")
    for src in NAMING_SAMPLES_NO:
        if NAMING_RETIRED.search(src):
            raise SystemExit(f"lint_ratchet: the naming scan finds a retired name in {src!r}, which is not one: refusing to report a count")


def scan_naming(root=None, files=None, exempt=None):
    """{path: retired names} for the tracked files; only files above zero are listed. A file whose type is not read still counts its own path."""
    prove_naming_detects()
    root = root or ROOT
    out = {}
    for path in (files if files is not None else tracked_files(root)):
        if is_exempt(path, NAMING_EXEMPT if exempt is None else exempt) or is_history(path):
            continue
        text = ""
        if pathlib.PurePosixPath(path).suffix.lower() in NAMING_EXT:
            try:
                text = (pathlib.Path(root) / path).read_text(encoding="utf-8", errors="replace")
            except OSError:
                text = ""
        n = naming_count(text, path)
        if n:
            out[path] = n
    return out


def check_naming(counts, baseline):
    """Failure lines: a file's retired names above its baseline (a file the `naming` section does not list is at 0)."""
    base = baseline.get("naming", {})
    return [f"{p}: {n} retired names, baseline {base.get(p, 0)} ({'new file' if p not in base else 'count rose'}); name the thing by its role or by "
            f"the target the naming registry gives it (section `names` of {NAMING_REGISTRY}), and keep a still-live physical name only where the "
            f"text must name the object" for p, n in sorted(counts.items()) if n > base.get(p, 0)]


def check_alias_map(root=None):
    """Failure lines: a retired name in the alias map's block other than the map's own string literals (a comment, say), which would hide
    text from the count. A missing file is no failure: the map leaves on the cut-over day (to-do row B6)."""
    try:
        text = (pathlib.Path(root or ROOT) / NAMING_ALIASES).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    strays = alias_block_strays(text)
    return [f"{NAMING_ALIASES}: a retired name outside the map's own strings on line(s) {', '.join(map(str, strays))}; the block between "
            f"{NAMING_ALIAS_BEGIN!r} and {NAMING_ALIAS_END!r} holds the map and nothing else"] if strays else []


# ---- forbidden names (the project lead's ruling of 2026-12-03): a person's name appears nowhere in the published tree ----------------
#
# The professor's surname is not a retired name with a stage: it leaves the tree, and --check refuses it in every tracked file, in the text
# and in the path, in any case, with no baseline and no exemption, not even this scanner, its test or the registry. The name is written
# nowhere in the tree: FORBIDDEN_NAMES holds, for each spelling, its length in characters and the sha256 of its lowercase UTF-8 text, and the
# scan hashes every run of that many characters inside a word (a run of Latin letters, or of kana and CJK ideographs), so the name is found
# inside a longer identifier too. The registry (the section `names` of docs/architecture/model.yaml, `forbidden`) holds the same pairs, and
# tests/unit/test_lint_ratchet.py holds the two equal. A host's own copy of the name lives in its host settings, never here.
#
# Applied migrations are no exception: an edit of one that changes no statement (a comment, the text of a message) lands with its line in
# db/checksum_repairs.txt, and db/apply_migrations.py --repair realigns the digest metadata.schema_migrations records, so --verify does not
# read the edit as tampering.
FORBIDDEN_NAMES = ((7, "e925f18c750f324da52c8c586d718147359121abafbf46330fb532b337aa7ca3"),
                   (2, "51a52fb060853a06649581b16db033ac31ad1e87bd6f3673dadbcc51a6a108db"),
                   (2, "b11c4c945e46a5dbde14f3b066b995f9ce10a0d50937c49a4001de10c6cbb577"))
_FORBIDDEN_WORD = re.compile("[A-Za-z]+|[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]+")


def forbidden_count(text, names=FORBIDDEN_NAMES, _memo=None):
    """How many times a forbidden name occurs in `text`: each window of a word whose length and lowercase sha256 are a pair of `names`."""
    import hashlib
    digests = {}
    for n, d in names:
        digests.setdefault(n, set()).add(d)
    memo = {} if _memo is None else _memo
    total = 0
    for word in _FORBIDDEN_WORD.findall(text):
        w = word.lower()
        hit = memo.get(w)
        if hit is None:
            hit = sum(1 for n, ds in digests.items() for i in range(len(w) - n + 1)
                      if hashlib.sha256(w[i:i + n].encode("utf-8")).hexdigest() in ds)
            memo[w] = hit
        total += hit
    return total


def forbidden_line_numbers(text, names=FORBIDDEN_NAMES):
    """1-based numbers of the lines of `text` that carry a forbidden name."""
    return [i + 1 for i, ln in enumerate(text.splitlines()) if forbidden_count(ln, names)]


def scan_forbidden(root=None, files=None, names=FORBIDDEN_NAMES):
    """{path: forbidden names in its path and text} for every tracked file; only files above zero are listed. Every file is read, whatever its
    type, as UTF-8 with errors replaced."""
    root = root or ROOT
    memo, out = {}, {}
    for path in (files if files is not None else tracked_files(root)):
        try:
            text = (pathlib.Path(root) / path).read_bytes().decode("utf-8", errors="replace")
        except OSError:
            text = ""
        n = forbidden_count(path, names, memo) + forbidden_count(text, names, memo)
        if n:
            out[path] = n
    return out


def check_forbidden(counts):
    """Failure lines: each file that carries a forbidden name."""
    return [f"{p}: {n} occurrence(s) of a forbidden name (FORBIDDEN_NAMES): a person's name does not enter the tree; name the thing by its role, "
            f"and take a physical name a host still carries from its host settings (conf/deploy/host.env.template)" for p, n in sorted(counts.items())]


def prove_forbidden_detects():
    """Raise unless the scan finds a name inside identifiers, in any case and in either script, by digests of stand-in words (the real name is
    not written down to test with)."""
    import hashlib
    probe = ((5, hashlib.sha256(b"qzxwv").hexdigest()), (2, hashlib.sha256((chr(0x6c34) + chr(0x6728)).encode("utf-8")).hexdigest()))
    samples = (("DT_DB_CONTAINER=qzxwv_db", 1), ("QzxwvLabDatabase_Backup", 1), ("the " + chr(0x6c34) + chr(0x6728) + chr(0x7814), 1),
               ("q z x w v", 0), ("qzxw", 0), ("aqzxwvqzxwv", 2))
    for src, want in samples:
        if forbidden_count(src, probe) != want:
            raise SystemExit(f"lint_ratchet: the forbidden-name scan finds {forbidden_count(src, probe)} in {src!r}, not {want}: refusing to report")


# ---- forbidden addresses (the public repository, 2026-12-03): no address of our own hosts' networks is written in the tree ---------------
#
# The members' site address and its IIS network range are host settings (PGDT_MEMBERS_SITE_ADDRESS, PGDT_MEMBERS_SITE_RANGE in
# conf/deploy/host.env.template), never literals. FORBIDDEN_NAMES cannot hold them: its windows are runs of letters, and an address is
# digits and dots. So a sibling with the same shape and no baseline: FORBIDDEN_NETWORKS holds, for each network, its prefix length and the
# sha256 of its CIDR text (`a.b.c.d/n`, the network address in its plain form); the scan takes every dotted-quad IPv4 literal in every
# tracked file and path, with or without a /prefix, and counts it when its network at that prefix length is one of the pairs. A /16 pair
# therefore refuses the range itself, the site's address and every other host of that network. Digests only: the network is written
# nowhere in the tree, not even in this scanner or its test.
FORBIDDEN_NETWORKS = ((16, "4cf385f22157bb66c373ee6634ae5895221a276d6458bf1ffcf0c1c249371118"),)
_IPV4_LITERAL = re.compile(r"(?<![0-9.])(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})(?![0-9])")


def forbidden_address_count(text, networks=FORBIDDEN_NETWORKS):
    """How many IPv4 literals in `text` lie in a forbidden network: their network at a pair's prefix length hashes to that pair's digest."""
    import hashlib
    count = 0
    for m in _IPV4_LITERAL.finditer(text):
        octets = [int(g) for g in m.groups()]
        if any(o > 255 for o in octets):
            continue
        value = (octets[0] << 24) | (octets[1] << 16) | (octets[2] << 8) | octets[3]
        for prefix, digest in networks:
            net = value & ((0xFFFFFFFF << (32 - prefix)) & 0xFFFFFFFF)
            cidr = ".".join(str((net >> s) & 255) for s in (24, 16, 8, 0)) + f"/{prefix}"
            if hashlib.sha256(cidr.encode("ascii")).hexdigest() == digest:
                count += 1
                break
    return count


def forbidden_address_line_numbers(text, networks=FORBIDDEN_NETWORKS):
    """1-based numbers of the lines of `text` that carry a forbidden address."""
    return [i + 1 for i, ln in enumerate(text.splitlines()) if forbidden_address_count(ln, networks)]


def scan_forbidden_addresses(root=None, files=None, networks=FORBIDDEN_NETWORKS):
    """{path: forbidden addresses in its path and text} for every tracked file; only files above zero are listed. Every file is read, whatever
    its type, as UTF-8 with errors replaced; a file with no digit-dot-digit run is skipped without decoding."""
    root = root or ROOT
    out = {}
    quick = re.compile(rb"\d\.\d")
    for path in (files if files is not None else tracked_files(root)):
        try:
            raw = (pathlib.Path(root) / path).read_bytes()
        except OSError:
            raw = b""
        n = forbidden_address_count(path, networks)
        if quick.search(raw):
            n += forbidden_address_count(raw.decode("utf-8", errors="replace"), networks)
        if n:
            out[path] = n
    return out


def check_forbidden_addresses(counts):
    """Failure lines: each file that carries an address of a forbidden network."""
    return [f"{p}: {n} address(es) of a forbidden network (FORBIDDEN_NETWORKS): an address of our own hosts does not enter the tree; name it by "
            f"its role and read it from its host setting (conf/deploy/host.env.template)" for p, n in sorted(counts.items())]


def prove_forbidden_addresses_detect():
    """Raise unless the scan finds an address of a network, its range and an address inside a URL, by the digest of a documentation network
    (RFC 5737) standing in for the real one, and passes addresses outside it and version numbers."""
    import hashlib
    probe = ((24, hashlib.sha256(b"192.0.2.0/24").hexdigest()),)
    samples = (("https://192.0.2.53:8443/x", 1), ("allow 192.0.2.0/24", 1), ("192.0.2.1 and 192.0.2.254", 2), ("192.0.3.1", 0),
               ("1.192.0.2.53", 0), ("192.0.2.300", 0), ("v192.0.2", 0))
    for src, want in samples:
        if forbidden_address_count(src, probe) != want:
            raise SystemExit(f"lint_ratchet: the forbidden-address scan finds {forbidden_address_count(src, probe)} in {src!r}, not {want}: "
                             "refusing to report")


def compare_naming_to_base(current, base):
    """Failure lines when the committed `naming` section is higher than the base branch's for any file. A base branch without the section is the
    section's introduction, so there is nothing to compare."""
    if base is None or "naming" not in base:
        return []
    cur, old = current.get("naming", {}), base["naming"]
    return [f"baseline raised against {BASE_REF}: {p}: {n} retired names, baseline {old.get(p, 0)} ({'new file' if p not in old else 'count rose'})"
            for p, n in sorted(cur.items()) if n > old.get(p, 0)]


# ---- relative Markdown links (architecture review, action 7): a link to a file that moved or was removed fails here, not in a reader's browser

LINK_INLINE = re.compile(r"!?\[(?:[^\[\]]|\[[^\]]*\])*\]\(\s*(<[^>]*>|[^)\s]+)(?:\s+[\"'(][^)]*)?\)")
LINK_REF = re.compile(r"^ {0,3}\[(?!\^)[^\]]+\]:\s*(<[^>]*>|\S+)")       # a reference definition; `[^1]: ...` is a footnote, not a link
LINK_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
CODE_SPAN = re.compile(r"(`+).*?\1")


def markdown_links(text):
    """[(1-based line, target)] for the links of a Markdown text, outside fenced code blocks and code spans."""
    out, fence = [], None
    for n, line in enumerate(text.splitlines(), 1):
        m = FENCE.match(line)
        if m:
            run = m.group(1)
            if fence is None:
                fence = run
            elif run[0] == fence[0] and len(run) >= len(fence) and not line.strip()[len(run):].strip():
                fence = None                                                # only a bare fence at least as long as the opening one closes it
            continue
        if fence is not None:
            continue
        bare = CODE_SPAN.sub("", line)
        out += [(n, x.group(1)) for x in LINK_INLINE.finditer(bare)] + [(n, x.group(1)) for x in LINK_REF.finditer(bare)]
    return out


def link_path(source, target):
    """The repository path a link in `source` points at, or None when it is not a relative link (a scheme, a bare anchor, empty)."""
    target = target.strip().strip("<>")
    if not target or target.startswith("#") or LINK_SCHEME.match(target):
        return None
    path = urllib.parse.unquote(target.split("#", 1)[0].split("?", 1)[0])
    if not path:
        return None
    if path.startswith("/"):
        return posixpath.normpath(path.strip("/")) if path.strip("/") else "."
    return posixpath.normpath(posixpath.join(posixpath.dirname(source), path))


def link_checked(path):
    """True for a Markdown file whose links are checked: not inside an `archive` folder."""
    return path.endswith(".md") and not is_history(path)


def dead_links(root=None, files=None):
    """['path:line: target (-> resolved): ...'] for every relative link in a checked Markdown file that names no tracked file or folder."""
    root = root or ROOT
    files = files if files is not None else tracked_files(root)
    known = {".", *files}
    for f in files:
        parts = f.split("/")
        known.update("/".join(parts[:i]) for i in range(1, len(parts)))
    out = []
    for f in files:
        if not link_checked(f):
            continue
        try:
            text = (pathlib.Path(root) / f).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for n, target in markdown_links(text):
            path = link_path(f, target)
            if path is not None and path.rstrip("/") not in known:
                out.append(f"{f}:{n}: {target} (-> {path}): not a tracked file or folder")
    return out


def _rises(path, n, m, base_cjk, base_marks):
    b, bm = base_cjk.get(path, 0), base_marks.get(path, 0)
    if n > b:
        return f"{path}: {n} disallowed CJK characters, baseline {b} ({'new file' if path not in base_cjk else 'count rose'})"
    if n + m > b + bm:
        return f"{path}: {n} disallowed + {m} marked characters, baseline {b} + {bm} (marked characters rose beyond what was converted)"
    return ""


def check_absolute(baseline):
    """Failure lines when the baseline's `cjk` section lists any file. The language rule is absolute (the project lead's ruling before the
    repository is published): no tracked text file carries an unmarked CJK character, so the section is empty and check() holds every file to
    zero. A pull request cannot buy room for one by writing a count into it."""
    return [f"the baseline's cjk section lists {p} ({n}): the language rule is absolute, no unmarked CJK character in any tracked file; compose "
            f"the text in English, or mark an allowed one (`cjk-ok: <class>`, {', '.join(CLASSES)}), and leave the section empty"
            for p, n in sorted(baseline.get("cjk", {}).items())]


def check(counts, marks, names, baseline):
    """List of failure lines: a count above its baseline (unknown file = 0), marked lines that rose beyond what was converted, or a versioned or
    state-named file not in the baseline's names."""
    out = []
    for path in sorted(set(counts) | set(marks)):
        why = _rises(path, counts.get(path, 0), marks.get(path, 0), baseline["cjk"], baseline["markers"])
        if why:
            out.append(why)
    for path in names:
        if path not in baseline["names"]:
            out.append(f"{path}: {name_problem(path)} (decision 0026: versions live in tags and changelogs, never in names)")
    return out


def compare_to_base(current, base, base_ext=None):
    """Failure lines when the committed baseline is higher than the base branch's: any file's disallowed count, any file's disallowed + marked
    total, a new file, or a name the base did not list. `base` is None only when the base branch has no baseline yet (this file's own introduction).
    `base_ext`, the TEXT_EXT of the base branch's scanner (base_text_ext), when given: a file of a type that scanner did not read is that type's
    introduction, whose marked characters were in the tree before and are recorded, not raised. Widening TEXT_EXT is a change to this file
    and shows in review; check_absolute() still holds such a file's disallowed count to zero."""
    if base is None:
        return []
    out = []
    cur_m, base_m = current.get("markers", {}), base.get("markers", {})
    if base.get("unit") != current.get("unit") and not (base.get("unit") is None and current.get("unit") == "characters"):
        # Only the one-time change of unit (a baseline in lines, which records no unit, to characters) skips the counts; any other mismatch fails.
        return [f"baseline raised against {BASE_REF}: the unit changed from {base.get('unit')} to {current.get('unit')}, which only the one-time conversion to characters may do"]
    if base.get("unit") != current.get("unit"):
        # The one-time change of unit (lines to characters): counts cannot be compared across units, so only the set of files and names is held to the base.
        known = set(base["cjk"]) | set(base_m)
        out = [f"baseline raised against {BASE_REF}: new file {p} (unit changed)" for p in sorted((set(current["cjk"]) | set(cur_m)) - known)]
        return out + [f"baseline raised against {BASE_REF}: new name {p}" for p in current["names"] if p not in base["names"]]
    for path in sorted(set(current["cjk"]) | set(cur_m)):
        if base_ext is not None and pathlib.PurePosixPath(path).suffix.lower() not in base_ext:
            continue
        why = _rises(path, current["cjk"].get(path, 0), cur_m.get(path, 0), base["cjk"], base_m)
        if why:
            out.append("baseline raised against " + BASE_REF + ": " + why)
    out += [f"baseline raised against {BASE_REF}: new name {p}" for p in current["names"] if p not in base["names"]]
    return out


def base_baseline(ref=None, root=None):
    """The baseline as committed on the base branch, or None when that branch has no baseline file. Raises SystemExit when the ref itself is not
    readable (a shallow clone), because a comparison that cannot run must not pass."""
    ref, root = ref or BASE_REF, root or ROOT
    if subprocess.run(["git", "-C", str(root), "rev-parse", "--verify", "-q", ref + "^{commit}"], capture_output=True).returncode != 0:
        raise SystemExit(f"lint_ratchet: cannot read {ref} (shallow clone? fetch it): refusing to skip the comparison with the base branch")
    p = subprocess.run(["git", "-C", str(root), "show", f"{ref}:governance/lint_baseline.json"], capture_output=True)
    if p.returncode != 0:
        has_scanner = subprocess.run(["git", "-C", str(root), "cat-file", "-e", f"{ref}:governance/lint_ratchet.py"], capture_output=True).returncode == 0
        if has_scanner:                       # the scanner is on the base branch but its baseline is not there: moved or deleted, so never a pass
            raise SystemExit(f"lint_ratchet: {ref} has governance/lint_ratchet.py but no governance/lint_baseline.json: refusing to skip the comparison")
        return None                           # neither is on the base branch yet: this pull request is the introduction
    data = json.loads(p.stdout.decode("utf-8"))
    data.setdefault("markers", {})
    return data


def base_text_ext(ref=None, root=None):
    """The TEXT_EXT of the base branch's scanner, read from its source as a literal (never imported, never run); None when the base branch
    has no scanner or its TEXT_EXT is not a plain set literal, so compare_to_base then compares every file."""
    ref, root = ref or BASE_REF, root or ROOT
    p = subprocess.run(["git", "-C", str(root), "show", f"{ref}:governance/lint_ratchet.py"], capture_output=True)
    if p.returncode != 0:
        return None
    try:
        tree = ast.parse(p.stdout.decode("utf-8"))
    except SyntaxError:
        return None
    for n in tree.body:
        if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "TEXT_EXT" for t in n.targets):
            try:
                value = ast.literal_eval(n.value)
            except ValueError:
                return None
            return set(value) if isinstance(value, set) else None
    return None


def lowered(counts, marks, names, baseline, sql_counts=None, entry_points=None, naming_counts=None):
    """The baseline with every count set to min(old, now), dropped when zero. A marked count follows its file but never lets disallowed + marked
    exceed the old total. Names that no longer exist are dropped. With `sql_counts`, the `sql` section is lowered the same way; with `entry_points`,
    the listed files that no longer carry a guard leave that section; with `naming_counts`, the `naming` section is lowered like `sql`. Never raises
    a count and never adds an entry."""
    cjk, markers = {}, {}
    for path in set(baseline["cjk"]) | set(baseline["markers"]):
        b, bm = baseline["cjk"].get(path, 0), baseline["markers"].get(path, 0)
        n = min(b, counts.get(path, 0))
        m = min(marks.get(path, 0), b + bm - n)
        if n > 0:
            cjk[path] = n
        if m > 0:
            markers[path] = m
    new = dict(baseline)
    new["cjk"], new["markers"] = cjk, markers
    new["names"] = sorted(p for p in baseline["names"] if p in names)
    if sql_counts is not None and "sql" in baseline:
        new["sql"] = {p: min(b, sql_counts.get(p, 0)) for p, b in baseline["sql"].items() if min(b, sql_counts.get(p, 0)) > 0}
    if entry_points is not None and "entry_points" in baseline:
        new["entry_points"] = sorted(set(baseline["entry_points"]) & set(entry_points))
    if naming_counts is not None and "naming" in baseline:
        new["naming"] = {p: min(b, naming_counts.get(p, 0)) for p, b in baseline["naming"].items() if min(b, naming_counts.get(p, 0)) > 0}
    new.pop("exempt", None)
    return new


def owners(paths):
    sys.path.insert(0, str(ROOT / "governance"))
    import policy
    pol = policy.load()
    tracked = policy.tracked_paths()
    out = {}
    for p in paths:
        r = policy.resolve(p, pol, tracked)
        out[p] = r["owner"] if r else "(no owner)"
    return out


def report(counts, names, marks=None, sql_counts=None, entry_points=None, naming_counts=None):
    marks = marks or {}
    own = owners(list(counts))
    by_owner = {}
    for p, n in counts.items():
        by_owner.setdefault(own[p], []).append((n, p))
    lines = ["# Language ratchet report", "",
             f"{sum(counts.values())} disallowed CJK characters in {len(counts)} files; {sum(marks.values())} marked characters in {len(marks)} files; "
             f"{len(names)} versioned or state-named files.", "", "| owner | characters | files |", "|---|---:|---:|"]
    for o, items in sorted(by_owner.items(), key=lambda kv: -sum(n for n, _ in kv[1])):
        lines.append(f"| {o} | {sum(n for n, _ in items)} | {len(items)} |")
    lines += ["", "## Largest files per owner", ""]
    for o, items in sorted(by_owner.items(), key=lambda kv: -sum(n for n, _ in kv[1])):
        lines.append(f"### {o}")
        lines += [f"- {n} {p}" for n, p in sorted(items, reverse=True)[:8]]
        lines.append("")
    if names:
        lines += ["## Versioned or state-named files (baseline)", ""] + [f"- {p}: {name_problem(p)}" for p in names]
    if sql_counts:
        tops = {}
        for p, n in sql_counts.items():
            top = "/".join(p.split("/")[:2]) if p.count("/") > 1 else p.split("/")[0]
            tops[top] = tops.get(top, 0) + n
        lines += ["", "## Database ratchet (#1776): psql shell-outs and formatted SQL", "",
                  f"{sum(sql_counts.values())} findings in {len(sql_counts)} files.", "", "| folder | findings |", "|---|---:|"]
        lines += [f"| {t} | {n} |" for t, n in sorted(tops.items(), key=lambda kv: (-kv[1], kv[0]))]
    if entry_points is not None:
        lines += ["", "## Entry-point ratchet: runnable files outside Airflow, host_tasks.yaml and dbt", "", f"{len(entry_points)} files."]
    if naming_counts:
        tops = {}
        for p, n in naming_counts.items():
            top = "/".join(p.split("/")[:2]) if p.count("/") > 1 else p.split("/")[0]
            tops[top] = tops.get(top, 0) + n
        lines += ["", f"## Naming ratchet: retired names (the registry is the section `names` of {NAMING_REGISTRY})", "",
                  f"{sum(naming_counts.values())} retired names in {len(naming_counts)} files.", "", "| folder | names |", "|---|---:|"]
        lines += [f"| {t} | {n} |" for t, n in sorted(tops.items(), key=lambda kv: (-kv[1], kv[0]))]
    return "\n".join(lines) + "\n"


def _write(path, data):
    pathlib.Path(path).write_text(json.dumps(data, indent=1, ensure_ascii=True, sort_keys=True) + "\n", encoding="utf-8", newline="\n")


def convert_to_characters(base):
    """The one-time change of unit. Refuses unless the tree obeys the old line baseline (so the new baseline can only be the tree's own character
    counts, never a hidden raise), and adds nothing else: no file the line baseline does not list, and only names it already listed."""
    if base.get("unit") == "characters":
        print("refused: the baseline already counts characters", file=sys.stderr)
        return 2
    prove_detects()
    old_lines, old_marks = {}, {}
    for path in tracked_files():
        if pathlib.PurePosixPath(path).suffix.lower() not in TEXT_EXT or is_exempt(path):
            continue
        try:
            bad, marked = classify_lines((ROOT / path).read_text(encoding="utf-8", errors="replace"), path)
        except OSError:
            continue
        if bad:
            old_lines[path] = len(bad)
        if marked:
            old_marks[path] = len(marked)
    names = sorted(p for p in tracked_files() if name_problem(p))
    old = {"cjk": base["cjk"], "markers": base["markers"], "names": base["names"]}
    if check(old_lines, old_marks, names, old):
        print("refused: the tree is above its line baseline; fix that first", file=sys.stderr)
        return 1
    counts, marks, names = scan()
    new = {"_doc": base.get("_doc", ""), "unit": "characters", "cjk": counts, "markers": marks, "names": [p for p in names if p in base["names"]]}
    if set(counts) - set(base["cjk"]) or set(marks) - set(base["markers"]) - set(base["cjk"]):
        print("refused: a file would enter the baseline that the line baseline does not list", file=sys.stderr)
        return 1
    _write(BASELINE, new)
    print(f"baseline converted: {sum(counts.values())} characters in {len(counts)} files (was {sum(base['cjk'].values())} lines in {len(base['cjk'])} files)")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    for f in ("check", "report", "ratchet-down", "write-baseline", "convert-to-characters", "write-sql-baseline", "write-entry-points-baseline",
              "write-naming-baseline"):
        g.add_argument("--" + f, action="store_true")
    a = ap.parse_args(argv)
    base = load_baseline(BASELINE)
    if a.write_baseline:
        if base is not None:
            print("refused: a baseline exists; use --ratchet-down", file=sys.stderr)
            return 2
        counts, marks, names = scan()
        sql_counts, unparsable = scan_sql()
        if unparsable:
            print(f"refused: these files do not parse, so the database scan cannot read them: {unparsable}", file=sys.stderr)
            return 1
        entry_points = scan_entry_points()
        naming_counts = scan_naming()
        _write(BASELINE, {"_doc": "Written by governance/lint_ratchet.py. Counts are CJK characters and may only fall (--ratchet-down); the exempt list is code (EXEMPT).",
                          "unit": "characters", "cjk": counts, "markers": marks, "names": names, "sql": sql_counts, "entry_points": entry_points,
                          "naming": naming_counts})
        print(f"baseline written: {sum(counts.values())} characters in {len(counts)} files; {sum(marks.values())} marked; {len(names)} names; "
              f"{sum(sql_counts.values())} database findings in {len(sql_counts)} files; {len(entry_points)} entry points; "
              f"{sum(naming_counts.values())} retired names in {len(naming_counts)} files")
        return 0
    if base is None:
        print("no baseline: run --write-baseline once", file=sys.stderr)
        return 2
    if a.convert_to_characters:
        return convert_to_characters(base)
    if a.write_sql_baseline:
        if "sql" in base:
            print("refused: the baseline has its sql section; use --ratchet-down", file=sys.stderr)
            return 2
        sql_counts, unparsable = scan_sql()
        if unparsable:
            print(f"refused: these files do not parse, so the database scan cannot read them: {unparsable}", file=sys.stderr)
            return 1
        _write(BASELINE, {**base, "sql": sql_counts})
        print(f"sql section written: {sum(sql_counts.values())} database findings in {len(sql_counts)} files")
        return 0
    if a.write_entry_points_baseline:
        if "entry_points" in base:
            print("refused: the baseline has its entry_points section; use --ratchet-down", file=sys.stderr)
            return 2
        entry_points = scan_entry_points()
        _write(BASELINE, {**base, "entry_points": entry_points})
        print(f"entry_points section written: {len(entry_points)} files")
        return 0
    if a.write_naming_baseline:
        if "naming" in base:
            print("refused: the baseline has its naming section; use --ratchet-down", file=sys.stderr)
            return 2
        naming_counts = scan_naming()
        _write(BASELINE, {**base, "naming": naming_counts})
        print(f"naming section written: {sum(naming_counts.values())} retired names in {len(naming_counts)} files")
        return 0
    if base.get("unit") != "characters":
        print("the baseline counts lines, not characters: run --convert-to-characters once, in the pull request that changes the unit", file=sys.stderr)
        return 2
    counts, marks, names = scan()
    sql_counts, unparsable = scan_sql()
    entry_points = scan_entry_points()
    naming_counts = scan_naming()
    if a.report:
        print(report(counts, names, marks, sql_counts, entry_points, naming_counts))
        return 0
    if a.ratchet_down:
        if (check_absolute(base) or check(counts, marks, names, base) or check_sql(sql_counts, unparsable, base) or new_entry_points(entry_points, base)
                or check_naming(naming_counts, base)):
            print("refused: the tree is above its baseline; fix that first", file=sys.stderr)
            return 1
        new = lowered(counts, marks, names, base, sql_counts, entry_points, naming_counts)
        _write(BASELINE, new)
        print(f"baseline lowered to {sum(new['cjk'].values())} characters in {len(new['cjk'])} files"
              + (f"; {sum(new['sql'].values())} database findings in {len(new['sql'])} files" if "sql" in new else "")
              + (f"; {len(new['entry_points'])} entry points" if "entry_points" in new else "")
              + (f"; {sum(new['naming'].values())} retired names in {len(new['naming'])} files" if "naming" in new else ""))
        return 0
    bad = check_absolute(base) + check(counts, marks, names, base)
    for line in bad:
        print(line)
        path = line.split(":", 1)[0]
        if path in counts:                                           # name the lines, not only the file
            try:
                nums = disallowed_line_numbers((ROOT / path).read_text(encoding="utf-8", errors="replace"), path)
            except OSError:
                nums = []
            print("    lines: " + ", ".join(map(str, nums[:20])) + (" ..." if len(nums) > 20 else ""))
    sql_bad = check_sql(sql_counts, unparsable, base)
    for line in sql_bad:
        print(line)
        path = line.split(":", 1)[0]
        if path in sql_counts:                                       # name the lines, not only the file
            found = sql_findings((ROOT / path).read_text(encoding="utf-8", errors="replace"), path)
            print("    lines: " + ", ".join(f"{n} ({k})" for n, k in found[:20]) + (" ..." if len(found) > 20 else ""))
    print(f"language ratchet: {sum(counts.values())} characters in {len(counts)} files (baseline {sum(base['cjk'].values())}); "
          f"{sum(marks.values())} marked; {len(bad)} failure(s)")
    print(f"database ratchet: {sum(sql_counts.values())} psql shell-outs and formatted SQL statements in {len(sql_counts)} files "
          f"(baseline {sum(base.get('sql', {}).values())}); {len(sql_bad)} failure(s)")
    entry_bad = check_entry_points(entry_points, base)
    for line in entry_bad:
        print(line)
    print(f"entry-point ratchet: {len(entry_points)} runnable files (baseline {len(base.get('entry_points', []))}); {len(entry_bad)} failure(s)")
    naming_bad = check_naming(naming_counts, base)
    for line in naming_bad:
        print(line)
        path = line.split(":", 1)[0]
        try:
            nums = naming_line_numbers((ROOT / path).read_text(encoding="utf-8", errors="replace"), path)
        except OSError:
            nums = []
        print("    lines: " + ", ".join(map(str, nums[:20])) + (" ..." if len(nums) > 20 else ""))
    alias_bad = check_alias_map()
    for line in alias_bad:
        print(line)
    print(f"naming ratchet: {sum(naming_counts.values())} retired names in {len(naming_counts)} files "
          f"(baseline {sum(base.get('naming', {}).values())}); {len(naming_bad) + len(alias_bad)} failure(s)")
    prove_forbidden_detects()
    forbidden_counts = scan_forbidden()
    forbidden_bad = check_forbidden(forbidden_counts)
    for line in forbidden_bad:
        print(line)
        path = line.split(":", 1)[0]
        if path in forbidden_counts:
            try:
                nums = forbidden_line_numbers((ROOT / path).read_bytes().decode("utf-8", errors="replace"))
            except OSError:
                nums = []
            print("    lines: " + ", ".join(map(str, nums[:20])) + (" ..." if len(nums) > 20 else ""))
    print(f"forbidden names: {sum(forbidden_counts.values())} in {len(forbidden_counts)} files; "
          f"{len(forbidden_bad)} failure(s)")
    prove_forbidden_addresses_detect()
    address_counts = scan_forbidden_addresses()
    address_bad = check_forbidden_addresses(address_counts)
    for line in address_bad:
        print(line)
        path = line.split(":", 1)[0]
        if path in address_counts:
            try:
                nums = forbidden_address_line_numbers((ROOT / path).read_bytes().decode("utf-8", errors="replace"))
            except OSError:
                nums = []
            print("    lines: " + ", ".join(map(str, nums[:20])) + (" ..." if len(nums) > 20 else ""))
    print(f"forbidden addresses: {sum(address_counts.values())} in {len(address_counts)} files; {len(address_bad)} failure(s)")
    return 1 if bad or sql_bad or entry_bad or naming_bad or alias_bad or forbidden_bad or address_bad else 0


if __name__ == "__main__":
    sys.exit(main())
