"""The one reader of the product manager's copy files (docs/product/copy/*.md), issue 782.

Every copy file has the same shape:

    | Key | EN |
    |---|---|
    | Row name | English text |

    JA UI copy (any words may follow on the line):

    ```text
    | Row name | Japanese text |
    ```

- An English table is one whose header is exactly `| Key | EN |`. A file may hold several, each with its own rows. Tables with any other header (a data table, a status
  table, a history) are not copy and are skipped.
- A Japanese block is the ```text fence that follows a line beginning "JA UI copy". Each line of it is a table row `| Key | JA |`, split on " | ".
- The key is the first cell and the text the second. A key may hold commas, colons and dots; neither cell may hold a pipe.
- A key is unique within a file, in each language. A duplicate stops the read, so the later row cannot silently replace the earlier.
- A key is at most KEY_MAX (80) characters. A longer first cell is prose, not a row name, and stops the read, naming every such key. The page's served strings
  (web/scripts/strings-from-docs.mjs) are read through this reader too, so no reader keeps or drops a row by its length on a rule of its own.
- Placeholders ({kn:path}, {name}, {shown} ...) are left as they are; each page fills its own.
- A key present in one language only is not an error here: `Copy.en_only` and `Copy.ja_only` list them, and each page's own required rows decide whether one is missing.

The row names are the keys; nothing in the files is renamed to be read. `Copy.nested()` is the API's shape: {"en": {key: text}, "ja": {key: text}}.
"""

import pathlib
import re
import subprocess

HEADER_EN = re.compile(r"^\|\s*Key\s*\|\s*EN\s*\|\s*$")
SEPARATOR = re.compile(r"^\|\s*:?-+:?\s*\|\s*:?-+:?\s*\|\s*$")
SEPARATOR_ANY = re.compile(r"^\|(\s*:?-+:?\s*\|)+\s*$")
ROW = re.compile(r"^\|\s*([^|]+?)\s*\|\s*([^|]*?)\s*\|\s*$")
JA_MARK = re.compile(r"^JA UI copy\b")
FENCE = re.compile(r"^```text\s*$")
CLOSE = re.compile(r"^```\s*$")
KEY_MAX = 80  # the longest key, in characters: the one declaration of the limit


class CopyError(SystemExit):
    pass


def _stop(msg):
    raise CopyError(f"stop: {msg}")


class Copy:
    """The rows of one copy file: `en` and `ja` are {key: text} in file order."""

    def __init__(self, en, ja, source=""):
        self.en, self.ja, self.source = en, ja, source

    @property
    def en_only(self):
        return [k for k in self.en if k not in self.ja]

    @property
    def ja_only(self):
        return [k for k in self.ja if k not in self.en]

    def nested(self):
        return {"en": dict(self.en), "ja": dict(self.ja)}

    def get(self, lang):
        return self.en if lang == "en" else self.ja

    def need(self, keys, what="the page"):
        """Stops, naming every missing row and its language, when a row the page needs is absent or empty."""
        missing = [
            f"{k} ({lang})" for lang in ("en", "ja") for k in keys if not self.get(lang).get(k)
        ]
        if missing:
            _stop(
                f"the copy file {self.source or ''} lacks {missing}; {what} has no wording of its own"
            )


def _add(into, key, text, where, lang, too_long):
    if key in into:
        _stop(
            f"{where}: the {lang} key {key!r} is in the file twice; keys are unique within a file"
        )
    if len(key) > KEY_MAX:
        too_long.append(f"{where}: the {lang} key {key!r} ({len(key)} characters)")
    into[key] = text


def _cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _header_like(line):
    """A table header that names the copy columns (first cell Key, or second cell EN) without being exactly `| Key | EN |`: a typo, a different case or an extra column."""
    if not line.lstrip().startswith("|"):
        return False
    cells = _cells(line)
    return len(cells) >= 2 and (cells[0].lower() == "key" or cells[1].lower() == "en")


def parse(text, source=""):
    """Copy from the text of one file (CRLF or LF). It stops, rather than skips, whatever looks like copy but is not exact: a header or JA marker with a typo or another case,
    an extra column, an indented row after an English table, a JA marker not followed by a ```text fence, rows inside that fence that are not `| key | text |`, and keys
    longer than KEY_MAX (every one of them named in one stop)."""
    lines = text.replace("\r\n", "\n").split("\n")
    en, ja = {}, {}
    too_long = []
    where = source or "the copy file"
    i = 0
    in_fence = False
    while i < len(lines):
        line = lines[i]
        at = f"{where}, line {i + 1}"
        if line.startswith("```"):
            in_fence = not in_fence
            i += 1
            continue
        if in_fence:
            i += 1
            continue
        if HEADER_EN.match(line):
            i += 1
            if i < len(lines) and SEPARATOR.match(lines[i]):
                i += 1
            while i < len(lines) and lines[i].startswith("|"):
                m = ROW.match(lines[i])
                if not m:
                    _stop(
                        f"{where}, line {i + 1}: an English row must be `| key | text |` with no pipe inside a cell: {lines[i][:80]!r}"
                    )
                _add(en, m.group(1), m.group(2), f"{where}, line {i + 1}", "English", too_long)
                i += 1
            if i < len(lines) and re.match(r"^\s+\|", lines[i]):
                _stop(
                    f"{where}, line {i + 1}: an indented row after an English table: {lines[i][:80]!r}"
                )
            continue
        if _header_like(line):
            _stop(f"{at}: a table header that is not exactly `| Key | EN |`: {line[:80]!r}")
        if line.startswith("|"):
            nxt = lines[i + 1] if i + 1 < len(lines) else ""
            if not SEPARATOR_ANY.match(nxt):
                _stop(
                    f"{at}: a table row outside any table (a blank line inside a table ends it); a table starts with its header and a separator row: {line[:80]!r}"
                )
            i += 2
            while i < len(lines) and lines[i].startswith(
                "|"
            ):  # a table that is not copy (a data table, a status table, a history): skipped whole
                i += 1
            continue
        if re.match(r"(?i)^\s*ja ui copy", line) and not JA_MARK.match(line):
            _stop(
                f"{at}: the Japanese marker must begin the line, exactly `JA UI copy`: {line[:80]!r}"
            )
        if JA_MARK.match(line):
            j = i + 1
            while j < len(lines) and not lines[j].strip():
                j += 1
            if j >= len(lines) or not FENCE.match(lines[j]):
                found = lines[j][:60] if j < len(lines) else "the end of the file"
                _stop(
                    f"{at}: a `JA UI copy` line must be followed (after blank lines only) by a ```text fence, not {found!r}"
                )
            j += 1
            while j < len(lines) and not CLOSE.match(lines[j]):
                if lines[j].strip():
                    m = ROW.match(lines[j])
                    if not m:
                        _stop(
                            f"{where}, line {j + 1}: a Japanese row must be `| key | text |` with no pipe inside a cell: {lines[j][:80]!r}"
                        )
                    _add(ja, m.group(1), m.group(2), f"{where}, line {j + 1}", "Japanese", too_long)
                j += 1
            if j >= len(lines):
                _stop(f"{at}: the Japanese block is never closed")
            i = j + 1
            continue
        i += 1
    if too_long:
        _stop(
            f"a key is at most {KEY_MAX} characters (dt/publish/product_text.py KEY_MAX); over it: "
            + "; ".join(too_long)
        )
    return Copy(en, ja, source)


def load(path):
    import pathlib

    p = pathlib.Path(path)
    return parse(p.read_text(encoding="utf-8"), p.name)


DATA_FILES = (
    "register-sources",
)  # data tables, not copy rows: read by register_sources.py, not by this reader


def all_copy(copy_dir):
    """{file stem: Copy} for every copy file in the folder except the data tables, in name order."""
    import pathlib

    return {
        p.stem: load(p)
        for p in sorted(pathlib.Path(copy_dir).glob("*.md"))
        if p.stem not in DATA_FILES
    }


def nested_all(copy_dir):
    """The one JSON the API serves: {file stem: {"en": {key: text}, "ja": {key: text}}}, rows raw (placeholders unresolved)."""
    return {stem: c.nested() for stem, c in all_copy(copy_dir).items()}


COPY_REL = "docs/product/copy"


def copy_order(repo, base="origin/main"):
    """(order, commit) of the copy files in the checkout that holds `repo` (the checkout's root, or the copy folder itself, or any folder inside it): the number of commits that touched docs/product/copy, and the last of them (40 hex).

    The number is the order the build and the loader both carry (issue 1535, the Validator's ruling): it grows by one with every commit that touches the copy, so on one linear history a
    larger number is a later copy and an equal one is the same copy. It is read from git and never typed. It stops, rather than guess, when the answer would not be sound: a shallow
    clone (the count would be short), uncommitted or untracked copy files (the number would not name what is loaded), a HEAD that is not on `base` (the count would belong to another
    history), or no commit that touched the copy."""

    def git(*args, ok=(0,), where=None):
        r = subprocess.run(
            ["git", "-C", str(where or repo), *args], capture_output=True, text=True, timeout=60
        )
        if r.returncode not in ok:
            _stop(f"git {' '.join(args)} failed in {where or repo}: {r.stderr.strip()[:200]}")
        return r.returncode, r.stdout.strip()

    here = pathlib.Path(repo).resolve()
    top = pathlib.Path(git("rev-parse", "--show-toplevel", where=here)[1]).resolve()
    repo = top  # every pathspec below is taken from the root, so the answer is the same wherever in the checkout the caller stood
    rel = COPY_REL if here == top else here.relative_to(top).as_posix()
    if git("rev-parse", "--is-shallow-repository")[1] != "false":
        _stop(f"{repo} is a shallow clone: the commit count of the copy would be short")
    if git("status", "--porcelain", "--", rel)[1]:
        _stop(
            f"{rel} has uncommitted or untracked changes in {repo}: commit them first, the order must name the copy that is loaded"
        )
    if git("merge-base", "--is-ancestor", "HEAD", base, ok=(0, 1))[0] != 0:
        _stop(f"HEAD of {repo} is not on {base}: the copy order counts one history only")
    order = int(git("rev-list", "--count", "HEAD", "--", rel)[1])
    commit = git("log", "-1", "--format=%H", "HEAD", "--", rel)[1]
    if order < 1 or not re.fullmatch("[0-9a-f]{40}", commit):
        _stop(f"no commit of {repo} touched {rel} (order {order}, commit {commit!r})")
    return order, commit
