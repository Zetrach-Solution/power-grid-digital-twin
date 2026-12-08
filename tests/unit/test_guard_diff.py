"""governance/guard_diff.py, the contracts job's step that judges what a pull request does to the guard of the result:
the base checker's C17 listing on both trees, the firewall_widening class's own code, and each touched checker's
self-test (SO-7 C, decision 0046)."""
import importlib.util
import json
import pathlib
import subprocess
import sys

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("guard_diff", ROOT / "governance" / "guard_diff.py")
gd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gd)

LISTING = {"closure": [f"dt/m{i}.py" for i in range(45)], "allow": {"x": ["y"]}, "allow_files": {}, "engines": {"e": "R"},
           "engine_problems": [], "inputs": [f"in{i}" for i in range(45)], "undeclared": [],
           "forbidden": [f"f{i}" for i in range(16)], "forbidden_files": [f"ff{i}" for i in range(6)]}


def _with(**kw):
    return json.dumps(dict(LISTING, **kw))


def test_an_equal_listing_passes():
    assert gd.c17_problems(_with(), _with()) == []


@pytest.mark.parametrize("head,want", [
    (_with(closure=LISTING["closure"] + ["dt/new.py"]), "reachable closure differs"),
    (_with(allow={"x": ["y", "z"]}), "ALLOW differs"),
    (_with(engines={"e": "S"}), "engine list or an engine's class differs"),
    (_with(inputs=LISTING["inputs"][1:]), "required inputs differs"),
    (_with(forbidden=LISTING["forbidden"][1:]), "FORBIDDEN is smaller"),
    (_with(forbidden_files=LISTING["forbidden_files"][1:]), "FORBIDDEN_FILES is smaller"),
    (_with(closure=["dt/a.py"]), "below its floor"),
    (json.dumps({k: v for k, v in LISTING.items() if k != "undeclared"}), "lacks undeclared"),
    ("", "could not be read"),
    ("[]", "could not be read"),
], ids=["closure", "allow", "engines", "inputs", "forbidden", "forbidden_files", "floor", "missing", "empty", "not_a_dict"])
def test_a_widening_or_an_unreadable_listing_is_red(head, want):
    assert any(want in p for p in gd.c17_problems(_with(), head)), gd.c17_problems(_with(), head)


def test_a_larger_forbidden_table_is_not_a_problem():
    assert gd.c17_problems(_with(), _with(forbidden=LISTING["forbidden"] + ["more"])) == []


POL = {"owners": ["platform", "validator"], "defaults": {"tier": "routine"},
       "paths": {"governance/": {"owner": "platform"},
                 "governance/firewall_scope.py": {"owner": "platform", "reserved": "firewall_widening", "conditional": True},
                 "docs/": {"owner": "platform"},
                 "docs/HOLDOUT_CONTRACT.md": {"owner": "validator", "reserved": "firewall_widening"},
                 "docs/fence/": {"owner": "validator", "reserved": "firewall_widening"}}}


def test_the_classs_code_changes_are_listed_and_its_documents_are_not():
    tracked = ["governance/firewall_scope.py", "governance/x.py", "docs/HOLDOUT_CONTRACT.md", "docs/fence/a.md", "docs/fence/b.json"]
    assert gd.widening_code(tracked, POL, tracked) == ["governance/firewall_scope.py", "docs/fence/b.json"]


def test_touched_checkers_are_the_governance_files_that_offer_a_self_test(tmp_path):
    (tmp_path / "governance").mkdir()
    (tmp_path / "governance" / "a.py").write_text("if '--self-test' in sys.argv: pass\n", encoding="utf-8")
    (tmp_path / "governance" / "b.py").write_text("print(1)\n", encoding="utf-8")
    changed = ["governance/a.py", "governance/b.py", "governance/gone.py", "dt/c.py"]
    assert gd.touched_checkers(changed, tmp_path) == ["governance/a.py"]


def test_each_self_test_is_run_with_no_token_in_its_environment(monkeypatch):
    monkeypatch.setenv("GH_TOKEN", "secret")
    seen = []

    def runner(argv, cwd=None, env=None, timeout=None):
        seen.append((argv[-1], "GH_TOKEN" in env))
        return subprocess.CompletedProcess(argv, 0 if "ok" in argv[1] else 1, "out", "err")
    got = gd.run_selftests(sys.executable, "/r", ["governance/ok.py", "governance/bad.py"], runner=runner)
    assert [(p, ok) for p, ok, _ in got] == [("governance/ok.py", True), ("governance/bad.py", False)]
    assert seen == [("--self-test", False), ("--self-test", False)]


@pytest.fixture
def repo(tmp_path, monkeypatch):
    def git(*a):
        return subprocess.run(["git", "-C", str(tmp_path), *a], capture_output=True, text=True, check=True).stdout.strip()
    git("init", "-q", "-b", "main")
    git("config", "user.email", "t@example.invalid")
    git("config", "user.name", "t")
    (tmp_path / "governance" / "policies").mkdir(parents=True)
    (tmp_path / "governance" / "policies" / "roles.yaml").write_text(yaml.safe_dump(POL), encoding="utf-8")
    (tmp_path / "governance" / "firewall_scope.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "governance" / "tool.py").write_text("'--self-test'\n", encoding="utf-8")
    git("add", "-A")
    git("commit", "-q", "-m", "base")
    monkeypatch.setattr(gd, "ROOT", tmp_path)
    return tmp_path, git


def _same(py, base, head):
    return _with(), _with()


def _all_pass(py, root, checkers):
    return [(c, True, "") for c in checkers]


def test_judge_passes_a_change_that_touches_no_guard(repo):
    root, git = repo
    base = git("rev-parse", "HEAD")
    (root / "docs").mkdir()
    (root / "docs" / "note.md").write_text("a\n", encoding="utf-8")
    git("add", "-A")
    git("commit", "-q", "-m", "head")
    r = gd.judge(base, "HEAD", root=root, c17=_same, selftests=_all_pass)
    assert r["ok"], r


def test_judge_is_red_on_a_widening_on_the_classs_code_and_on_a_failing_self_test(repo):
    root, git = repo
    base = git("rev-parse", "HEAD")
    (root / "governance" / "firewall_scope.py").write_text("x = 2\n", encoding="utf-8")
    (root / "governance" / "tool.py").write_text("'--self-test' # changed\n", encoding="utf-8")
    git("add", "-A")
    git("commit", "-q", "-m", "head")
    wider = lambda py, b, h: (_with(), _with(closure=LISTING["closure"] + ["dt/new.py"]))          # noqa: E731
    failing = lambda py, r, cs: [(c, False, "boom") for c in cs]                                     # noqa: E731
    r = gd.judge(base, "HEAD", root=root, c17=wider, selftests=failing)
    text = " | ".join(r["problems"])
    assert not r["ok"]
    assert "C17: the reachable closure differs" in text
    assert "governance/firewall_scope.py: code of class firewall_widening changes" in text
    assert "governance/tool.py: its self-test fails" in text


def test_judge_fails_closed_when_the_checker_did_not_run_or_the_base_cannot_be_read(repo):
    root, git = repo
    base = git("rev-parse", "HEAD")
    r = gd.judge(base, "HEAD", root=root, c17=lambda py, b, h: (None, _with()), selftests=_all_pass)
    assert not r["ok"] and "did not run on both trees" in r["problems"][0]
    r = gd.judge("0" * 40, "HEAD", root=root, c17=_same, selftests=_all_pass)
    assert not r["ok"] and "fail closed" in r["problems"][0]


def test_the_head_is_judged_by_the_bases_copy_when_it_changes_this_file(repo, monkeypatch):
    root, git = repo
    monkeypatch.setattr(gd, "__file__", str(root / "governance" / "guard_diff.py"))
    (root / "governance" / "guard_diff.py").write_text("old\n", encoding="utf-8")
    git("add", "-A")
    git("commit", "-q", "-m", "with a copy")
    base = git("rev-parse", "HEAD")
    assert gd.base_copy_differs(base) is False
    (root / "governance" / "guard_diff.py").write_text("new\n", encoding="utf-8")
    assert gd.base_copy_differs(base) is True
    assert gd.base_copy_differs(git("rev-parse", "HEAD~1")) is False        # the base has no copy: the running one judges


def test_the_driver_reads_the_real_checker_the_same_on_one_tree(tmp_path):
    """The C17 driver runs the real firewall_scope.py of this checkout and prints every field the comparison reads."""
    out = gd.c17_fields(sys.executable, ROOT)
    assert out, "the driver did not run on this checkout"
    d = json.loads(out)
    assert {k for k, _ in gd.C17_EQUAL + gd.C17_NO_SMALLER} <= set(d)
    assert gd.c17_problems(out, out) == []


def test_the_guard_diff_job_runs_this_step_against_the_pull_requests_base_from_mains_copy():
    text = (ROOT / ".github" / "workflows" / "guard_diff.yml").read_text(encoding="utf-8")
    wf = yaml.safe_load(text)
    steps = wf["jobs"]["guard-diff"]["steps"]
    step = next(s for s in steps if "guard_diff.py" in str(s.get("run", "")))
    # the base is the merge ref's first parent, the main the result was built on; the event's base.sha can be an older main
    assert step["env"]["BASE_SHA"] == "${{ steps.merged.outputs.base }}" and step["env"]["GH_TOKEN"] == ""
    assert 'git rev-parse "refs/guard/pr-merge^1"' in text and "pull_request.base.sha" not in text
    assert step["env"]["PGDT_GUARD_DIFF_REPO"] == "${{ steps.merged.outputs.tree }}" and "refs/pull/${PR}/merge" in text
    on = wf.get("on") or wf.get(True)
    assert "pull_request_target" in on and "pull_request" not in on                  # main's copy of the workflow, which a pull request cannot rewrite
    checkout = next(s for s in steps if str(s.get("uses", "")).startswith("actions/checkout"))
    assert checkout["with"]["ref"].endswith("|| github.event.repository.default_branch }}")          # main for a pull request; the merge group's base_sha in the queue (below)
    assert "head.ref" not in text and wf["permissions"] == {"contents": "read"}
    # a stale merge ref, a missing interpreter and a persisted token all fail closed or do not exist
    assert checkout["with"]["persist-credentials"] is False
    fetch = next(s for s in steps if s.get("id") == "merged")
    assert fetch["env"]["HEAD_SHA"] == "${{ github.event.pull_request.head.sha }}" and 'refs/guard/pr-merge^2' in fetch["run"] and '[ "$second" != "$HEAD_SHA" ]' in fetch["run"]
    assert "export GIT_CONFIG_KEY_0='http.https://github.com/.extraheader'" in fetch["run"] and "x-access-token:" not in str(steps[0])
    assert "unset GIT_CONFIG_COUNT GIT_CONFIG_KEY_0 GIT_CONFIG_VALUE_0 FETCH_TOKEN" in fetch["run"]          # the token leaves the environment right after the fetch
    assert "|| rc=$?" in step["run"] and step["run"].rstrip().endswith('exit "$rc"')                         # a guard diff that did not run (127) fails the job
    assert wf["jobs"]["guard-diff"]["runs-on"] == ["self-hosted", "linux", "x64", "esi"] and wf["defaults"]["run"]["shell"] == "bash"
    assert "guard_diff" not in (ROOT / ".github" / "workflows" / "gates.yml").read_text(encoding="utf-8")        # not a step a pull request could drop from gates.yml


def test_in_the_merge_queue_the_base_shas_copy_judges_the_head_sha_tree_and_fork_gate_never_runs():
    """`merge_group`: the workflow file comes from the queue's commit, so the job checks out the merge group's base_sha for the code that judges, lays out its head_sha as
    the tree guard_diff.py reads, and judges `--base <base_sha> --head <head_sha>`. `fork-gate` compares a pull request head that a merge group does not have."""
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "guard_diff.yml").read_text(encoding="utf-8"))
    on = wf.get("on") or wf.get(True)
    assert on["merge_group"] == {"types": ["checks_requested"]} and "pull_request" not in on
    job = wf["jobs"]["guard-diff"]
    steps = job["steps"]
    checkout = next(s for s in steps if str(s.get("uses", "")).startswith("actions/checkout"))
    assert checkout["with"]["ref"] == "${{ github.event_name == 'merge_group' && github.event.merge_group.base_sha || github.event.repository.default_branch }}"
    assert checkout["with"]["persist-credentials"] is False and "head_sha" not in str(checkout)             # the queue's own tree is never what is checked out to judge
    assert job["concurrency"]["group"] == "guard-diff-${{ github.event_name == 'merge_group' && github.ref || github.event.pull_request.number }}"
    head_check = steps[0]
    assert head_check["if"] == "${{ github.event_name == 'pull_request_target' }}" and "pull_request.head.repo" in str(head_check["env"])       # a merge group has no head repository
    merged = next(s for s in steps if s.get("id") == "merged")
    assert merged["env"]["MG_BASE_SHA"] == "${{ github.event.merge_group.base_sha }}" and merged["env"]["MG_HEAD_SHA"] == "${{ github.event.merge_group.head_sha }}"
    run = merged["run"]
    assert '"+${MG_HEAD_SHA}:refs/guard/pr-merge"' in run and 'git merge-base --is-ancestor "$MG_BASE_SHA" "$MG_HEAD_SHA"' in run     # the head, by its sha, descending from the base
    assert 'echo "base=$MG_BASE_SHA"' in run and 'git worktree add -q -f --detach "$wt" refs/guard/pr-merge' in run
    assert run.count("fail closed") >= 5 and 'git rev-parse "refs/guard/pr-merge^1"' in run               # a pull request still takes its base from the merge ref
    step = next(s for s in steps if "guard_diff.py" in str(s.get("run", "")))
    assert '--base "$BASE_SHA" --head "$MERGED_HEAD"' in step["run"] and step["env"]["BASE_SHA"] == "${{ steps.merged.outputs.base }}"
    assert step["env"]["MERGED_HEAD"] == "${{ steps.merged.outputs.head }}" and step["env"]["GH_TOKEN"] == ""
    # fork-gate: only a pull request has a head repository to compare, so only pull_request_target can run it
    fork = wf["jobs"]["fork-gate"]["if"]
    assert fork.startswith("${{ github.event_name == 'pull_request_target' && ") and "head.repo.full_name != github.repository" in fork
    assert wf["jobs"]["fork-gate"]["runs-on"] == "ubuntu-latest" and "merge_group" not in fork



def _split(pol):
    """`pol` split as guarded_paths.yaml will hold it: the guarded entries leave roles.yaml and go to the guard file."""
    roles = {**pol, "paths": {r: {k: v for k, v in e.items() if k not in ("reserved", "conditional")} if e.get("reserved") in ("claims", "firewall_widening") else e
                              for r, e in pol["paths"].items()}}
    guarded = {"classes": ["claims", "firewall_widening"], "approver": {"claims": "reviewer", "firewall_widening": "reviewer"},
               "paths": {r: {"class": e["reserved"], **({"conditional": True} if e.get("conditional") else {})}
                         for r, e in pol["paths"].items() if e.get("reserved") in ("claims", "firewall_widening")}}
    return roles, guarded


def test_the_split_policy_judges_the_same_firewall_widening_set_as_the_whole_one_over_the_real_tracked_paths():
    """Over this repository's own tracked paths, resolved by the same `policy.resolve` as before the split (a `tests/**/test_X.py` with no rule takes the rule of module X)."""
    import policy
    whole = policy.load()
    roles, guarded = _split(whole)
    merged = policy.merge_guarded(roles, guarded)
    tracked = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z"], capture_output=True).stdout.decode("utf-8").split("\0")
    tracked = sorted(p for p in tracked if p)
    assert len(tracked) > 1000
    assert gd.widening_code(tracked, merged, tracked) == gd.widening_code(tracked, whole, tracked)
    # a literal answer, so that a mutant inside widening_code cannot cancel out between the two sides: a test with no rule of its own takes its module's class (routed by
    # the tracked paths), a document under docs/ is not code, a claims path and an unguarded one are not widening
    probe = ["tests/unit/test_firewall_scope.py", "governance/guard_diff.py", "docs/HOLDOUT_CONTRACT.md", "docs/x.md", "dt/engine/a.py", "governance/firewall_scope.py",
             "tests/unit/test_guard_diff.py", "README.md"]
    want = ["tests/unit/test_firewall_scope.py", "governance/guard_diff.py", "governance/firewall_scope.py"]
    assert gd.widening_code(probe, merged, tracked) == want and gd.widening_code(probe, whole, tracked) == want


def test_judge_reads_a_split_base_and_fails_closed_when_the_guard_file_places_no_widening_code(repo):
    root, git = repo
    roles, guarded = _split(POL)
    (root / "governance" / "policies" / "roles.yaml").write_text(yaml.safe_dump(roles), encoding="utf-8")
    (root / "governance" / "policies" / "guarded_paths.yaml").write_text(yaml.safe_dump(guarded), encoding="utf-8")
    git("add", "-A")
    git("commit", "-q", "-m", "split")
    split_base = git("rev-parse", "HEAD")
    (root / "governance" / "firewall_scope.py").write_text("x = 2\n", encoding="utf-8")
    git("add", "-A")
    git("commit", "-q", "-m", "head")
    r = gd.judge(split_base, "HEAD", root=root, c17=_same, selftests=_all_pass)
    assert not r["ok"] and "governance/firewall_scope.py: code of class firewall_widening changes" in " | ".join(r["problems"])        # still caught after the split
    for bad in ({}, {"paths": {}}, {"classes": ["claims"], "pths": {"a/": {"class": "claims"}}}, "not a mapping"):
        (root / "governance" / "policies" / "guarded_paths.yaml").write_text(yaml.safe_dump(bad), encoding="utf-8")
        git("add", "-A")
        git("commit", "-q", "-m", "bad")
        base = git("rev-parse", "HEAD")
        (root / "docs").mkdir(exist_ok=True)
        (root / "docs" / "n.md").write_text(str(bad), encoding="utf-8")
        git("add", "-A")
        git("commit", "-q", "-m", "head")
        r = gd.judge(base, "HEAD", root=root, c17=_same, selftests=_all_pass)
        assert not r["ok"] and "fail closed" in r["problems"][0], bad


def test_the_guard_classifies_by_guarded_paths_alone_and_equals_the_whole_policy_over_the_real_tracked_paths():
    """roles.yaml is not in the guard's CODEOWNERS closure (decision 0048) because the guard does not need it: it classifies by guarded_paths.yaml alone."""
    import policy
    whole = policy.load()
    _, guarded = _split(whole)
    only = gd.guard_only_policy(guarded)
    tracked = sorted(p for p in subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z"], capture_output=True).stdout.decode("utf-8").split("\0") if p)
    assert len(tracked) > 1000
    # one known difference, and in the safe direction: roles.yaml names tests/unit/test_guard_diff.py with a rule of its own, so the whole policy never made it follow the code
    # it tests; by guarded_paths.yaml alone it does follow governance/guard_diff.py, like test_firewall_scope.py does
    assert sorted(set(gd.widening_code(tracked, only, tracked)) - set(gd.widening_code(tracked, whole, tracked))) == ["tests/unit/test_guard_diff.py"]
    assert not set(gd.widening_code(tracked, whole, tracked)) - set(gd.widening_code(tracked, only, tracked))                 # nothing the whole policy caught is lost
    probe = ["tests/unit/test_firewall_scope.py", "governance/guard_diff.py", "docs/HOLDOUT_CONTRACT.md", "docs/x.md", "dt/engine/a.py", "governance/firewall_scope.py", "README.md"]
    assert gd.widening_code(probe, only, tracked) == ["tests/unit/test_firewall_scope.py", "governance/guard_diff.py", "governance/firewall_scope.py"]


def test_a_roles_yaml_change_at_the_base_cannot_change_a_guard_verdict_while_guarded_paths_yaml_is_present(repo):
    """Whatever roles.yaml says at the base (a rule that shadows a guarded path, a reserved class stripped, a file that is not YAML, no file), the verdict is the same."""
    root, git = repo
    roles, guarded = _split(POL)
    (root / "governance" / "policies" / "guarded_paths.yaml").write_text(yaml.safe_dump(guarded), encoding="utf-8")
    variants = {
        "as it was": yaml.safe_dump(roles),
        "a more specific rule that shadows a guarded file": yaml.safe_dump(dict(roles, paths=dict(roles["paths"], **{"governance/firewall_scope.py": {"owner": "x", "tier": "routine"}}))),
        "every rule emptied": yaml.safe_dump(dict(roles, paths={})),
        "not YAML": "paths: [unclosed",
    }
    verdicts = {}
    for name, text in variants.items():
        (root / "governance" / "policies" / "roles.yaml").write_text(text, encoding="utf-8")
        git("add", "-A")
        git("commit", "-q", "-m", name, "--allow-empty")
        base = git("rev-parse", "HEAD")
        (root / "governance" / "firewall_scope.py").write_text(f"x = {len(verdicts) + 2}\n", encoding="utf-8")
        git("add", "-A")
        git("commit", "-q", "-m", "head")
        r = gd.judge(base, "HEAD", root=root, c17=_same, selftests=_all_pass)
        verdicts[name] = (r["ok"], r["problems"])
    assert len(set(map(repr, verdicts.values()))) == 1, verdicts
    assert not next(iter(verdicts.values()))[0] and "firewall_widening changes" in " ".join(next(iter(verdicts.values()))[1])


def _plant(repo, files):
    """Commit `files` ({path: text or bytes}) on top of the base and return (base, head)."""
    root, git = repo
    base = git("rev-parse", "HEAD")
    for rel, data in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
    git("add", "-f", "-A")
    git("commit", "-q", "-m", "head")
    return base, "HEAD"


@pytest.mark.parametrize("shape,files,why", [
    ("a package beside an owned module", {"dt/engine/registry.py": "x = 1\n", "dt/engine/registry/__init__.py": "x = 2\n"}, "a folder dt/engine/registry/ beside it"),
    ("a package beside a governance module", {"governance/tool.py": "'--self-test'\n", "governance/tool/__init__.py": ""}, "a folder governance/tool/ beside it"),
    ("an extension module beside the source", {"dt/engine/registry.py": "x = 1\n", "dt/engine/registry.cp312-win_amd64.pyd": b"MZ"}, "compiled or binary file"),
    ("a shared object", {"dt/engine/interface.so": b"\x7fELF"}, "compiled or binary file"),
    ("a tracked .pyc", {"governance/__pycache__/tool.cpython-312.pyc": b"\x00\x00"}, "compiled or binary file"),
    ("a .pyc beside the source", {"dt/engine/registry.pyc": b"\x00"}, "compiled or binary file"),
    ("export-ignore in the root attributes", {".gitattributes": "dt/engine/registry.py export-ignore\n"}, "`export-` attributes"),
    ("export-subst in a nested attributes file", {"web/.gitattributes": "*.js export-subst\n"}, "`export-` attributes"),
    ("an attribute macro that expands to export-ignore", {".gitattributes": "[attr]hide export-ignore\ndt/** hide\n"}, "`export-` attributes"),
])
def test_a_head_tree_that_could_change_what_the_guard_loads_is_red(repo, shape, files, why):
    base, head = _plant(repo, files)
    r = gd.judge(base, head, root=repo[0], c17=_same, selftests=_all_pass)
    assert not r["ok"] and why in " | ".join(r["problems"]), (shape, r)


def test_ordinary_attributes_and_a_plain_module_tree_are_not_red(repo):
    base, head = _plant(repo, {"dt/engine/registry.py": "x = 1\n", "dt/engine/other/__init__.py": "", "docs/n.md": "a\n", "pipelines/p.py": "x = 1\n", "web/page.js": "x"})
    r = gd.judge(base, head, root=repo[0], c17=_same, selftests=_all_pass)
    assert r["ok"], r


def test_the_shapes_are_checked_in_the_real_tree_too_and_the_real_tree_has_none():
    assert gd.tree_shape_problems("HEAD") == []


def test_the_binary_and_attribute_patterns_are_owned_by_the_project_lead():
    import policy
    owned = set(policy.load()["code_owner_review"])
    assert {"**/.gitattributes", "*.pyc", "*.pyo", "*.pyd", "*.so", "__pycache__/"} <= owned
    text = (ROOT / ".github" / "CODEOWNERS").read_text(encoding="utf-8")
    assert "\n*.pyd @" in text and "\n**/.gitattributes @" in text and "\n__pycache__/ @" in text


@pytest.mark.parametrize("shape,files,why", [
    ("a root module an optional-dependency lookup would import", {"bottleneck.py": "x = 1\n"}, "bottleneck.py: a new file at the tree root"),
    ("a root windowed-source module", {"numexpr.pyw": "x = 1\n"}, "numexpr.pyw: a new file at the tree root"),
    ("a root .pth", {"extra.pth": "evil\n"}, "extra.pth: a new file at the tree root"),
    ("a root extension module", {"numba.pyd": b"MZ"}, "numba.pyd: a new file at the tree root"),
    ("a root package folder", {"numexpr/__init__.py": ""}, "numexpr/: a new package folder at the tree root"),
    ("a windowed-source file under dt/", {"dt/engine/registry.pyw": "x = 1\n"}, "compiled or binary file"),
    ("a package beside a pipelines module", {"pipelines/job.py": "x = 1\n", "pipelines/job/__init__.py": ""}, "a folder pipelines/job/ beside it"),
    ("a changed .gitattributes", {".gitattributes": "* text=auto\n"}, ".gitattributes file changes"),
])
def test_a_head_tree_that_adds_a_root_loader_or_changes_attributes_is_red(repo, shape, files, why):
    base, head = _plant(repo, files)
    r = gd.judge(base, head, root=repo[0], c17=_same, selftests=_all_pass)
    assert not r["ok"] and why in " | ".join(r["problems"]), (shape, r)


def test_a_root_file_the_base_already_has_is_not_a_new_loader(repo):
    root, git = repo
    (root / "setup_old.py").write_text("x = 1\n", encoding="utf-8")
    git("add", "-A")
    git("commit", "-q", "-m", "an old root module")
    base, head = _plant(repo, {"docs/n.md": "a\n"})
    assert gd.judge(base, head, root=root, c17=_same, selftests=_all_pass)["ok"]


def test_the_shape_check_runs_first_and_alone_so_no_head_code_runs_when_the_tree_is_not_plain(repo):
    ran = []
    base, head = _plant(repo, {"bottleneck.py": "raise SystemExit(1)\n", "governance/tool.py": "'--self-test'\n"})
    r = gd.judge(base, head, root=repo[0], c17=lambda *a: ran.append("c17") or (_with(), _with()), selftests=lambda *a: ran.append("selftests") or [])
    assert not r["ok"] and ran == [] and r["notes"] == []
