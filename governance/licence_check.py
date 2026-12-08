"""The dependencies' licences: every locked package is permissive, or a reviewed exception says why it may stay (contract C45, to-do row B5).

The repository's own code is under the PolyForm Shield License 1.0.0 (LICENSE, decision 0057), which the licensor may also grant on other terms. This check reads the four locks and judges the licence each locked package declares:

  pypi  the pins of requirements_lock.txt, every platform's (a pin with a marker such as sys_platform == 'linux' included), and the packages
        of dbt/uv.lock, dbt's own environment (dbt/pyproject.toml says why it is apart). Each licence comes from an installed package's
        metadata (importlib.metadata): the interpreter's environment, built from requirements_lock.txt, then dbt/.venv when it is built
        here. A pin of requirements_lock.txt that applies here and is missing or at another version fails as "cannot judge" instead of
        being judged on the wrong files.
  dbt   the hub packages of dbt/package-lock.yml (dbt_utils), which `dbt deps` installs into dbt/dbt_packages/. Each needs a line
        `dbt:owner/name==version | declared` in governance/licence_declarations.txt. Where the package is installed at the locked version, the
        line is checked against its LICENSE file (it must name the declared licence); where it is not, the line is judged in its place; a
        package with no line fails, as a Python pin installed nowhere does, and a line the lock does not need fails too. A package from
        git, a tarball or a folder cannot be judged and stops the check.
  npm   every package in web/package-lock.json, with the `license` field the lock records. Development tools are judged as well.

The declarations. Not every environment holds every Python pin: a Linux-only pin is not installed on Windows (pywin32 the reverse), and
dbt/.venv is built only where dbt runs. So governance/licence_declarations.txt records, for each pin that an environment built from
requirements_lock.txt does not always install (a pin with a marker, and a dbt/uv.lock package that is not an unmarked pin of
requirements_lock.txt at the same version), what its metadata declares, as this check prints it. Where the package is installed at that
version, the line must equal the metadata; where it is not, the line is judged in its place. So every host judges every pin, and each line
is proved only where its package is installed: the Linux-only lines by the pull request's unit job (Linux, no dbt/.venv), the Windows-only
and dbt lines only by the push run to main and on a developer checkout (the file's header says why). A needed line that is missing fails with the line to add when the metadata is readable here, and as
"cannot judge" when it is not; a line no pin needs fails too, so the list only shrinks with the locks.

Where the metadata comes from, in order: an SPDX expression (the PEP 639 field License-Expression, or the npm field) is read as SPDX: OR
takes the better branch, AND the worse, and WITH judges the licence before it. Without one, every licence named by a License classifier or
by the first line of the License field counts, and one copyleft name flags the package: classifiers do not say whether two licences are
a choice or a sum, so the check assumes the worse.

  allowed   permissive (MIT and its variants, BSD, Apache, ISC, PSF and Python-2.0, Zlib, ZPL, 0BSD, CC0-1.0, Unlicense, BSL-1.0,
            BlueOak-1.0.0, CC-BY-4.0) and weak copyleft (MPL-2.0, OFL-1.1), which binds changes to the package's own files only
  flagged   copyleft (GPL, LGPL, AGPL, SSPL), and every licence the check does not recognise or a package that names none

A flagged package passes only with a line in governance/licence_exceptions.txt that names it, the licence its metadata declares (as this
check prints it) and the reviewed reason. When the metadata changes, the line no longer covers it. The list only shrinks with the locks: a
line whose package left every lock, or is no longer flagged, fails too.

Contract C45 of governance/check_contracts.py runs scan() and reads no database, so it runs in the unit job of every pull request. It is
a contract rather than a script of its own: the entry-point ratchet (governance/lint_ratchet.py) admits no new runnable file, and the
contracts are where the repository's other file checks run (C16b, C44). self_test() plants each fault in a temporary tree and must find it
before the real tree is judged. Its retirement: GitHub's dependency review (actions/dependency-review-action) once the repository is public.
"""
import email.message
import importlib.metadata
import json
import pathlib
import re
import tempfile
import tomllib

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
PY_LOCK_REL = "requirements_lock.txt"
DBT_LOCK_REL = "dbt/uv.lock"
DBT_ENV_REL = "dbt/.venv"
DBT_PKG_LOCK_REL = "dbt/package-lock.yml"
DBT_PKG_DIR_REL = "dbt/dbt_packages"
NPM_LOCK_REL = "web/package-lock.json"
EXCEPTIONS_REL = "governance/licence_exceptions.txt"
DECLARATIONS_REL = "governance/licence_declarations.txt"
ECOSYSTEMS = ("pypi", "npm", "dbt")

# SPDX identifiers, upper-cased. A WITH exception widens what its licence allows, so the licence before it is judged.
PERMISSIVE = {"MIT", "MIT-0", "MIT-CMU", "X11", "BSD-2-CLAUSE", "BSD-3-CLAUSE", "0BSD", "APACHE-2.0", "ISC", "PSF-2.0", "PYTHON-2.0",
              "ZLIB", "ZPL-2.1", "CC0-1.0", "UNLICENSE", "BSL-1.0", "BLUEOAK-1.0.0", "CC-BY-4.0", "HPND"}
WEAK_COPYLEFT = {"MPL-2.0", "OFL-1.1"}
COPYLEFT_PREFIX = ("GPL-", "LGPL-", "AGPL-", "SSPL-")

# Licence names in free text (classifiers and the License field), the more specific first. Each name has its class.
NAMES = (
    ("AGPL", "copyleft", re.compile(r"\bAGPL|\bAffero\b", re.I)),
    ("LGPL", "copyleft", re.compile(r"\bLGPL|\bLesser General Public|\bLibrary General Public|\bGNU Library\b", re.I)),
    ("GPL", "copyleft", re.compile(r"\bGPL|\bGeneral Public License", re.I)),
    ("SSPL", "copyleft", re.compile(r"\bSSPL|\bServer Side Public License", re.I)),
    ("MPL", "weak", re.compile(r"\bMPL\b|\bMozilla Public License", re.I)),
    ("MIT", "allowed", re.compile(r"\bMIT\b")),
    ("BSD", "allowed", re.compile(r"\bBSD\b")),
    ("Apache", "allowed", re.compile(r"\bApache\b", re.I)),
    ("ISC", "allowed", re.compile(r"\bISC\b")),
    ("PSF", "allowed", re.compile(r"\bPSFL?\b|\bPython Software Foundation", re.I)),
    ("ZPL", "allowed", re.compile(r"\bZPL\b|\bZope Public License", re.I)),
    ("Zlib", "allowed", re.compile(r"\bzlib\b", re.I)),
    ("Unlicense", "allowed", re.compile(r"\bUnlicense\b", re.I)),
)
_RANK = {"allowed": 0, "weak": 1, "unknown": 2, "copyleft": 3}       # worse is higher: AND takes the max, OR the min
_WIDER = {"LGPL": "GPL", "AGPL": "GPL"}                                # "Lesser General Public License" also matches GPL's pattern


# ---------------------------------------------------------------- judging one declaration
def spdx_class(identifier):
    up = identifier.upper().rstrip("+")
    if up in PERMISSIVE:
        return "allowed"
    if up in WEAK_COPYLEFT:
        return "weak"
    if up.startswith(COPYLEFT_PREFIX):
        return "copyleft"
    return "unknown"


def spdx(expression):
    """The class of an SPDX expression, or None when the text is not one (then the caller reads it as free text)."""
    tokens = re.findall(r"\(|\)|[^\s()]+", expression)
    if not tokens:
        return None
    pos = 0

    def term():
        nonlocal pos
        if pos >= len(tokens):
            raise ValueError
        tok = tokens[pos]
        pos += 1
        if tok == "(":
            got = either()
            if pos >= len(tokens) or tokens[pos] != ")":
                raise ValueError
            pos += 1
            return got
        if tok in ("AND", "OR", "WITH", ")") or not re.fullmatch(r"[A-Za-z0-9.+-]+", tok):
            raise ValueError
        if pos < len(tokens) and tokens[pos] == "WITH":
            if pos + 1 >= len(tokens) or not re.fullmatch(r"[A-Za-z0-9.+-]+", tokens[pos + 1]):
                raise ValueError
            pos += 2
        return spdx_class(tok)

    def both():
        nonlocal pos
        got = term()
        while pos < len(tokens) and tokens[pos] == "AND":
            pos += 1
            got = max(got, term(), key=_RANK.get)
        return got

    def either():
        nonlocal pos
        got = both()
        while pos < len(tokens) and tokens[pos] == "OR":
            pos += 1
            got = min(got, both(), key=_RANK.get)
        return got

    try:
        got = either()
    except ValueError:
        return None
    if pos != len(tokens):
        return None
    if len(tokens) == 1 and got == "unknown" and not re.search(r"\d|-", tokens[0]):
        return None                                                       # one plain word ("BSD", "UNKNOWN"): free text, not an identifier
    return got


def names_in(text):
    """[(name, class)] for each licence named in a piece of free text."""
    found = [(name, cls) for name, cls, pattern in NAMES if pattern.search(text)]
    names = {n for n, _ in found}
    return [(n, c) for n, c in found if not any(_WIDER.get(o) == n for o in names)]


def judge(expression=None, texts=()):
    """The class of one package: from its SPDX expression when it has one that parses, else from the names in `texts`."""
    if expression:
        got = spdx(expression)
        if got is not None:
            return got
        texts = (expression, *texts)
    found = [c for t in texts for _, c in names_in(t)]
    return max(found, key=_RANK.get) if found else "unknown"


def flagged(cls):
    return cls in ("copyleft", "unknown")


# ---------------------------------------------------------------- the pypi lock
def normalise(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def locked_pins(text):
    """[(name, version, marker or '')] for each pin of a requirements lock."""
    pins = []
    for line in text.splitlines():
        m = re.match(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==([^\s;\\]+)\s*(?:;\s*([^\\]+?))?\s*\\?\s*$", line)
        if m:
            pins.append((normalise(m.group(1)), m.group(2), (m.group(3) or "").strip()))
    return pins


def declared(meta):
    """(the SPDX expression or None, the free texts, what the metadata declares as one line) for a package's metadata."""
    expression = (meta.get("License-Expression") or "").strip() or None
    classifiers = [c.split("::", 1)[1].strip() for c in meta.get_all("Classifier") or [] if c.startswith("License ::")]
    classifiers = [c.split("::")[-1].strip() for c in classifiers if c.strip() != "OSI Approved"] or classifiers
    first = next((ln.strip() for ln in (meta.get("License") or "").splitlines() if ln.strip()), "")
    first = "" if first.lower().startswith("copyright") else first     # a copyright line names a holder, not a licence; it is not shown
    if expression:
        return expression, [], expression
    parts = ([f"License: {first[:80]}"] if first else []) + [f"Classifier: {c}" for c in classifiers]
    return None, [first, *classifiers], "; ".join(parts).replace("|", "/") or "none"


def undeclared(shown):
    """(the SPDX expression or None, the free texts) of a declaration as declared() prints it: the inverse that judges a recorded line."""
    if shown == "none":
        return None, []
    if shown.startswith(("License: ", "Classifier: ")):
        return None, [re.sub(r"^(License|Classifier): ", "", part) for part in shown.split("; ")]
    return shown, []


def uv_locked(text):
    """[(name, version)] for each package of a uv.lock, without the project itself (a virtual, editable or directory source)."""
    rows = []
    for package in tomllib.loads(text).get("package", []):
        source = package.get("source") or {}
        if any(k in source for k in ("virtual", "editable", "directory", "path")):
            continue
        rows.append((normalise(package["name"]), str(package.get("version", "?"))))
    return rows


def environment(venv):
    """A lookup name -> (version, metadata) or None over a venv's site-packages; it finds nothing when the venv is not built here."""
    venv = pathlib.Path(venv)
    found = {}
    for site in [*venv.glob("Lib/site-packages"), *venv.glob("lib/python*/site-packages")]:
        for dist in importlib.metadata.distributions(path=[str(site)]):
            found.setdefault(normalise(dist.metadata["Name"] or ""), (dist.version, dist.metadata))
    return found.get


def read_declarations(text):
    """({(name, version): declared}, [malformed lines]). A line is `pypi:name==version | declared`, or `dbt:owner/name==version | declared` for a
    package of dbt/package-lock.yml, whose key name is `dbt:owner/name`."""
    got, bad = {}, []
    for n, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        parts = [p.strip() for p in line.split(" | ")]
        m = re.fullmatch(r"(pypi:[A-Za-z0-9][A-Za-z0-9._-]*|dbt:[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*)==(\S+)", parts[0])
        if len(parts) != 2 or not m or not parts[1]:
            bad.append(f"{DECLARATIONS_REL} line {n}: not `pypi:name==version | declared` or `dbt:owner/name==version | declared`: {line[:80]}")
            continue
        eco, name = m.group(1).split(":", 1)
        key = (normalise(name) if eco == "pypi" else name, m.group(2))
        if eco == "dbt":
            key = ("dbt:" + key[0], key[1])
        if key in got:
            bad.append(f"{DECLARATIONS_REL} line {n}: {eco}:{key[0].removeprefix('dbt:')}=={key[1]} is listed twice")
        got[key] = parts[1]
    return got, bad


def pypi_packages(lock_text, dbt_lock_text, declarations, metadata=importlib.metadata.metadata, version=importlib.metadata.version,
                  applies=None, dbt_env=None):
    """([(name, version, declared, class)], the number judged from a recorded declaration, [problems that stop the check],
    [failures of the declarations]) for requirements_lock.txt (every platform's pins) and dbt/uv.lock."""
    if applies is None:
        from packaging.markers import Marker  # in the lock; needed only for a pin with a marker

        def applies(marker):
            return Marker(marker).evaluate()

    def here(name):
        try:
            return version(name), metadata(name)
        except importlib.metadata.PackageNotFoundError:
            return None

    looks = (here, dbt_env or (lambda name: None))
    pins = locked_pins(lock_text)
    plain = {(name, ver) for name, ver, marker in pins if not marker}
    wanted = [(name, ver, PY_LOCK_REL, marker) for name, ver, marker in pins]
    wanted += [(name, ver, DBT_LOCK_REL, "") for name, ver in uv_locked(dbt_lock_text)]
    needed = {(name, ver) for name, ver, *_ in wanted} - plain
    rows, problems, failures, seen, recorded = [], [], [], set(), 0
    for name, ver, lock, marker in wanted:
        if (name, ver) in seen:
            continue
        seen.add((name, ver))
        record = declarations.get((name, ver))
        meta = None
        for look in looks:
            got = look(name)
            if got and got[0] == ver:
                meta = got[1]
                break
        if meta is not None:
            expression, texts, shown = declared(meta)
            cls = judge(expression, texts)
            if (name, ver) in needed and record is None:
                failures.append(f"pypi {name}=={ver} ({lock}{f', {marker}' if marker else ''}) is not in every environment built from {PY_LOCK_REL}, "
                                f"so {DECLARATIONS_REL} records what it declares: add `pypi:{name}=={ver} | {shown}`")
            elif record is not None and record != shown:
                failures.append(f"pypi {name}=={ver}: {DECLARATIONS_REL} records `{record}`, the installed metadata declares `{shown}`; correct the line")
        elif lock == PY_LOCK_REL and (not marker or applies(marker)):
            got = here(name)
            problems.append(f"pypi {name}=={ver} is locked but not installed: build the environment from the lock" if got is None else
                            f"pypi {name} is locked at {ver} but {got[0]} is installed: build the environment from the lock")
            continue
        elif record is not None:
            shown, cls, recorded = record, judge(*undeclared(record)), recorded + 1
        else:
            problems.append(f"pypi {name}=={ver} ({lock}{f', {marker}' if marker else ''}) is installed in no environment here and {DECLARATIONS_REL} "
                            f"records no declaration for it: build that environment from its lock (dbt's: uv sync --frozen --project dbt) and add the line the check prints")
            continue
        rows.append((name, ver, shown, cls))
    for name, ver in sorted(declarations):
        if name.startswith("dbt:"):
            continue                                                      # a dbt package's line: dbt_packages() judges it
        if (name, ver) not in needed:
            where = f"every environment built from {PY_LOCK_REL} installs" if (name, ver) in plain else "no lock holds"
            failures.append(f"pypi {name}=={ver}: a declaration for a pin {where}; delete the line")
    return rows, recorded, problems, failures


# ---------------------------------------------------------------- the dbt package lock
def dbt_locked(text):
    """([(owner/name, version)] of the hub packages of a dbt package-lock.yml, [what stops the judging])."""
    doc = yaml.safe_load(text)
    if not isinstance(doc, dict) or not isinstance(doc.get("packages", []), list):
        return [], ["has no `packages` list"]
    rows, problems = [], []
    for entry in doc.get("packages") or []:
        if isinstance(entry, dict) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*", str(entry.get("package", ""))) \
                and entry.get("version") is not None:
            rows.append((str(entry["package"]), str(entry["version"])))
        else:
            problems.append(f"a package of {DBT_PKG_LOCK_REL} is not a hub package with a version (only `package:` and `version:` are judged): {str(entry)[:80]}")
    return rows, problems


def dbt_installed(root, name):
    """(version, LICENSE text) of a hub package installed in `root`/dbt/dbt_packages, or None when it is not installed. A package folder is named by the
    package's project name, the part of the hub name after the slash; a folder without a LICENSE file has the text ''."""
    folder = pathlib.Path(root) / DBT_PKG_DIR_REL / name.split("/", 1)[1]
    try:
        version = str((yaml.safe_load((folder / "dbt_project.yml").read_text(encoding="utf-8")) or {}).get("version", "?"))
    except (OSError, ValueError, yaml.YAMLError, AttributeError):
        return None
    text = next((p.read_text(encoding="utf-8", errors="replace") for p in sorted(folder.iterdir()) if re.fullmatch(r"(?i)licen[cs]e(\.\w+)?", p.name)), "")
    return version, text


def dbt_packages(lock_text, declarations, root=ROOT):
    """([(name, version, declared, class)], the number judged from a recorded declaration, [problems that stop the check], [failures of the
    declarations]) for dbt/package-lock.yml. A package installed under `root`/dbt/dbt_packages has its declaration checked against its LICENSE
    file; one that is not installed is judged from its declaration, and with none the check cannot judge."""
    locked, problems = dbt_locked(lock_text)
    rows, failures, recorded = [], [], 0
    for name, ver in locked:
        record = declarations.get(("dbt:" + name, ver))
        got = dbt_installed(root, name)
        if got is not None and got[0] != ver:
            problems.append(f"dbt {name} is locked at {ver} but {got[0]} is installed: run `dbt deps` in dbt/")
            continue
        if got is not None:
            seen = sorted({n for n, _ in names_in(got[1])})
            if not got[1].strip():
                problems.append(f"dbt {name}=={ver} is installed with no LICENSE file: its licence cannot be read")
                continue
            if record is None:
                failures.append(f"dbt {name}=={ver} ({DBT_PKG_LOCK_REL}) has no line in {DECLARATIONS_REL}: add `dbt:{name}=={ver} | <its SPDX licence>`; "
                                f"its LICENSE file names {', '.join(seen) or 'no licence the check knows'}")
                continue
            wanted = {n for n, _ in names_in(record)}
            if not wanted or not wanted <= set(seen):
                failures.append(f"dbt {name}=={ver}: {DECLARATIONS_REL} records `{record}`, its LICENSE file names {', '.join(seen) or 'no licence the check knows'}; correct the line")
        elif record is None:
            problems.append(f"dbt {name}=={ver} ({DBT_PKG_LOCK_REL}) is installed nowhere here and {DECLARATIONS_REL} records no declaration for it: "
                            f"run `dbt deps` in dbt/ and add the line the check prints, or record its licence")
            continue
        else:
            recorded += 1
        rows.append((name, ver, record or "none", judge(*undeclared(record)) if record else "unknown"))
    held = set(locked)
    for name, ver in sorted(declarations):
        if name.startswith("dbt:") and (name[4:], ver) not in held:
            failures.append(f"dbt {name[4:]}=={ver}: a declaration for a package {DBT_PKG_LOCK_REL} does not hold; delete the line")
    return rows, recorded, problems, failures


# ---------------------------------------------------------------- the npm lock
def npm_packages(lock):
    """[(name, version, declared, class)] for each package of a package-lock.json (lockfileVersion 2 or 3) object."""
    rows = []
    for path, entry in sorted((lock.get("packages") or {}).items()):
        if not path or entry.get("link"):
            continue                                                      # the project itself, and a link to a folder of it
        name = entry.get("name") or path.rsplit("node_modules/", 1)[-1]
        lic = entry.get("license")
        if isinstance(lic, str) and lic.strip():
            rows.append((name, entry.get("version", "?"), lic.strip(), judge(lic.strip())))
        else:
            rows.append((name, entry.get("version", "?"), "none" if lic is None else json.dumps(lic), "unknown"))
    return rows


# ---------------------------------------------------------------- the exceptions and the verdict
def read_exceptions(text):
    """({(ecosystem, name): (declared, reason)}, [malformed lines]). A line is `ecosystem:name | declared | reason`."""
    got, bad = {}, []
    for n, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        parts = [p.strip() for p in line.split(" | ")]
        key = parts[0].split(":", 1)
        if len(parts) != 3 or len(key) != 2 or key[0] not in ECOSYSTEMS or not all(parts[1:]) or not key[1]:
            bad.append(f"line {n}: not `ecosystem:name | declared | reason`: {line[:80]}")
            continue
        eco, name = key[0], normalise(key[1]) if key[0] == "pypi" else key[1]
        if (eco, name) in got:
            bad.append(f"line {n}: {eco}:{name} is listed twice")
        got[(eco, name)] = (parts[1], parts[2])
    return got, bad


def verdict(eco, rows, exceptions):
    """(lines to print, failures) for one ecosystem's rows against the exceptions."""
    lines, failures = [], []
    seen = {}
    for name, ver, shown, cls in rows:
        seen.setdefault(name, []).append(cls)
        if not flagged(cls):
            continue
        exc = exceptions.get((eco, name))
        if exc and exc[0] == shown:
            lines.append(f"  {eco} {name} {ver}: {shown} ({cls}); reviewed exception: {exc[1][:100]}")
        elif exc:
            failures.append(f"{eco} {name} {ver}: the exception was reviewed for `{exc[0]}`, the metadata now declares `{shown}` ({cls})")
        else:
            failures.append(f"{eco} {name} {ver}: `{shown}` ({cls}) and no reviewed exception in {EXCEPTIONS_REL}")
    for e, name in sorted(exceptions):
        if e != eco:
            continue
        if name not in seen:
            failures.append(f"{eco} {name}: an exception for a package no lock holds any more; delete the line")
        elif not any(flagged(c) for c in seen[name]):
            failures.append(f"{eco} {name}: an exception for a package that is no longer flagged; delete the line")
    return lines, failures


def summary(eco, rows, recorded=0):
    classes = [r[3] for r in rows]
    names = sorted({r[0] for r in rows})
    text = (f"{eco}: {len(rows)} locked packages judged ({len(names)} names): {classes.count('allowed')} permissive, "
            f"{classes.count('weak')} weak copyleft, {classes.count('copyleft')} copyleft, {classes.count('unknown')} unknown")
    if recorded:
        text += f"; {recorded} of them not installed here, judged from {DECLARATIONS_REL}"
    return text


def scan(root=ROOT, metadata=importlib.metadata.metadata, version=importlib.metadata.version, applies=None, dbt_env=None):
    """(failures, summaries, excepted) for the four locks under `root` against its exceptions and declarations. What stops the judging (a
    file that cannot be read, a pin not installed as locked, a pin installed nowhere here with no declaration) is a failure too, so the
    contract fails closed. `dbt_env` looks a package up in dbt's environment; by default, `root`/dbt/.venv when it is built."""
    root = pathlib.Path(root)
    texts = {}
    for rel in (EXCEPTIONS_REL, DECLARATIONS_REL):
        try:
            texts[rel] = (root / rel).read_text(encoding="utf-8")
        except OSError as e:
            return [f"cannot judge: {rel} cannot be read ({e})"], [], []
    exceptions, failures = read_exceptions(texts[EXCEPTIONS_REL])
    declarations, bad = read_declarations(texts[DECLARATIONS_REL])
    failures += bad
    summaries, excepted, problems = [], [], []
    try:
        rows, recorded, problems, fails = pypi_packages((root / PY_LOCK_REL).read_text(encoding="utf-8"),
                                                        (root / DBT_LOCK_REL).read_text(encoding="utf-8"), declarations, metadata, version,
                                                        applies, dbt_env if dbt_env is not None else environment(root / DBT_ENV_REL))
    except (OSError, ValueError) as e:
        problems = [f"{PY_LOCK_REL} or {DBT_LOCK_REL} cannot be read ({e})"]
    if not problems:
        lines, more = verdict("pypi", rows, exceptions)
        summaries.append(summary("pypi", rows, recorded))
        excepted += lines
        failures += fails + more
    try:
        rows, recorded, more_problems, fails = dbt_packages((root / DBT_PKG_LOCK_REL).read_text(encoding="utf-8"), declarations, root)
    except (OSError, ValueError, yaml.YAMLError) as e:
        problems.append(f"{DBT_PKG_LOCK_REL} cannot be read ({e})")
    else:
        problems += more_problems
        if not more_problems:
            lines, more = verdict("dbt", rows, exceptions)
            summaries.append(summary("dbt", rows, recorded))
            excepted += lines
            failures += fails + more
    try:
        rows = npm_packages(json.loads((root / NPM_LOCK_REL).read_text(encoding="utf-8")))
    except (OSError, ValueError) as e:
        problems.append(f"{NPM_LOCK_REL} cannot be read ({e})")
    else:
        lines, fails = verdict("npm", rows, exceptions)
        summaries.append(summary("npm", rows))
        excepted += lines
        failures += fails
    return [f"cannot judge: {p}" for p in problems] + failures, summaries, excepted


# ---------------------------------------------------------------- the self-test: each fault is planted and must be found
# alpha and beta are installed; delta is for another platform and installed nowhere; epsilon is dbt's alone, installed in its environment.
_PLANTED = {"alpha": ("1.0", "GPL-3.0-only"), "beta": ("2.0", "MIT")}
_PLANTED_DBT = {"epsilon": ("5.0", "MIT")}
_PLANTED_LOCK = ("alpha==1.0 \\\n    --hash=sha256:00\nbeta==2.0 \\\n    --hash=sha256:11\n"
                 "delta==4.0 ; sys_platform == 'other' \\\n    --hash=sha256:33\n")
_PLANTED_UV = "".join(f'[[package]]\nname = "{n}"\nversion = "{v}"\nsource = {s}\n\n' for n, v, s in (
    ("pgdt-dbt", "0.1.0", '{ virtual = "." }'), ("beta", "2.0", '{ registry = "https://pypi.org/simple" }'),
    ("epsilon", "5.0", '{ registry = "https://pypi.org/simple" }')))
_PLANTED_NPM = {"packages": {"": {}, "node_modules/c": {"version": "1.0.0"}, "node_modules/d": {"version": "1.0.0", "license": "MIT"}}}
_PLANTED_OK = "pypi:alpha | GPL-3.0-only | planted\nnpm:c | none | planted\n"
_PLANTED_PKG_LOCK = "packages:\n- package: acme/planted\n  version: 1.0.0\nsha1_hash: 00\n"
_PLANTED_DECL = "pypi:delta==4.0 | MIT\npypi:epsilon==5.0 | MIT\ndbt:acme/planted==1.0.0 | MIT\n"
_PLANTED_CASES = (       # (what, the pypi lock, the exceptions, the declarations, a text one failure must hold)
    ("a copyleft pin without an exception", _PLANTED_LOCK, "npm:c | none | planted\n", _PLANTED_DECL, "pypi alpha 1.0: `GPL-3.0-only`"),
    ("a package that names no licence, without an exception", _PLANTED_LOCK, "pypi:alpha | GPL-3.0-only | planted\n", _PLANTED_DECL,
     "npm c 1.0.0: `none`"),
    ("an exception reviewed for another licence", _PLANTED_LOCK, "pypi:alpha | LGPL-3.0-only | planted\nnpm:c | none | planted\n", _PLANTED_DECL,
     "the exception was reviewed for `LGPL-3.0-only`"),
    ("an exception for a package no lock holds", _PLANTED_LOCK, _PLANTED_OK + "npm:gone | none | planted\n", _PLANTED_DECL, "npm gone: an exception"),
    ("an exception for a package that is not flagged", _PLANTED_LOCK, _PLANTED_OK + "pypi:beta | MIT | planted\n", _PLANTED_DECL,
     "pypi beta: an exception"),
    ("a pin that is not installed", _PLANTED_LOCK + "gamma==3.0 \\\n    --hash=sha256:22\n", _PLANTED_OK, _PLANTED_DECL, "cannot judge: pypi gamma==3.0"),
    ("a copyleft pin for another platform, judged from its declaration", _PLANTED_LOCK, _PLANTED_OK,
     "pypi:delta==4.0 | GPL-3.0-only\npypi:epsilon==5.0 | MIT\n", "pypi delta 4.0: `GPL-3.0-only`"),
    ("a pin for another platform with no declaration", _PLANTED_LOCK, _PLANTED_OK, "pypi:epsilon==5.0 | MIT\n", "cannot judge: pypi delta==4.0"),
    ("a package of dbt's lock with no declaration", _PLANTED_LOCK, _PLANTED_OK, "pypi:delta==4.0 | MIT\n", "add `pypi:epsilon==5.0 | MIT`"),
    ("a declaration the installed metadata contradicts", _PLANTED_LOCK, _PLANTED_OK, "pypi:delta==4.0 | MIT\npypi:epsilon==5.0 | Apache-2.0\n",
     "records `Apache-2.0`, the installed metadata declares `MIT`"),
    ("a declaration no pin needs", _PLANTED_LOCK, _PLANTED_OK, _PLANTED_DECL + "pypi:beta==2.0 | MIT\n", "pypi beta==2.0: a declaration for a pin"),
    ("a dbt package with no declaration", _PLANTED_LOCK, _PLANTED_OK, "pypi:delta==4.0 | MIT\npypi:epsilon==5.0 | MIT\n",
     "cannot judge: dbt acme/planted==1.0.0"),
    ("a copyleft dbt package, judged from its declaration", _PLANTED_LOCK, _PLANTED_OK,
     "pypi:delta==4.0 | MIT\npypi:epsilon==5.0 | MIT\ndbt:acme/planted==1.0.0 | GPL-3.0-only\n", "dbt acme/planted 1.0.0: `GPL-3.0-only`"),
    ("a declaration for a dbt package the lock does not hold", _PLANTED_LOCK, _PLANTED_OK, _PLANTED_DECL + "dbt:acme/gone==2.0.0 | MIT\n",
     "dbt acme/gone==2.0.0: a declaration for a package"),
)


def _planted_version(name):
    if name not in _PLANTED:
        raise importlib.metadata.PackageNotFoundError(name)
    return _PLANTED[name][0]


def _planted_meta(expression):
    meta = email.message.Message()
    meta["License-Expression"] = expression
    return meta


def _planted_dbt_env(name):
    return (_PLANTED_DBT[name][0], _planted_meta(_PLANTED_DBT[name][1])) if name in _PLANTED_DBT else None


def self_test():
    """(True when a clean planted tree passes and every planted fault is found, the lines of what was tried)."""
    out = []
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        for rel in (NPM_LOCK_REL, EXCEPTIONS_REL, DBT_LOCK_REL):
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / NPM_LOCK_REL).write_text(json.dumps(_PLANTED_NPM), encoding="utf-8")
        (root / DBT_PKG_LOCK_REL).write_text(_PLANTED_PKG_LOCK, encoding="utf-8")
        (root / DBT_LOCK_REL).write_text(_PLANTED_UV, encoding="utf-8")

        def failures(lock_text, exc_text, decl_text):
            (root / PY_LOCK_REL).write_text(lock_text, encoding="utf-8")
            (root / EXCEPTIONS_REL).write_text(exc_text, encoding="utf-8")
            (root / DECLARATIONS_REL).write_text(decl_text, encoding="utf-8")
            return scan(root, metadata=lambda name: _planted_meta(_PLANTED[name][1]), version=_planted_version,
                        applies=lambda marker: "other" not in marker, dbt_env=_planted_dbt_env)[0]

        clean = failures(_PLANTED_LOCK, _PLANTED_OK, _PLANTED_DECL)
        ok = not clean
        out.append("a clean tree passes" if ok else "FAILED: a clean tree fails: " + "; ".join(clean))
        for what, lock_text, exc_text, decl_text, expect in _PLANTED_CASES:
            found = any(expect in f for f in failures(lock_text, exc_text, decl_text))
            ok = ok and found
            out.append(f"{what} is found" if found else f"FAILED: {what} is not found")
    return ok, out
