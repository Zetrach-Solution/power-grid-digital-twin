"""The guard of the result judges a pull request with code and data taken from main (pull_request_target). Whatever that job executes or reads to decide must carry a
code-owner review for the project lead (decision 0048), or an agent could change how the guard judges and the next pull request would be judged by the changed code.
This test derives that input closure the way C17 derives its own, from the files themselves, and fails when it is not all in `code_owner_review` (so CODEOWNERS).

requirements_lock.txt is left out on purpose: the dependency audit covers it, and owning it would put every Dependabot pull request in front of the project lead."""
import ast
import pathlib
import re

import yaml

REPO = pathlib.Path(__file__).resolve().parents[2]
WORKFLOW = ".github/workflows/guard_diff.yml"
ENTRY = "governance/guard_diff.py"
CHECKER = "governance/firewall_scope.py"      # C17 runs it over the tree under judgement
LEFT_OUT = {"requirements_lock.txt"}
# roles.yaml is named in guard_diff.py but read only at a base that has no guarded_paths.yaml (a base from before the split); while the base has it, the guard classifies by
# guarded_paths.yaml alone (guard_diff.guard_only_policy; tests/unit/test_guard_diff.py pins that no roles.yaml change moves a verdict). Owning it would send about one review a day
# (24 commits in 30 days) to the project lead for a file that cannot change the guard.
FALLBACK_ONLY = {"governance/policies/roles.yaml"}


def _owned():
    pol = yaml.safe_load((REPO / "governance" / "policies" / "roles.yaml").read_text(encoding="utf-8"))
    return set(pol["code_owner_review"])


def _text(rel):
    return (REPO / rel).read_text(encoding="utf-8")


def governance_imports(rel):
    """The governance/ modules a file imports (a module `x` that exists as governance/x.py), followed transitively."""
    seen, todo = set(), [rel]
    while todo:
        cur = todo.pop()
        for node in ast.walk(ast.parse(_text(cur))):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""] if isinstance(node, ast.ImportFrom) else []
            for n in names:
                p = f"governance/{n.split('.')[0]}.py"
                if (REPO / p).is_file() and p not in seen:
                    seen.add(p)
                    todo.append(p)
    return seen


def repo_paths_named(rel):
    """The tracked-looking repository paths a module names in its string constants (policy files, the checker it runs)."""
    out = set()
    for node in ast.walk(ast.parse(_text(rel))):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and re.fullmatch(r"(governance|\.github)/[\w./-]+\.(py|yaml|yml)", node.value):
            if (REPO / node.value).is_file():
                out.add(node.value)
    return out


def local_actions(rel):
    """The composite actions a workflow (or an action) uses from this repository, as the files that define them."""
    out, todo = set(), [rel]
    while todo:
        cur = todo.pop()
        for m in re.finditer(r"uses:\s*\./(\.github/actions/[\w.-]+)", _text(cur)):
            f = f"{m.group(1)}/action.yml"
            if f not in out:
                out.add(f)
                todo.append(f)
    return out


SCRIPT = re.compile(r"(?:orchestration|governance|\.github|scripts)[\/][\w.\/-]+?\.(?:ps1|py|sh)")


def scripts_run(rel):
    """The repository scripts a workflow or an action names in its `run:` blocks (a PowerShell path with backslashes or `governance/guard_diff.py`), as paths with forward slashes."""
    out = set()
    for m in SCRIPT.finditer(_text(rel)):
        p = m.group(0).replace("\\", "/")
        if (REPO / p).is_file():
            out.add(p)
    return out


def engine_registration(checker):
    """What C17's run of the checker executes in the tree it audits: the dt modules the checker imports (followed through dt), the __init__.py of each package on the way,
    and the directory the registry reads its engines from (ENGINES_DIR = ROOT / "conf" / ...)."""
    mods, todo = set(), []
    for node in ast.walk(ast.parse(_text(checker))):
        if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("dt."):
            todo += [f"{node.module.replace('.', '/')}/{a.name}.py" for a in node.names] + [f"{node.module.replace('.', '/')}.py"]
    while todo:
        cur = todo.pop()
        if cur in mods or not (REPO / cur).is_file():
            continue
        mods.add(cur)
        for node in ast.walk(ast.parse(_text(cur))):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""] if isinstance(node, ast.ImportFrom) else []
            todo += [f"{n.replace('.', '/')}.py" for n in names if n.startswith("dt.")]
            if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("dt."):
                todo += [f"{node.module.replace('.', '/')}/{a.name}.py" for a in node.names]
    out = set(mods)
    for m in mods:
        parts = m.split("/")[:-1]
        out |= {"/".join(parts[:i]) + "/__init__.py" for i in range(1, len(parts) + 1) if (REPO / "/".join(parts[:i]) / "__init__.py").is_file()}
    src = "".join(_text(m) for m in mods)
    d = re.search(r'ENGINES_DIR\s*=\s*ROOT((?:\s*/\s*"[\w.-]+")+)', src)
    if d:
        folder = "/".join(re.findall(r'"([\w.-]+)"', d.group(1)))
        out.add(folder + "/")
        out |= engine_entry_points(folder)
    return out


def _packages_of(dotted, include_self):
    """The __init__.py of each package above `dotted` (and of `dotted` itself when it is a package), as repository paths: importing a.b.c runs a/__init__.py and a/b/__init__.py."""
    parts = dotted.split(".")
    out = set()
    for i in range(1, len(parts) + (1 if include_self else 0)):
        f = "/".join(parts[:i]) + "/__init__.py"
        if (REPO / f).is_file():
            out.add(f)
    return out


def engine_entry_points(folder):
    """What registry._entry() imports for each engine file in `folder`: the entry_point module (load_entry_class) and the packages above it, and the packages above `module`
    (find_spec imports the parents). The residual, named here so nobody has to find it: what the entry module itself imports (the estimate package, v6_5) executes too; it is
    class-claims engine code, which the guard of the result judges as it judges any engine change."""
    out = set()
    for y in sorted((REPO / folder).glob("*.yaml")):
        doc = yaml.safe_load(y.read_text(encoding="utf-8"))
        mod = str(doc["entry_point"]).partition(":")[0]
        f = mod.replace(".", "/") + ".py"
        assert (REPO / f).is_file(), f"{y.name}: entry_point module {mod} is not a file here"
        out |= {f} | _packages_of(mod, False) | _packages_of(str(doc["module"]), False)
    return out


def covered(path, owned):
    return path in owned or any(o.endswith("/") and path.startswith(o) for o in owned)


def closure():
    mods = {ENTRY} | governance_imports(ENTRY)
    named = set().union(*(repo_paths_named(m) for m in mods))
    runs = set().union(*(scripts_run(f) for f in [WORKFLOW, *local_actions(WORKFLOW)]))
    return ({WORKFLOW} | mods | named | local_actions(WORKFLOW) | runs | engine_registration(CHECKER)) - FALLBACK_ONLY


def test_the_closure_is_derived_from_the_files_and_is_not_empty():
    c = closure()
    assert {WORKFLOW, ENTRY, "governance/policy.py", "governance/policies/guarded_paths.yaml",
            "governance/firewall_scope.py", ".github/actions/setup-pgdt/action.yml", "orchestration/setup_pgdt_env.ps1", "dt/__init__.py", "dt/engine/__init__.py",
            "dt/engine/registry.py", "dt/engine/interface.py", "conf/model/engines/", "dt/engine/estimate/__init__.py",
            "dt/engine/estimate/national_estimate.py"} <= c, sorted(c)


def test_everything_the_guard_job_runs_or_reads_has_a_code_owner_review():
    owned = _owned()
    missing = sorted(p for p in closure() if not covered(p, owned))
    assert not missing, ("the guard of the result runs or reads these from main but code_owner_review (governance/policies/roles.yaml, then "
                         f"`governance/policy.py --codeowners > .github/CODEOWNERS`) does not name them: {missing}")


def test_a_new_governance_import_or_local_action_the_list_lacks_is_caught(monkeypatch):
    real = _text

    def fake(rel):
        t = real(rel)
        if rel == ENTRY:
            t += "\nimport as_app\n"
        if rel == WORKFLOW:
            t += "\n      - uses: ./.github/actions/setup-pgdt\n"
        return t
    monkeypatch.setitem(globals(), "_text", fake)
    assert "governance/as_app.py" in closure() and "governance/as_app.py" not in _owned()   # the drift the second test would report


def test_the_lock_file_and_roles_yaml_are_deliberately_not_in_the_list():
    assert not ((LEFT_OUT | FALLBACK_ONLY) & _owned())
    assert not ((LEFT_OUT | FALLBACK_ONLY) & closure())
    src = _text(ENTRY)
    assert 'guard_only_policy(guarded)' in src and src.index('guard_only_policy(guarded)') < src.index('{ROLES}')     # roles.yaml is only the fallback branch


def test_no_document_states_how_many_files_the_list_holds_it_points_at_the_list():
    """A count written in prose goes stale the day the list changes; the documents name `code_owner_review` in roles.yaml, the one place the list is."""
    count = re.compile(r"\b(?:six|seven|eight|nine|ten|eleven|twelve|thirteen|\d+) (?:authority |gate |code-owner |CODEOWNERS )?(?:files|entries|lines)\b", re.I)
    for rel in ("docs/charter/standing_orders.md", "docs/charter/PROJECT_CHARTER.md", "docs/decisions/0048-the-owners-check-is-removed.md", "RUNBOOK.md"):
        for n, line in enumerate(_text(rel).splitlines(), 1):
            if "code_owner_review" in line or "CODEOWNERS" in line or "code-owner" in line:
                assert not count.search(line), f"{rel}:{n}: {line[:120]}"
    assert "code_owner_review" in _text("docs/charter/standing_orders.md")


def test_the_registry_of_the_tree_under_audit_is_read_from_that_tree_or_the_run_fails_closed(monkeypatch, tmp_path):
    """With the tree root appended last an installed `dt` (an editable dev venv) wins over the tree's own: both C17 runs would compare one registry with itself."""
    import importlib.util
    import sys
    spec = importlib.util.spec_from_file_location("firewall_scope_under_test", REPO / "governance" / "firewall_scope.py")
    fw = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fw)
    monkeypatch.setattr(sys, "path", list(sys.path))
    monkeypatch.setattr(fw, "ROOT", tmp_path)                                   # a tree that is not where the imported dt lives
    modules, problems = fw.registered_engine_modules()
    assert not modules and any("fail closed" in p and "not the one under" in p for p in problems), problems
    monkeypatch.setattr(fw, "ROOT", REPO)                                       # the tree the dt package belongs to: read as before
    modules, problems = fw.registered_engine_modules()
    assert modules and not problems, problems


def test_a_new_engine_yaml_naming_an_unowned_module_is_caught(monkeypatch, tmp_path):
    """The path the derivation adds for an engine entry: a registered engine whose entry_point module the list does not own fails the ownership test."""
    for rel, text in {"conf/model/engines/evil.yaml": "id: evil\nentry_point: dt.engine.evil.entry:Evil\nmodule: dt.engine.evil\n",
                      "dt/__init__.py": "", "dt/engine/__init__.py": "", "dt/engine/evil/__init__.py": "", "dt/engine/evil/entry.py": "class Evil: pass\n"}.items():
        f = tmp_path / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")
    monkeypatch.setitem(globals(), "REPO", tmp_path)
    found = engine_entry_points("conf/model/engines")
    assert {"dt/engine/evil/entry.py", "dt/engine/evil/__init__.py", "dt/engine/__init__.py", "dt/__init__.py"} <= found, sorted(found)
    monkeypatch.setitem(globals(), "REPO", pathlib.Path(__file__).resolve().parents[2])
    assert not all(covered(p, _owned()) for p in found)            # the real list does not own an engine nobody registered here
