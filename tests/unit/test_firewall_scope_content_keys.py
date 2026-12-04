"""The firewall's per-process caches are keyed on content, never on a path: a read planted after a first audit, in the same process and
in the same file, is still found by the next audit, and taking it out again clears it. The same holds for the dbt project's YAML: a
declaration added after a first read is seen by the next one, and no caller can change what the next one reads."""
import pathlib
import shutil
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "governance"))
import firewall_scope as fw  # noqa: E402
import yaml  # noqa: E402

STEM = "_planted_content_keys"
CLEAN = "X = 1\n"
# One read of each kind the caches touch: a file built from parts (_assembled_paths_of), a table in the module's text, and an import
# that brings a validation module into the closure (_imported_names).
PLANTED = (CLEAN
           + "import pathlib\nROOT = pathlib.Path(__file__).resolve().parents[1]\n"
           + "D = ROOT / 'artifacts' / 'fit' / 'out' / 'pv1_accuracy_fy2024.csv'\n"
           + "Q = 'SELECT * FROM validation.flow_lt_truth'\n"
           + "from dt.validate import coverage_reconcile\n")


def _audit_with(planted, monkeypatch):
    real = fw._index

    def index():
        idx = real()
        idx[STEM] = planted
        return idx
    monkeypatch.setattr(fw, "_index", index)
    monkeypatch.setattr(fw, "ENTRY", list(fw.ENTRY) + [f"dt/{STEM}.py"])
    v, _, closure, _ = fw.audit()
    monkeypatch.undo()
    assert STEM in closure, "the plant is not in the closure: the check looked at nothing"
    return sorted(v), closure


def test_a_read_planted_after_a_first_audit_is_found_and_its_removal_is_seen(monkeypatch, tmp_path):
    planted = tmp_path / f"{STEM}.py"
    planted.write_text(CLEAN, encoding="utf-8")
    first, closure = _audit_with(planted, monkeypatch)
    assert first == [] and "dt.validate.coverage_reconcile" not in closure

    planted.write_text(PLANTED, encoding="utf-8")                          # the same path, rewritten in the same process
    second, closure = _audit_with(planted, monkeypatch)
    assert (STEM, "artifacts/fit/out/pv1_accuracy_fy2024.csv") in second
    assert (STEM, "validation.flow_lt_truth") in second
    assert "dt.validate.coverage_reconcile" in closure
    assert ("dt.validate.coverage_reconcile", "public_data.meti_demand_stats") in second

    planted.write_text(CLEAN, encoding="utf-8")                            # and taken out again
    third, closure = _audit_with(planted, monkeypatch)
    assert third == [] and "dt.validate.coverage_reconcile" not in closure


def test_a_dbt_declaration_added_after_a_first_read_is_seen(tmp_path):
    proj = tmp_path / "dbt"
    shutil.copytree(fw.DBT_DIR, proj, ignore=shutil.ignore_patterns(".venv", "target", "logs", "dbt_packages", "__pycache__"))
    first = fw._dbt_project(proj)
    assert not first["problems"] and first["views"] and "st_content_keys.view" not in first["views"]

    grants = proj / "grants.yml"
    doc = yaml.safe_load(grants.read_text(encoding="utf-8"))
    doc["views_by_migration"]["999"] = {"st_content_keys.view": {"from": "staging.st_content_keys"}}
    grants.write_text(yaml.safe_dump(doc), encoding="utf-8")
    sources = proj / "models" / "sources_inputs.yml"                       # ends inside its sources list: one more source
    sources.write_text(sources.read_text(encoding="utf-8")
                       + "  - name: st_content_keys\n    schema: staging\n    tables:\n      - name: added\n", encoding="utf-8")
    second = fw._dbt_project(proj)
    assert second["views"] == {**first["views"], "st_content_keys.view": "staging.st_content_keys"}
    assert second["sources"] == {**first["sources"], ("st_content_keys", "added"): "staging.added"}


def test_a_caller_cannot_change_what_the_next_reader_of_a_yaml_text_gets():
    text = "a: [1, 2]\nb: {c: d}\n"
    first = fw._yaml_safe_load(text)
    first["a"].append(3)
    first["b"]["c"] = "changed"
    assert fw._yaml_safe_load(text) == {"a": [1, 2], "b": {"c": "d"}}


def test_the_import_cache_keeps_the_package_in_its_key():
    """The same text in two packages resolves its relative imports to two different sets of names."""
    text = "from . import x\nfrom .y import z\n"
    assert fw._imported_names(text, "a.b") >= {"a.b.x", "a.b.y.z"}
    assert fw._imported_names(text, "c") >= {"c.x", "c.y.z"}
    assert not {n for n in fw._imported_names(text, "c") if n.startswith("a.")}


def test_the_path_cache_keeps_the_roots_in_its_key():
    """The same text read with two sets of roots gives each set its own answer: a path under `docs` counts only where `docs` is a
    root."""
    text = "import pathlib\nROOT = pathlib.Path(__file__).resolve().parents[1]\nP = ROOT / 'docs' / 'planted_note.md'\n"
    with_docs = {p for p, _ in fw._assembled_paths(text, ("data", "docs"))}
    without_docs = {p for p, _ in fw._assembled_paths(text, ("data", "artifacts"))}
    assert any(p.startswith("docs/") for p in with_docs)
    assert not any(p.startswith("docs/") for p in without_docs)


def test_clear_caches_forgets_every_cached_result():
    fw._imported_names("import os\n", "pkg")
    fw._yaml_safe_load("a: 1\n")
    fw._assembled_paths("X = 1\n", ("data",))
    fw.clear_caches()
    assert all(c.cache_info().currsize == 0 for c in (fw._assembled_paths_of, fw._imported_names, fw._yaml_parsed))
