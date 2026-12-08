"""The repository's licence and the dependencies' licence check (governance/licence_check.py, to-do row B5).

The first group holds the repository's own declaration: LICENSE is the PolyForm Shield License 1.0.0 text as published, with its required notices,
NOTICE names the licensor, the licensing contact and the ten-year fallback, and both package manifests point at the Shield licence. The second proves the check bites: SPDX expressions, free-text names, the pypi readers
(requirements_lock.txt with every platform's pins, dbt/uv.lock, and the recorded declarations), the npm reader, and the exceptions (a missing
one, one reviewed for another licence, and a stale one each fail). The last group runs on the real tree: the exceptions file parses and names
only locked packages, and the declarations file holds exactly the pins that need one. Contract C45 runs the check on the real tree.
"""

import email.message
import hashlib
import importlib.metadata
import json
import re
import subprocess
import tomllib

import pytest

from governance import licence_check as lc

ROOT = lc.ROOT


# ---- the repository's own licence ------------------------------------------------------------------------------------------------

def test_license_is_the_polyform_shield_text_unchanged_with_its_required_notices():
    # Git stores the file with LF endings; a Windows checkout may write CRLF, so the text is compared with LF endings
    raw = (ROOT / "LICENSE").read_bytes().replace(b"\r\n", b"\n")
    text = raw.decode("utf-8")
    head, sep, _ = text.partition("# PolyForm Shield License 1.0.0")
    assert sep, "the licence text is missing"
    # exactly two lines above the licence, nothing that could change its terms: the required notice and the line of business
    # (without that line, a product the licensor has stopped providing could be competed with: Discontinued Products)
    lines = head.split("\n")
    assert len(lines) == 5 and lines[1] == lines[3] == lines[4] == "", lines  # notice, blank, line of business, two blanks
    assert re.fullmatch(r"Required Notice: Copyright 2026 \S.* \(https://github\.com/Zetrach-Solution\)", lines[0]), lines[0]
    assert lines[2].startswith("Licensor Line of Business: Distribution-grid digital twins"), lines[2]
    # compared whole with NOTICE's copy, so nothing can be appended to it unseen
    assert lines[2] in (ROOT / "NOTICE").read_text(encoding="utf-8").replace("\r\n", "\n").split("\n"), "NOTICE repeats the line"
    # the licence itself, byte for byte as published by polyformproject/polyform-licenses, branch 1.0.0 at commit
    # a2316cfa35d3 (decision 0057)
    body = raw[raw.index(b"# PolyForm Shield License 1.0.0"):]
    assert hashlib.sha256(body).hexdigest() == "56328093d57c87dcf2811ddcc824caf2723a07ffc332e6fbe4f9f108a2893a91"


def test_notice_names_the_project_the_licensor_the_contact_the_fallback_and_the_vendored_code():
    text = (ROOT / "NOTICE").read_text(encoding="utf-8")
    holder = re.match(r"Required Notice: Copyright 2026 (.+) \(https://", (ROOT / "LICENSE").read_text(encoding="utf-8")).group(1)
    assert text.startswith(f"Power Grid Digital Twin (PGDT)\nCopyright 2026 {holder}\n"), "NOTICE names the licensor LICENSE names"
    assert "In short; LICENSE governs" in text
    assert "PolyForm Shield License 1.0.0" in text and "Licensor Line of Business:" in text
    assert "ten consecutive years" in text and "Apache License, Version 2.0" in text
    for vendored in ("MapLibre GL JS 3.6.2, BSD-3-Clause", "deck.gl 8.9.35, MIT"):
        assert vendored in text
    # each vendored library's licence is reproduced whole, with its copyright line, as both licences require of a redistribution
    assert "LICENSE.txt of github.com/maplibre/maplibre-gl-js at tag v3.6.2, verbatim:" in text
    assert "Copyright (c) 2023, MapLibre contributors" in text and "Copyright (c) 2020, Mapbox" in text
    assert "LICENSE of github.com/visgl/deck.gl at tag v8.9.35, verbatim:" in text and "Copyright Vis.gl contributors." in text
    assert "The above copyright notice and this permission notice shall be included in" in text
    # NOTICE names exactly the vendored files that are tracked: a library that leaves takes its entry with it
    listed = subprocess.run(["git", "ls-files", "output/vendor"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    vendor = {line.rsplit("/", 1)[-1] for line in listed.split()}
    assert vendor == {"maplibre.js", "maplibre.css", "deckgl.min.js"}, vendor
    assert all(f"output/vendor/{name}" in text for name in vendor) and "Leaflet" not in text
    # one address only: the licensing contact the project lead chose (decision 0057), written in NOTICE and nowhere else here
    assert len(re.findall(r"[\w.+-]+@[\w.-]+\.\w+", text)) == 1


def test_both_manifests_point_at_the_shield_licence():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert project["license"] == "LicenseRef-PolyForm-Shield-1.0.0"
    assert json.loads((ROOT / "web" / "package.json").read_text(encoding="utf-8"))["license"] == "SEE LICENSE IN ../LICENSE"


# ---- judging one declaration ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("expression, expected", [
    ("MIT", "allowed"),
    ("Apache-2.0 OR BSD-3-Clause", "allowed"),
    ("GPL-3.0-only OR MIT", "allowed"),                       # OR: the better branch
    ("MIT AND LGPL-3.0-only", "copyleft"),                    # AND: the worse
    ("(MIT OR CC0-1.0)", "allowed"),
    ("MPL-2.0 AND MIT", "weak"),
    ("GPL-2.0-or-later WITH Classpath-exception-2.0", "copyleft"),
    ("AGPL-3.0-only", "copyleft"),
    ("SSPL-1.0", "copyleft"),
    ("LicenseRef-Proprietary", "unknown"),
    ("EUPL-1.2", "unknown"),
])
def test_an_spdx_expression_is_read_as_spdx(expression, expected):
    assert lc.spdx(expression) == expected


@pytest.mark.parametrize("text", ["Apache 2.0", "BSD", "UNKNOWN", "MIT OR", "(MIT", "MIT AND AND BSD-3-Clause", ""])
def test_a_text_that_is_not_an_spdx_expression_goes_to_the_names(text):
    assert lc.spdx(text) is None


@pytest.mark.parametrize("expression, texts, expected", [
    (None, ["GNU Library or Lesser General Public License (LGPL)"], "copyleft"),
    (None, ["Dual Licensed - GNU AFFERO GPL 3.0 or Artifex Commercial License"], "copyleft"),
    (None, ["Dual License", "BSD License", "Apache Software License"], "allowed"),
    (None, ["UNKNOWN", "Apache Software License"], "allowed"),
    (None, ["ZPL 2.1", "Zope Public License"], "allowed"),
    (None, ["Mozilla Public License 2.0 (MPL 2.0)"], "weak"),
    (None, ["BSD License", "GNU General Public License v3 (GPLv3)"], "copyleft"),     # classifiers do not say OR: the worse counts
    (None, ["OSI Approved"], "unknown"),
    (None, [], "unknown"),
    ("Apache 2.0", [], "allowed"),                                                      # a free-text expression is read for names
])
def test_without_an_expression_every_named_licence_counts(expression, texts, expected):
    assert lc.judge(expression, texts) == expected


def test_lgpl_and_agpl_are_not_also_counted_as_gpl():
    assert [n for n, _ in lc.names_in("GNU Lesser General Public License v3 (LGPLv3)")] == ["LGPL"]
    assert [n for n, _ in lc.names_in("GNU Affero General Public License v3")] == ["AGPL"]


def _meta(expression=None, license_=None, classifiers=()):
    m = email.message.Message()
    if expression:
        m["License-Expression"] = expression
    if license_:
        m["License"] = license_
    for c in classifiers:
        m["Classifier"] = c
    return m


def test_the_metadata_is_shown_as_one_line_and_the_expression_wins():
    expression, texts, shown = lc.declared(_meta("MIT", "GPL", ["License :: OSI Approved :: GNU General Public License (GPL)"]))
    assert (expression, texts, shown) == ("MIT", [], "MIT")
    expression, texts, shown = lc.declared(_meta(None, "Some licence\nlong text", ["License :: OSI Approved :: BSD License"]))
    assert expression is None and shown == "License: Some licence; Classifier: BSD License"
    assert lc.declared(_meta(None, None, ["License :: OSI Approved"]))[2] == "Classifier: OSI Approved"
    assert lc.declared(_meta())[2] == "none"


# ---- the pypi lock ---------------------------------------------------------------------------------------------------------------

LOCK = """# a comment
alpha==1.0 \\
    --hash=sha256:00
Beta_Pkg==2.0 \\
    --hash=sha256:11
linux-only==3.0 ; sys_platform == 'linux' \\
    --hash=sha256:22
gamma==4.0 \\
    --hash=sha256:33
"""


def test_the_lock_pins_are_read_with_their_markers_and_normalised_names():
    assert lc.locked_pins(LOCK) == [("alpha", "1.0", ""), ("beta-pkg", "2.0", ""), ("linux-only", "3.0", "sys_platform == 'linux'"),
                                    ("gamma", "4.0", "")]


UV = """version = 1

[[package]]
name = "pgdt-dbt"
version = "0.1.0"
source = { virtual = "." }

[[package]]
name = "Alpha"
version = "1.0"
source = { registry = "https://pypi.org/simple" }

[[package]]
name = "dbt_only"
version = "5.0"
source = { registry = "https://pypi.org/simple" }

[[package]]
name = "gamma"
version = "3.9"
source = { registry = "https://pypi.org/simple" }
"""


def _env(installed):
    def version(name):
        if name not in installed:
            raise importlib.metadata.PackageNotFoundError(name)
        return installed[name][0]

    return {"metadata": lambda n: installed[n][1], "version": version}


def test_dbt_lock_packages_are_read_without_the_project_itself():
    assert lc.uv_locked(UV) == [("alpha", "1.0"), ("dbt-only", "5.0"), ("gamma", "3.9")]


def test_the_declarations_file_format_and_its_malformed_lines():
    got, bad = lc.read_declarations("# c\n\npypi:Some_Pkg==1.0 | MIT\npypi:x==1 | MIT | extra\nnpm:y==1 | MIT\npypi:z | MIT\n"
                                    "pypi:some-pkg==1.0 | BSD-3-Clause\n")
    assert got == {("some-pkg", "1.0"): "BSD-3-Clause"}
    assert len(bad) == 4 and "listed twice" in bad[-1]


@pytest.mark.parametrize("meta", [_meta("MIT OR GPL-3.0-only"), _meta(None, "LGPL with exceptions", ["License :: OSI Approved :: BSD License"]),
                                  _meta(None, None, ["License :: OSI Approved :: GNU General Public License v3 (GPLv3)"]), _meta()])
def test_a_recorded_declaration_is_judged_as_the_metadata_it_was_read_from(meta):
    expression, texts, shown = lc.declared(meta)
    assert lc.judge(*lc.undeclared(shown)) == lc.judge(expression, texts)


def test_a_copyright_line_in_the_license_field_is_not_shown():
    assert lc.declared(_meta(None, "Copyright (c) 2021, someone", ["License :: OSI Approved :: BSD License"]))[2] == "Classifier: BSD License"


def test_pypi_judges_every_platform_and_dbt_from_metadata_or_the_declarations_and_stops_on_a_mismatch():
    env = _env({"alpha": ("1.0", _meta("MIT")), "beta-pkg": ("2.0", _meta(None, None, ["License :: OSI Approved :: GNU General Public "
                                                                                       "License v3 (GPLv3)"])), "gamma": ("4.1", _meta("MIT"))})
    dbt_env = {"dbt-only": ("5.0", _meta("Apache-2.0")), "gamma": ("3.9", _meta("BSD-3-Clause"))}.get
    declarations = {("linux-only", "3.0"): "GPL-3.0-only", ("dbt-only", "5.0"): "Apache-2.0", ("gamma", "3.9"): "BSD-3-Clause"}
    lock = LOCK.replace("gamma==4.0", "gamma==4.1")
    rows, recorded, problems, failures = lc.pypi_packages(lock, UV, declarations, applies=lambda m: False, dbt_env=dbt_env, **env)
    assert not problems and not failures
    assert rows == [("alpha", "1.0", "MIT", "allowed"), ("beta-pkg", "2.0", "Classifier: GNU General Public License v3 (GPLv3)", "copyleft"),
                    ("linux-only", "3.0", "GPL-3.0-only", "copyleft"),          # not installed here: judged from its declaration
                    ("gamma", "4.1", "MIT", "allowed"), ("dbt-only", "5.0", "Apache-2.0", "allowed"), ("gamma", "3.9", "BSD-3-Clause", "allowed")]
    assert recorded == 1
    # without dbt's environment, its packages are judged from their declarations
    rows, recorded, problems, failures = lc.pypi_packages(lock, UV, declarations, applies=lambda m: False, **env)
    assert not problems and not failures and recorded == 3 and len(rows) == 6
    # a pin of requirements_lock.txt that applies here must be installed as locked
    _, _, problems, _ = lc.pypi_packages(LOCK, UV, declarations, applies=lambda m: False, dbt_env=dbt_env, **env)
    assert len(problems) == 1 and "gamma is locked at 4.0 but 4.1 is installed" in problems[0]
    _, _, problems, _ = lc.pypi_packages(lock, UV, declarations, applies=lambda m: True, dbt_env=dbt_env, **env)
    assert problems == ["pypi linux-only==3.0 is locked but not installed: build the environment from the lock"]


def test_pypi_declarations_must_be_complete_agree_with_the_metadata_and_be_needed():
    env = _env({"alpha": ("1.0", _meta("MIT")), "beta-pkg": ("2.0", _meta("MIT")), "gamma": ("4.0", _meta("MIT")),
                "linux-only": ("3.0", _meta("MIT"))})
    dbt_env = {"dbt-only": ("5.0", _meta("Apache-2.0")), "gamma": ("3.9", _meta("BSD-3-Clause"))}.get
    # installed here and needed, with no line: the failure prints the line to add
    _, _, problems, failures = lc.pypi_packages(LOCK, UV, {}, applies=lambda m: True, dbt_env=dbt_env, **env)
    assert not problems and sorted(failures) == sorted(
        [f"pypi linux-only==3.0 ({lc.PY_LOCK_REL}, sys_platform == 'linux') is not in every environment built from {lc.PY_LOCK_REL}, "
         f"so {lc.DECLARATIONS_REL} records what it declares: add `pypi:linux-only==3.0 | MIT`",
         f"pypi dbt-only==5.0 ({lc.DBT_LOCK_REL}) is not in every environment built from {lc.PY_LOCK_REL}, "
         f"so {lc.DECLARATIONS_REL} records what it declares: add `pypi:dbt-only==5.0 | Apache-2.0`",
         f"pypi gamma==3.9 ({lc.DBT_LOCK_REL}) is not in every environment built from {lc.PY_LOCK_REL}, "
         f"so {lc.DECLARATIONS_REL} records what it declares: add `pypi:gamma==3.9 | BSD-3-Clause`"])
    # installed nowhere here, with no line: the check cannot judge it
    _, _, problems, _ = lc.pypi_packages(LOCK, UV, {("linux-only", "3.0"): "MIT"}, applies=lambda m: True, **env)
    assert len(problems) == 2 and all("is installed in no environment here" in p for p in problems)
    # a line the metadata contradicts, and lines no pin needs
    full = {("linux-only", "3.0"): "MIT", ("dbt-only", "5.0"): "MIT", ("gamma", "3.9"): "BSD-3-Clause", ("alpha", "1.0"): "MIT",
            ("gone", "1.0"): "MIT"}
    _, _, problems, failures = lc.pypi_packages(LOCK, UV, full, applies=lambda m: True, dbt_env=dbt_env, **env)
    assert not problems and failures == [
        f"pypi dbt-only==5.0: {lc.DECLARATIONS_REL} records `MIT`, the installed metadata declares `Apache-2.0`; correct the line",
        f"pypi alpha==1.0: a declaration for a pin every environment built from {lc.PY_LOCK_REL} installs; delete the line",
        "pypi gone==1.0: a declaration for a pin no lock holds; delete the line"]


# ---- the npm lock ----------------------------------------------------------------------------------------------------------------

NPM = {"lockfileVersion": 3, "packages": {
    "": {"name": "app", "version": "0.0.0"},
    "node_modules/a": {"version": "1.0.0", "license": "MIT"},
    "node_modules/a/node_modules/@s/b": {"version": "2.0.0", "license": "GPL-3.0-or-later"},
    "node_modules/c": {"version": "3.0.0"},
    "node_modules/d": {"version": "4.0.0", "license": {"type": "MIT"}},
    "packages/linked": {"link": True, "resolved": "x"},
}}


def test_npm_reads_every_package_and_a_missing_or_old_style_licence_is_unknown():
    assert lc.npm_packages(NPM) == [("a", "1.0.0", "MIT", "allowed"), ("@s/b", "2.0.0", "GPL-3.0-or-later", "copyleft"),
                                    ("c", "3.0.0", "none", "unknown"), ("d", "4.0.0", '{"type": "MIT"}', "unknown")]


# ---- the exceptions and the verdict ----------------------------------------------------------------------------------------------

def test_the_exceptions_file_format_and_its_malformed_lines():
    got, bad = lc.read_exceptions("# c\n\npypi:Some_Pkg | LGPL-3.0-only | why\nnpm:@s/b | GPL-3.0-or-later | why\nnpm:x | MIT\n"
                                  "cargo:y | MIT | why\npypi:some-pkg | LGPL-3.0-only | again\n")
    assert got[("pypi", "some-pkg")] == ("LGPL-3.0-only", "again") and got[("npm", "@s/b")] == ("GPL-3.0-or-later", "why")
    assert len(bad) == 3 and "listed twice" in bad[-1]


def test_a_flagged_package_needs_an_exception_reviewed_for_the_licence_it_declares_now():
    rows = [("a", "1", "MIT", "allowed"), ("b", "2", "GPL-3.0-only", "copyleft"), ("c", "3", "none", "unknown")]
    lines, failures = lc.verdict("npm", rows, {})
    assert not lines and len(failures) == 2
    ok = {("npm", "b"): ("GPL-3.0-only", "reviewed"), ("npm", "c"): ("none", "MIT text, read by hand")}
    lines, failures = lc.verdict("npm", rows, ok)
    assert len(lines) == 2 and not failures
    lines, failures = lc.verdict("npm", rows, {**ok, ("npm", "b"): ("LGPL-3.0-only", "reviewed")})
    assert failures == ["npm b 2: the exception was reviewed for `LGPL-3.0-only`, the metadata now declares `GPL-3.0-only` (copyleft)"]


def test_a_stale_exception_fails():
    rows = [("a", "1", "MIT", "allowed"), ("linux-only", "3", "none", "unknown")]
    exceptions = {("pypi", "a"): ("MIT", "was flagged"), ("pypi", "gone"): ("none", "left the lock"), ("pypi", "linux-only"): ("none", "y"),
                  ("npm", "a"): ("MIT", "another ecosystem")}
    _, failures = lc.verdict("pypi", rows, exceptions)
    assert failures == ["pypi a: an exception for a package that is no longer flagged; delete the line",
                        "pypi gone: an exception for a package no lock holds any more; delete the line"]


def _tree(tmp_path, lock, npm, exceptions, declarations="", uv="", pkg_lock="packages: []\n"):
    for folder in ("web", "governance", "dbt"):
        (tmp_path / folder).mkdir(exist_ok=True)
    (tmp_path / lc.DBT_PKG_LOCK_REL).write_text(pkg_lock, encoding="utf-8")
    (tmp_path / lc.PY_LOCK_REL).write_text(lock, encoding="utf-8")
    (tmp_path / lc.DBT_LOCK_REL).write_text(uv, encoding="utf-8")
    (tmp_path / lc.DECLARATIONS_REL).write_text(declarations, encoding="utf-8")
    (tmp_path / lc.NPM_LOCK_REL).write_text(npm if isinstance(npm, str) else json.dumps(npm), encoding="utf-8")
    (tmp_path / lc.EXCEPTIONS_REL).write_text(exceptions, encoding="utf-8")
    return tmp_path


def _scan(root):
    installed = {"alpha": ("1.0", _meta("MIT"))}

    def version(name):
        if name not in installed:
            raise importlib.metadata.PackageNotFoundError(name)
        return installed[name][0]

    return lc.scan(root, metadata=lambda n: installed[n][1], version=version, applies=lambda m: True, dbt_env=lambda n: None)


def test_scan_fails_on_a_flagged_package_and_passes_with_its_exceptions(tmp_path):
    lock = "alpha==1.0 \\\n    --hash=sha256:00\n"
    failures, summaries, excepted = _scan(_tree(tmp_path, lock, NPM, ""))
    assert len(failures) == 3 and all("no reviewed exception" in f for f in failures)
    assert summaries[0].startswith("pypi: 1 locked packages judged") and summaries[2].startswith("npm: 4 locked packages judged")
    failures, _, excepted = _scan(_tree(tmp_path, lock, NPM, 'npm:@s/b | GPL-3.0-or-later | r\nnpm:c | none | r\nnpm:d | {"type": "MIT"} | r\n'))
    assert not failures and len(excepted) == 3


def test_scan_fails_closed_when_it_cannot_judge(tmp_path):
    failures, summaries, _ = _scan(_tree(tmp_path, "alpha==1.0 \\\n    --hash=sha256:00\n", "{not json", ""))
    assert failures and failures[0].startswith("cannot judge: web/package-lock.json cannot be read")
    failures, _, _ = _scan(_tree(tmp_path, "omega==9.0 \\\n    --hash=sha256:00\n", NPM, ""))
    assert failures[0].startswith("cannot judge: pypi omega==9.0 is locked but not installed")
    failures, _, _ = _scan(_tree(tmp_path, "alpha==1.0 \\\n    --hash=sha256:00\n", NPM, "", uv=UV))
    assert failures[0].startswith("cannot judge: pypi dbt-only==5.0 (dbt/uv.lock) is installed in no environment here")
    failures, _, _ = _scan(_tree(tmp_path, "alpha==1.0 \\\n    --hash=sha256:00\n", NPM, "", uv="[[package]\n"))
    assert failures[0].startswith("cannot judge: requirements_lock.txt or dbt/uv.lock cannot be read")
    (tmp_path / lc.DECLARATIONS_REL).unlink()
    assert lc.scan(tmp_path)[0][0].startswith("cannot judge: governance/licence_declarations.txt cannot be read")
    (tmp_path / lc.EXCEPTIONS_REL).unlink()
    assert lc.scan(tmp_path)[0][0].startswith("cannot judge: governance/licence_exceptions.txt cannot be read")


PKG_LOCK = "packages:\n- package: dbt-labs/dbt_utils\n  version: 1.3.0\nsha1_hash: 00\n"
LOCKED_PIN = "alpha==1.0 \\\n    --hash=sha256:00\n"
APACHE = "                                 Apache License\n                           Version 2.0, January 2004\n"


def _install(root, version="1.3.0", licence=APACHE):
    folder = root / lc.DBT_PKG_DIR_REL / "dbt_utils"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "dbt_project.yml").write_text(f"name: 'dbt_utils'\nversion: '{version}'\n", encoding="utf-8")
    if licence is not None:
        (folder / "LICENSE").write_text(licence, encoding="utf-8")


def test_a_locked_dbt_package_with_no_declaration_fails(tmp_path):
    root = _tree(tmp_path, LOCKED_PIN, NPM, 'npm:@s/b | GPL-3.0-or-later | r\nnpm:c | none | r\nnpm:d | {"type": "MIT"} | r\n', pkg_lock=PKG_LOCK)
    failures, _, _ = _scan(root)
    assert failures == ["cannot judge: dbt dbt-labs/dbt_utils==1.3.0 (dbt/package-lock.yml) is installed nowhere here and "
                        "governance/licence_declarations.txt records no declaration for it: run `dbt deps` in dbt/ and add the line the check prints, or record its licence"]
    _install(root)                                                                       # installed: the LICENSE file is read, and the line is asked for
    failures, _, _ = _scan(root)
    assert len(failures) == 1 and "has no line in governance/licence_declarations.txt: add `dbt:dbt-labs/dbt_utils==1.3.0 | " in failures[0]
    assert "its LICENSE file names Apache" in failures[0]


def test_a_dbt_package_is_judged_from_its_declaration_and_checked_against_its_license_file(tmp_path):
    exceptions = 'npm:@s/b | GPL-3.0-or-later | r\nnpm:c | none | r\nnpm:d | {"type": "MIT"} | r\n'
    root = _tree(tmp_path, LOCKED_PIN, NPM, exceptions, "dbt:dbt-labs/dbt_utils==1.3.0 | Apache-2.0\n", pkg_lock=PKG_LOCK)
    failures, summaries, _ = _scan(root)                                                  # not installed: the line is judged in its place
    assert not failures and any(s.startswith("dbt: 1 locked packages judged") and "1 of them not installed here" in s for s in summaries)
    _install(root)
    assert not _scan(root)[0]                                                             # installed: the line equals what the file names
    _install(root, licence="MIT License\n\nPermission is hereby granted\n")
    failures, _, _ = _scan(root)
    assert len(failures) == 1 and "records `Apache-2.0`, its LICENSE file names MIT" in failures[0]
    _install(root, licence=None)
    (root / lc.DBT_PKG_DIR_REL / "dbt_utils" / "LICENSE").unlink(missing_ok=True)
    assert _scan(root)[0][0].startswith("cannot judge: dbt dbt-labs/dbt_utils==1.3.0 is installed with no LICENSE file")
    _install(root, version="1.2.0")
    assert _scan(root)[0][0].startswith("cannot judge: dbt dbt-labs/dbt_utils is locked at 1.3.0 but 1.2.0 is installed")


def test_a_dbt_declaration_the_lock_does_not_need_and_a_flagged_licence_fail(tmp_path):
    exceptions = 'npm:@s/b | GPL-3.0-or-later | r\nnpm:c | none | r\nnpm:d | {"type": "MIT"} | r\n'
    failures, _, _ = _scan(_tree(tmp_path, LOCKED_PIN, NPM, exceptions, "dbt:dbt-labs/dbt_utils==1.3.0 | Apache-2.0\n"))
    assert failures == ["dbt dbt-labs/dbt_utils==1.3.0: a declaration for a package dbt/package-lock.yml does not hold; delete the line"]
    failures, _, _ = _scan(_tree(tmp_path, LOCKED_PIN, NPM, exceptions, "dbt:dbt-labs/dbt_utils==1.3.0 | GPL-3.0-only\n", pkg_lock=PKG_LOCK))
    assert failures == ["dbt dbt-labs/dbt_utils 1.3.0: `GPL-3.0-only` (copyleft) and no reviewed exception in governance/licence_exceptions.txt"]


def test_a_dbt_package_that_is_not_from_the_hub_or_a_lock_that_is_missing_stops_the_check(tmp_path):
    exceptions = 'npm:@s/b | GPL-3.0-or-later | r\nnpm:c | none | r\nnpm:d | {"type": "MIT"} | r\n'
    root = _tree(tmp_path, LOCKED_PIN, NPM, exceptions, pkg_lock="packages:\n- git: https://example.org/x.git\n  revision: abc\nsha1_hash: 00\n")
    assert _scan(root)[0][0].startswith("cannot judge: a package of dbt/package-lock.yml is not a hub package with a version")
    (root / lc.DBT_PKG_LOCK_REL).unlink()
    assert _scan(root)[0][0].startswith("cannot judge: dbt/package-lock.yml cannot be read")


def test_the_self_test_finds_every_planted_fault():
    ok, lines = lc.self_test()
    assert ok, lines
    assert lines[0] == "a clean tree passes" and sum(" is found" in ln for ln in lines) == len(lc._PLANTED_CASES) >= 11


def test_the_contract_runs_the_check_and_is_before_c27():
    src = (ROOT / "governance" / "check_contracts.py").read_text(encoding="utf-8")
    assert src.index("# C44 ") < src.index("# C45 ") < src.index("# C27 ")
    assert "_lic.self_test()" in src and "_lic.scan()" in src


# ---- the real tree ---------------------------------------------------------------------------------------------------------------

def test_the_real_exceptions_parse_and_name_only_locked_packages_with_a_reason():
    exceptions, bad = lc.read_exceptions((ROOT / lc.EXCEPTIONS_REL).read_text(encoding="utf-8"))
    assert not bad
    pins = {name for name, _, _ in lc.locked_pins((ROOT / lc.PY_LOCK_REL).read_text(encoding="utf-8"))}
    pins |= {name for name, _ in lc.uv_locked((ROOT / lc.DBT_LOCK_REL).read_text(encoding="utf-8"))}
    npm = {name for name, *_ in lc.npm_packages(json.loads((ROOT / lc.NPM_LOCK_REL).read_text(encoding="utf-8")))}
    for (eco, name), (_, reason) in exceptions.items():
        assert name in (pins if eco == "pypi" else npm), f"{eco}:{name} is in no lock"
        assert len(reason) > 40 and not re.search(r"\bTODO\b", reason), f"{eco}:{name}: give the reviewed reason"


def test_the_real_declarations_hold_exactly_the_pins_that_need_one():
    # read from the files alone, so it holds on every host: each marker pin and each dbt package not pinned plainly at its version has a line
    declarations, bad = lc.read_declarations((ROOT / lc.DECLARATIONS_REL).read_text(encoding="utf-8"))
    assert not bad
    pins = lc.locked_pins((ROOT / lc.PY_LOCK_REL).read_text(encoding="utf-8"))
    plain = {(name, ver) for name, ver, marker in pins if not marker}
    needed = {(name, ver) for name, ver, marker in pins if marker}
    needed |= set(lc.uv_locked((ROOT / lc.DBT_LOCK_REL).read_text(encoding="utf-8"))) - plain
    assert {k for k in declarations if not k[0].startswith("dbt:")} == needed
    locked, problems = lc.dbt_locked((ROOT / lc.DBT_PKG_LOCK_REL).read_text(encoding="utf-8"))    # every locked dbt package has its line, and only those
    assert not problems and {k for k in declarations if k[0].startswith("dbt:")} == {("dbt:" + n, v) for n, v in locked}
    assert any(marker and "linux" in marker for *_, marker in pins), "the lock holds a Linux-only pin, which this file must cover"
