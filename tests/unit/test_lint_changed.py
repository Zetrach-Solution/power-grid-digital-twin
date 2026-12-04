"""The defect-rules check on changed files (governance/lint_changed.py): it bites, and the change under test passes it.

The first two tests prove the check still finds a defect and still passes a clean file, so it cannot go quiet by looking at nothing. The
third is the pull-request check: every Python file this change touches holds none of the defect rules. On a pull request the workflow
checks out the full history, so `origin/main` exists; off a pull request with no such base the test skips and says why, and inside GitHub
Actions a missing base is a failure, not a skip. The format half is held the same way: a changed file under a package of FORMATTED, or
named in it, must be in `ruff format`'s form; every entry exists and stays wholly in that form, and the list only grows against
origin/main; every sha .git-blame-ignore-revs lists is a commit of the repository (a shallow checkout that lacks one skips). A fixture
repository proves that a head leaving a file of a formatted package outside that form fails the gate.
"""

import ast
import json
import os
import re
import subprocess
import sys
import tomllib

import pytest

from governance import lint_changed

BAD = "import os\n\n\ndef f(x=[]):\n    try:\n        return y\n    except:\n        pass\n"
GOOD = "def f(x=None):\n    return x\n"


def test_a_file_with_defects_is_refused_and_every_rule_of_the_list_is_in_force(tmp_path):
    p = tmp_path / "bad.py"
    p.write_text(BAD, newline=chr(10))
    n, text = lint_changed.run_ruff([str(p)])
    assert n >= 4, text  # F401 os, B006 x=[], F821 y, E722 bare except
    for code in ("F401", "B006", "F821", "E722"):
        assert code in text


def test_a_clean_file_passes_and_no_files_pass(tmp_path):
    p = tmp_path / "good.py"
    p.write_text(GOOD, newline=chr(10))
    assert lint_changed.run_ruff([str(p)])[0] == 0
    assert lint_changed.run_ruff([])[0] == 0


def test_the_rule_list_names_the_nine_defect_rules():
    assert sorted(lint_changed.DEFECT_RULES.split(",")) == sorted("F821 F811 F841 E722 B006 B008 B023 B904 F401".split())


def test_the_held_families_are_in_force_and_up040_stays_off(tmp_path):
    p = tmp_path / "style.py"
    p.write_text("# -*- coding: utf-8 -*-\nimport sys\nimport os\n\nAlias = int\nprint(os, sys, Alias)\n", newline=chr(10))
    n, text = lint_changed.run_ruff([str(p)])
    assert "I001" in text and "UP009" in text, text
    assert "UP040" not in text and "UP047" not in text
    assert sorted(lint_changed.HELD_FAMILIES.split(",")) == ["B", "I", "TID251", "UP"]


def _exempt():
    """The exact per-file ignores of pyproject.toml: the files Zetrach-Solution/power-grid-dt-history#1943 left."""
    conf = tomllib.loads((lint_changed.REPO / "pyproject.toml").read_text(encoding="utf-8"))
    return dict(conf["tool"]["ruff"]["lint"]["per-file-ignores"])


def test_each_exempt_file_still_holds_exactly_the_codes_it_is_excused():
    """A line that names a code its file no longer holds fails here, so the exemptions only shrink: delete the line, or the code, with the fix."""
    exempt = _exempt()
    assert exempt and all("*" not in f for f in exempt), exempt
    done = subprocess.run(
        [sys.executable, "-m", "ruff", "check", "--select", lint_changed.HELD_FAMILIES, "--ignore", lint_changed.OFF,
         "--config", "lint.per-file-ignores = {}", "--no-cache", "--output-format", "json", *exempt],
        cwd=lint_changed.REPO, capture_output=True, text=True, encoding="utf-8",
    )
    assert done.returncode in (0, 1), done.stderr
    found = {}
    for v in json.loads(done.stdout or "[]"):
        rel = os.path.relpath(v["filename"], lint_changed.REPO).replace(os.sep, "/")
        found.setdefault(rel, set()).add(v["code"])
    assert {f: sorted(c) for f, c in found.items()} == {f: sorted(c) for f, c in exempt.items()}


def test_the_python_files_this_change_touches_hold_no_defect_rule():
    base = "origin/main"
    have = subprocess.run(["git", "rev-parse", "--verify", "--quiet", base], cwd=lint_changed.REPO, capture_output=True).returncode == 0
    if not have:
        if os.environ.get("GITHUB_ACTIONS") == "true":
            pytest.fail("no origin/main in a workflow run: the checkout must fetch the history (fetch-depth: 0)")
        pytest.skip("no origin/main here, so there is no base to diff against")
    files = lint_changed.changed_files(base)
    n, text = lint_changed.run_ruff(files)
    assert n == 0, text
    m, unformatted = lint_changed.run_format(lint_changed.formatted(files))
    assert m == 0, unformatted


def test_a_file_out_of_the_formatters_form_is_refused_and_one_in_it_passes(tmp_path):
    loose, tight = tmp_path / "loose.py", tmp_path / "tight.py"
    loose.write_text("x=( 1 ,)\n", newline=chr(10))
    tight.write_text("x = (1,)\n", newline=chr(10))
    n, text = lint_changed.run_format([str(loose), str(tight)])
    assert n == 1 and "loose.py" in text and "tight.py" not in text, text
    assert lint_changed.run_format([str(tight)])[0] == 0
    assert lint_changed.run_format([])[0] == 0


def _git_repo(root, files):
    """A one-branch repository at `root`: `files` committed on branch `base`, then the branch `head` checked out from it."""
    def git(*args):
        done = subprocess.run(["git", "-c", "core.autocrlf=false", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=root,
                              capture_output=True, text=True, encoding="utf-8")
        assert done.returncode == 0, done.stderr
    git("init", "-q", "-b", "base")
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, newline=chr(10))
    git("add", "-A")
    git("commit", "-q", "-m", "base")
    git("checkout", "-q", "-b", "head")
    return git


def test_a_head_that_leaves_a_formatted_package_unformatted_fails_the_gate(tmp_path, monkeypatch, capsys):
    """Zetrach-Solution/power-grid-dt-history#1999: Zetrach-Solution/power-grid-dt-history#1996 committed three files of orchestration/dags/, a formatted package, outside ruff format's form. The gate run against the
    base refuses that head and names the file; a file outside every formatted package is not held to the format, and a formatted head is clean."""
    git = _git_repo(tmp_path, {"pkg/a.py": "x = (1,)\n", "loose/b.py": "y = 2\n"})
    monkeypatch.setattr(lint_changed, "REPO", tmp_path)
    monkeypatch.setattr(lint_changed, "FORMATTED", ("pkg/",))
    (tmp_path / "loose" / "b.py").write_text("y=( 2 ,)\n", newline=chr(10))
    git("commit", "-q", "-am", "outside the package")

    def gate():
        rc = lint_changed.main(["--base", "base"])
        return rc, capsys.readouterr()

    rc, out = gate()
    assert rc == 0, out
    (tmp_path / "pkg" / "a.py").write_text("x=( 1 ,)  # a trailing comment\n", newline=chr(10))
    git("commit", "-q", "-am", "inside the package")
    rc, out = gate()
    assert rc == 1, out
    assert "a.py: not in ruff format's form" in out.out and "b.py" not in out.out, out
    (tmp_path / "pkg" / "a.py").write_text("x = (1,)  # a trailing comment\n", newline=chr(10))
    git("commit", "-q", "-am", "formatted")
    rc, out = gate()
    assert rc == 0, out


def test_only_a_file_under_a_formatted_package_or_named_in_the_list_is_held_to_the_format():
    entries = lint_changed.FORMATTED
    assert entries and all("\\" not in p and (p.endswith("/") or p.endswith(".py")) for p in entries), entries
    assert len(set(entries)) == len(entries), "an entry is listed twice"
    pkg = next(p for p in entries if p.endswith("/"))
    one = next(p for p in entries if p.endswith(".py"))
    inside, backslashed = pkg + "x.py", (pkg + "routes/y.py").replace("/", "\\")
    sibling, elsewhere = pkg.rstrip("/") + "_other/z.py", "pipelines/w.py"
    named, beside = one.replace("/", "\\"), one.rsplit("/", 1)[0] + "/other.py"
    assert lint_changed.formatted([inside, backslashed, sibling, elsewhere, named, beside]) == [inside, backslashed, named]


def test_every_formatted_entry_exists():
    missing = [p for p in lint_changed.FORMATTED if not (lint_changed.REPO / p).exists()]
    assert not missing, "in FORMATTED but not in the tree: " + ", ".join(missing)


def _formatted_on(ref):
    """FORMATTED as governance/lint_changed.py has it at `ref`, read from the source (None when the file or the name is not there)."""
    done = subprocess.run(["git", "show", ref + ":governance/lint_changed.py"], cwd=lint_changed.REPO, capture_output=True, text=True, encoding="utf-8")
    if done.returncode != 0:
        return None
    for node in ast.parse(done.stdout).body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "FORMATTED" for t in node.targets):
            return ast.literal_eval(node.value)
    return None


def test_the_formatted_list_only_grows_against_main():
    base = "origin/main"
    have = subprocess.run(["git", "rev-parse", "--verify", "--quiet", base], cwd=lint_changed.REPO, capture_output=True).returncode == 0
    if not have:
        if os.environ.get("GITHUB_ACTIONS") == "true":
            pytest.fail("no origin/main in a workflow run: the checkout must fetch the history (fetch-depth: 0)")
        pytest.skip("no origin/main here, so there is no earlier list to compare with")
    was = _formatted_on(base)
    if was is None:
        pytest.skip("main has no FORMATTED in governance/lint_changed.py")
    now = lint_changed.FORMATTED
    packages = tuple(p for p in now if p.endswith("/"))
    # An entry of main's list stays held: by itself, by a package that now holds it, or it left the tree.
    gone = [p for p in was if p not in now and not p.startswith(packages) and (lint_changed.REPO / p).exists()]
    assert not gone, "dropped from FORMATTED: " + ", ".join(gone)


def _blame_ignored():
    """The shas .git-blame-ignore-revs lists (every line that is neither blank nor a comment)."""
    lines = (lint_changed.REPO / ".git-blame-ignore-revs").read_text(encoding="utf-8").splitlines()
    return [ln.strip() for ln in lines if ln.strip() and not ln.lstrip().startswith("#")]


def test_every_formatted_package_is_wholly_in_the_formatters_form_and_blame_lists_only_full_shas():
    n, text = lint_changed.run_format(list(lint_changed.FORMATTED))
    assert n == 0, text
    shas = _blame_ignored()
    assert all(re.fullmatch(r"[0-9a-f]{40}", s) for s in shas), shas   # empty since the cut-over: the old ones are in the archive


def test_every_commit_blame_skips_is_a_commit_of_this_repository():
    """A listed sha that names no commit here (the formatting commit was rewritten by a squash or a rebase) fails. Only a shallow
    checkout, which may lack the object, skips; anywhere else a sha that does not resolve is a failure."""
    def git(*args):
        return subprocess.run(["git", *args], cwd=lint_changed.REPO, capture_output=True, text=True, encoding="utf-8")

    absent = [s for s in _blame_ignored() if git("rev-parse", "--verify", "--quiet", s + "^{commit}").returncode != 0]
    if absent and git("rev-parse", "--is-shallow-repository").stdout.strip() == "true":
        pytest.skip("a shallow checkout lacks commit(s) " + ", ".join(absent) + ", so whether they exist cannot be told here")
    assert not absent, "listed in .git-blame-ignore-revs but not a commit of this repository: " + ", ".join(absent)
