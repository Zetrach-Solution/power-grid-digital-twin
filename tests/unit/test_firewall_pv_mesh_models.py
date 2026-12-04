"""C17 follows the residential PV allocation's three dbt models (migrate_066) to exactly the base relations they read.

The C17 self-test proves the dbt following on fixtures; this file pins what it finds on the real project for the three producers that
TABLE_PROVENANCE names "dbt:<model>": the six public inputs of the PV chain, split by model as they are, with nothing undeclared. It also
pins that the three models are in the form C17 reads without a gap: every Jinja block is a literal source() or ref() call, or the project
macro fit_label with a literal key, and no model has a pre_hook or post_hook. So a source built at run time, a dotted or unknown call, or
a hook cannot hide in them. Offline: it reads files only."""
import pathlib
import re
import sys

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "governance"))
import firewall_scope as fw  # noqa: E402

# model -> (the base relations it reads itself, the views of dbt/grants.yml it reads through, the models it refs)
EXPECTED = {
    "fit_pv_city_solar": ({"public_data.fit_b_city", "staging.fit_city_xwalk"}, {"canonical.v_fit_city_xwalk"}, set()),
    "mesh_city_map": ({"canonical.mesh_grid", "public_data.admin_boundaries"}, set(), set()),
    "pv_mesh_1km": ({"public_data.census_mesh_1km", "public_data.census_dwelling_mesh_1km"}, set(),
                    {"dbt:mesh_city_map", "dbt:fit_pv_city_solar"}),
}
PV_CHAIN_INPUTS = {"public_data.fit_b_city", "staging.fit_city_xwalk", "canonical.mesh_grid", "public_data.admin_boundaries",
                   "public_data.census_mesh_1km", "public_data.census_dwelling_mesh_1km"}
TARGETS = {"staging.fit_pv_city_solar": "fit_pv_city_solar", "canonical.mesh_city_map": "mesh_city_map",
           "public_data.pv_mesh_1km": "pv_mesh_1km"}
LITERAL_BLOCK = re.compile(r"""\{\{\s*(?:source\(\s*'\w+'\s*,\s*'\w+'\s*\)|ref\(\s*'\w+'\s*\)|fit_label\(\s*'\w+'\s*\))\s*\}\}""")


def _producers(key):
    p = fw.TABLE_PROVENANCE[key][0]
    return set(p) if isinstance(p, tuple) else {p}


def _reads(proj, model):
    _, rels, refs, problems = fw._dbt_reads(model, proj)
    own = {t for t, m in TARGETS.items() if m == model}        # a model's text names its own target (its comments say it is that table's one writer)
    views = rels & set(proj["views"])
    return rels - views - own, views, refs, problems


def test_the_three_tables_are_declared_with_their_dbt_models():
    for table, model in TARGETS.items():
        assert _producers(table) == {f"dbt:{model}"}, (table, fw.TABLE_PROVENANCE[table])


def test_each_pv_model_reaches_exactly_its_base_relations_with_no_problem():
    proj = fw._dbt_project()
    assert proj["problems"] == []
    for model, (base, views, refs) in EXPECTED.items():
        got_base, got_views, got_refs, problems = _reads(proj, model)
        assert problems == [], (model, problems)
        assert got_base == base, (model, sorted(got_base))
        assert got_views == views, (model, sorted(got_views))
        assert got_refs == refs, (model, sorted(got_refs))
    assert proj["views"]["canonical.v_fit_city_xwalk"] == "staging.fit_city_xwalk"


def test_the_allocation_reaches_the_six_pv_chain_inputs_and_they_are_base_tables():
    proj = fw._dbt_project()
    reached, todo, seen = set(), ["pv_mesh_1km"], set()
    while todo:
        m = todo.pop()
        if m in seen:
            continue
        seen.add(m)
        base, _, refs, _ = _reads(proj, m)
        reached |= base
        todo += [r[len(fw.DBT_PREFIX):] for r in refs]
    assert seen == set(EXPECTED)
    assert reached == PV_CHAIN_INPUTS
    for table in PV_CHAIN_INPUTS:                                # each is built outside dbt, so C17 follows its own producer from here
        assert not any(str(p).startswith(fw.DBT_PREFIX) for p in _producers(table)), table
    closure, wanted, undeclared = fw.scope()
    assert {f"dbt:{m}" for m in EXPECTED} <= set(closure)
    assert PV_CHAIN_INPUTS <= set(wanted)
    assert not undeclared


def test_the_pv_models_use_only_literal_source_ref_and_fit_label_calls():
    proj = fw._dbt_project()
    for model in EXPECTED:
        text = proj["models"][model].read_text(encoding="utf-8")
        blocks = fw._DBT_JINJA_RE.findall(text)
        assert blocks, model
        assert [b for b in blocks if not LITERAL_BLOCK.fullmatch(b)] == [], model
        assert "{#" not in text and "{%" not in text, model
    body = proj["macros"]["fit_label"]                           # the one macro they call: labels as code points, no call and no relation
    assert fw._dbt_jinja_problems("fit_label", body, proj["macros"]) == []
    assert not fw._DBT_REL_RE.search(body)
    assert not re.search(r"\b(?:source|ref)\s*\(", body)


def test_the_pv_models_have_no_pre_or_post_hook():
    def hook_keys(node):
        if isinstance(node, dict):
            return [k for k in node if "hook" in str(k).replace("-", "_")] + [x for v in node.values() for x in hook_keys(v)]
        if isinstance(node, list):
            return [x for v in node for x in hook_keys(v)]
        return []
    project = yaml.safe_load((fw.DBT_DIR / "dbt_project.yml").read_text(encoding="utf-8"))
    assert hook_keys(project.get("models")) == []
    found = {}
    for folder in project.get("model-paths") or ["models"]:
        for f in sorted((fw.DBT_DIR / folder).rglob("*.yml")):
            for entry in (yaml.safe_load(f.read_text(encoding="utf-8")) or {}).get("models") or []:
                if entry.get("name") in EXPECTED:
                    assert entry["name"] not in found, entry["name"]
                    found[entry["name"]] = entry
    assert set(found) == set(EXPECTED)
    for model, entry in found.items():
        assert entry.get("config") == {"materialized": "materialized_view", "full_refresh": False}, model
        assert hook_keys(entry) == [], model
    models = fw._dbt_project()["models"]
    for model in EXPECTED:                                       # nor an in-file config() (the literal-call test refuses any other block as well)
        assert "config(" not in models[model].read_text(encoding="utf-8"), model
