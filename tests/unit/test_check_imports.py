"""The import probe (governance/check_imports.py) runs imports and nothing else (IWA-91).

Until 2026-09-11 it also ran the statements between imports, so the "imports
resolve" gate wrote a table comment and fetched fit-portal.go.jp every time it
ran ingest_fit_setsubi_national.py's header. These tests pin the probe to imports,
and prove it still fails on an import that does not resolve.
"""
import importlib
import pathlib
import subprocess
import sys

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "governance"))
import check_imports as c  # noqa: E402


def test_the_probe_keeps_only_imports():
    src = ("import os\nx = os.getcwd()\nprint('side effect')\nfrom pathlib import Path\n"
           "open('f', 'w').write('x')\nfor i in range(3): pass\nimport json\n")
    kept = c.prologue(src).body
    assert [type(n).__name__ for n in kept] == ["Import", "ImportFrom", "Import"]


def test_imports_after_a_loop_are_still_probed():
    # The old probe stopped at the first loop, so these went unchecked.
    kept = c.prologue("import os\nfor i in range(2): pass\nimport json\n").body
    assert len(kept) == 2


def _probe(tmp_path, body):
    f = tmp_path / "mod.py"
    f.write_text(body, encoding="utf-8")
    return subprocess.run([sys.executable, str(REPO / "governance" / "check_imports.py"), "--one", str(f)],
                          cwd=REPO, capture_output=True, text=True, encoding="utf-8", errors="replace")


def test_a_side_effect_between_imports_does_not_run(tmp_path):
    marker = tmp_path / "ran.txt"
    r = _probe(tmp_path, f"import os\nopen({str(marker)!r}, 'w').write('x')\nimport json\n")
    assert r.returncode == 0, r.stderr
    assert not marker.exists()


def test_an_unresolvable_import_still_fails(tmp_path):
    # Negative control: a probe that runs less must not start passing broken files.
    r = _probe(tmp_path, "import os\nimport no_such_module_iwa91\n")
    assert r.returncode != 0 and "no_such_module_iwa91" in r.stderr


def test_the_repository_packages_resolve_without_path_setup(tmp_path):
    r = _probe(tmp_path, "from dt import db\n")
    assert r.returncode == 0, r.stderr


def test_importing_the_fit_ingest_touches_neither_network_nor_database(monkeypatch):
    import requests

    from dt import db
    monkeypatch.setattr(requests, "Session", lambda *a, **k: pytest.fail("network at import"))
    monkeypatch.setattr(db, "psql", lambda *a, **k: pytest.fail("database at import"))
    monkeypatch.setattr(pathlib.Path, "mkdir", lambda *a, **k: pytest.fail("directory created at import"))
    sys.modules.pop("dt.ingest.ingest_fit_setsubi_national", None)
    mod = importlib.import_module("dt.ingest.ingest_fit_setsubi_national")
    assert callable(mod.main)
