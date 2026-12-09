"""The unit tests' shards (`pytest tests --ci-shard I/N`: tests/conftest.py and tests/ci_shard.py; gates.yml `unit_pytest`): together they run the whole suite exactly
once, whatever the number of shards, and a shard never imports another shard's files. The end-to-end shards (PGDT_E2E_SHARD=I/N, web/e2e/shard.ts; e2e.yml `e2e`)
apply the same rule to the spec files."""
import hashlib
import os
import pathlib
import shutil
import subprocess
import sys

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
import ci_shard  # noqa: E402

GATES = yaml.safe_load((ROOT / ".github" / "workflows" / "gates.yml").read_text(encoding="utf-8"))
E2E = yaml.safe_load((ROOT / ".github" / "workflows" / "e2e.yml").read_text(encoding="utf-8"))


def test_the_shards_are_a_partition_of_every_test_file_pytest_collects():
    files = ci_shard.test_files()
    on_disk = sorted({p.relative_to(ROOT).as_posix() for pattern in ("test_*.py", "*_test.py") for p in (ROOT / "tests").rglob(pattern) if "__pycache__" not in p.parts})
    assert files == on_disk and len(files) > 100
    for of in (1, 2, 4, 7):
        shards = [ci_shard.files_of(i, of, files) for i in range(1, of + 1)]
        assert sorted(f for s in shards for f in s) == files                       # every file once: none lost, none twice
    assert all(ci_shard.files_of(i, 4, files) for i in range(1, 5))                # no shard of the real suite is empty (pytest would stop: no tests collected)


def test_a_files_shard_depends_on_its_path_alone():
    path = "tests/unit/test_x.py"
    assert ci_shard.shard_of(path, 4) == 1 + int(hashlib.sha256(path.encode()).hexdigest()[:16], 16) % 4
    files = ci_shard.test_files()
    after = ci_shard.files_of(2, 4, sorted(files + ["tests/unit/test_new_file.py"]))
    assert [f for f in after if f != "tests/unit/test_new_file.py"] == ci_shard.files_of(2, 4, files)    # a new file moves no other file


def test_pytest_collects_no_other_files_than_the_default_rule():
    """The shards follow pytest's default python_files; a configured pattern would collect files the shard rule does not know."""
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert "python_files" not in text and "[tool.pytest" not in text
    assert not [p for p in ("pytest.ini", "tox.ini", "setup.cfg", "tests/pytest.ini") if (ROOT / p).exists()]
    assert ci_shard.is_test_file("test_a.py") and ci_shard.is_test_file("a_test.py") and not ci_shard.is_test_file("conftest.py")


@pytest.mark.parametrize("spec", ["0/4", "5/4", "1/0", "a/4", "2", "", "-1/4"])
def test_a_spec_out_of_range_is_refused(spec):
    with pytest.raises(ValueError):
        ci_shard.parse(spec)


def _planted(tmp_path, n=12):
    """A tree with this repository's tests/conftest.py and tests/ci_shard.py and `n` test files, each recording that it was imported."""
    root = tmp_path / "repo"
    (root / "tests" / "unit").mkdir(parents=True)
    for f in ("conftest.py", "ci_shard.py"):
        shutil.copy(ROOT / "tests" / f, root / "tests" / f)
    (root / "pyproject.toml").write_text("[project]\nname = 'x'\n", encoding="utf-8")
    for i in range(n):
        (root / "tests" / "unit" / f"test_f{i}.py").write_text(
            "import pathlib\n"
            f"pathlib.Path(__file__).with_suffix('.imported').write_text('')\n"
            f"def test_t{i}():\n    pass\n", encoding="utf-8")
    return root


def _pytest(root, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTEST_", "PGDT_"))}
    return subprocess.run([sys.executable, "-m", "pytest", "tests", "-q", "-p", "no:cacheprovider", "-p", "no:xdist", *args], cwd=str(root), env=env,
                          capture_output=True, text=True, timeout=120)


def test_each_shard_runs_and_imports_only_its_own_files_and_the_shards_together_run_all(tmp_path):
    root = _planted(tmp_path)
    ran = []
    for i in (1, 2, 3):
        for f in (root / "tests" / "unit").glob("*.imported"):
            f.unlink()
        r = _pytest(root, "--ci-shard", f"{i}/3")
        expected = sorted(f.rsplit("/", 1)[1] for f in ci_shard.files_of(i, 3, [f"tests/unit/test_f{k}.py" for k in range(12)]))
        imported = sorted(p.with_suffix(".py").name for p in (root / "tests" / "unit").glob("*.imported"))
        assert imported == expected, (i, r.stdout[-400:])                          # the other shards' files are never imported
        assert r.returncode == (0 if expected else 5), r.stdout[-400:]
        ran += imported
    assert sorted(ran) == sorted(f"test_f{k}.py" for k in range(12))
    whole = _pytest(root)
    assert whole.returncode == 0 and "12 passed" in whole.stdout                   # without the option, everything, as before


def test_a_malformed_shard_is_a_usage_error(tmp_path):
    r = _pytest(_planted(tmp_path, 2), "--ci-shard", "3/2")
    assert r.returncode == 4 and "--ci-shard takes I/N" in r.stderr


def _git(root, *args):
    r = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", *args], cwd=str(root), capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return r


def _changed_repo(tmp_path, touched):
    """The planted tree as a git repository: a base commit, then a second commit that changes `touched` (repository-relative files)."""
    root = _planted(tmp_path, 6)
    (root / "governance").mkdir()
    shutil.copy(ROOT / "governance" / "contract_scope.py", root / "governance" / "contract_scope.py")
    (root / "mod.py").write_text("X = 1\n", encoding="utf-8")
    (root / "tests" / "unit" / "test_f0.py").write_text((root / "tests" / "unit" / "test_f0.py").read_text(encoding="utf-8") + "from mod import X\n", encoding="utf-8")
    _git(root, "init", "-q", "-b", "main")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "base")
    for f in touched:
        p = root / f
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text((p.read_text(encoding="utf-8") if p.exists() else "") + "# changed\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "change")
    for f in (root / "tests" / "unit").glob("*.imported"):
        f.unlink()
    return root


def _imported_files(root):
    return sorted(p.with_suffix(".py").name for p in (root / "tests" / "unit").glob("*.imported"))


def test_changed_from_runs_only_the_files_the_change_reaches_and_says_so(tmp_path):
    root = _changed_repo(tmp_path, ["mod.py"])
    r = _pytest(root, "--changed-from", "HEAD~1")
    assert r.returncode == 0 and _imported_files(root) == ["test_f0.py"], r.stdout[-600:]
    assert "changed since HEAD~1: 1 of 6 test files selected" in r.stdout


def test_changed_from_gives_the_whole_suite_when_the_rule_cannot_tell_and_names_why(tmp_path):
    root = _changed_repo(tmp_path, ["tests/conftest.py"])
    r = _pytest(root, "--changed-from", "HEAD~1")
    assert r.returncode == 0 and len(_imported_files(root)) == 6, r.stdout[-600:]
    assert "the whole suite, 6 test files" in r.stdout and "shared test code" in r.stdout
    unreadable = _pytest(root, "--changed-from", "no-such-base")
    assert unreadable.returncode == 0 and len(_imported_files(root)) == 6 and "the whole suite" in unreadable.stdout       # git cannot list it: everything


def test_changed_from_applies_the_shard_to_the_selected_files_and_an_empty_shard_is_green(tmp_path):
    root = _changed_repo(tmp_path, ["mod.py"])
    codes = {}
    for i in (1, 2, 3):
        for f in (root / "tests" / "unit").glob("*.imported"):
            f.unlink()
        r = _pytest(root, "--changed-from", "HEAD~1", "--ci-shard", f"{i}/3")
        codes[i] = (r.returncode, _imported_files(root))
    owner = ci_shard.shard_of("tests/unit/test_f0.py", 3)
    assert codes[owner] == (0, ["test_f0.py"])
    assert all(c == (0, []) for i, c in codes.items() if i != owner)                      # nothing collected is a pass with the option ...
    other = next(i for i in (1, 2, 3) if i != owner)
    assert _pytest(root, "--ci-shard", f"{other}/3").returncode == (0 if ci_shard.files_of(other, 3, [f"tests/unit/test_f{k}.py" for k in range(6)]) else 5)      # ... and not without it


def test_the_workflow_runs_every_shard_and_the_required_check_needs_them_all():
    shards, checks, unit = GATES["jobs"]["unit_pytest"], GATES["jobs"]["unit_checks"], GATES["jobs"]["unit"]
    matrix = shards["strategy"]["matrix"]["shard"]
    assert matrix == list(range(1, len(matrix) + 1)) and shards["strategy"]["fail-fast"] is False
    step = next(s for s in shards["steps"] if "-m pytest" in str(s.get("run", "")))
    env = dict(step["env"])
    base = env.pop("BASE_SHA", None)         # a pull request's base, empty elsewhere: the selection (--changed-from) is for a pull request only, so the queue and full_suite.yml run everything
    assert env == {"SHARD": "${{ matrix.shard }}", "SHARDS": "${{ strategy.job-total }}"}      # the total is the matrix's own length
    run = step["run"].strip()
    assert '-m pytest tests -q -n "${PGDT_CPUS:?' in run and '--ci-shard "$SHARD/$SHARDS"' in run
    if base is not None:
        assert "pull_request" in base and "base.sha" in base and "''" in base
        assert 'changed=(--changed-from "$BASE_SHA")' in run and run.endswith('"${changed[@]}"') and 'if [ -n "$BASE_SHA" ]' in run
    else:
        assert "--changed-from" not in step["run"]
    assert unit["name"] == "unit tests (no database)" and unit["needs"] == ["unit_checks", "unit_pytest"]
    assert unit["if"].startswith("${{ (!cancelled() && ")                                              # a failed part fails the check; a skipped check would pass
    assert '[ "$CHECKS" = success ] && [ "$PYTEST" = success ]' in unit["steps"][0]["run"]
    assert unit["steps"][0]["env"] == {"CHECKS": "${{ needs.unit_checks.result }}", "PYTEST": "${{ needs.unit_pytest.result }}"}
    assert not [s for s in unit["steps"] if "uses" in s]                                              # it checks out and runs nothing of the pull request
    for job in (shards, checks):
        assert "needs" not in job and "outputs." not in job["if"]                                        # no path condition can skip a part of the required check


@pytest.mark.parametrize("checks, shards", [("success", "success"), ("failure", "success"), ("success", "failure"), ("success", "cancelled"), ("skipped", "success")])
def test_the_required_check_passes_only_when_every_part_passed(checks, shards):
    from bash_support import usable_bash
    bash = usable_bash()
    if bash is None:
        pytest.skip("no usable bash")
    run = GATES["jobs"]["unit"]["steps"][0]["run"]
    r = subprocess.run([bash, "--noprofile", "--norc", "-eo", "pipefail", "-c", run], env={**os.environ, "CHECKS": checks, "PYTEST": shards},
                       capture_output=True, text=True, timeout=30)
    assert (r.returncode == 0) == (checks == shards == "success"), r.stdout


# ---- the end-to-end shards (web/e2e/shard.ts)

E2E_PROBE = """
import { pathToFileURL } from "node:url";
const mod = await import(pathToFileURL(process.argv[1]).href);
const files = mod.specFiles();
const of = Number(process.argv[2]);
const shards = Array.from({ length: of }, (_, i) => mod.specsOf(i + 1, of, files));
let refused = 0;
for (const bad of ["0/4", "5/4", "a/4", "2"]) { try { mod.shardSpecs(bad); } catch { refused += 1; } }
console.log(JSON.stringify({ files, shards, match: mod.shardSpecs("1/" + of), none: mod.shardSpecs(undefined), refused }));
"""


def _e2e(of):
    import json

    from node_required import require_node
    node = require_node()
    r = subprocess.run([node, "--input-type=module", "-e", E2E_PROBE, str(ROOT / "web" / "e2e" / "shard.ts"), str(of)], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr[-600:]
    return json.loads(r.stdout)


def test_the_end_to_end_shards_are_a_partition_of_the_spec_files_by_the_unit_tests_rule():
    """web/e2e/shard.ts hashes each spec's path from the repository root as tests/ci_shard.py does, so one rule splits both suites."""
    of = len(E2E["jobs"]["e2e"]["strategy"]["matrix"]["shard"])
    got = _e2e(of)
    on_disk = sorted(p.name for p in (ROOT / "web" / "e2e").glob("*.spec.ts"))
    assert got["files"] == on_disk and len(on_disk) > 50
    assert sorted(f for s in got["shards"] for f in s) == on_disk and all(got["shards"])          # every spec once, no empty shard
    for i, files in enumerate(got["shards"], 1):
        assert files == [f for f in on_disk if ci_shard.shard_of(f"web/e2e/{f}", of) == i]           # the same rule as the unit tests'
    assert got["match"] == {"testMatch": [f"**/e2e/{f}" for f in got["shards"][0]]} and got["none"] == {} and got["refused"] == 4


def test_playwright_finds_no_spec_the_shard_rule_does_not_list():
    """The shards list web/e2e/*.spec.ts; Playwright's default testMatch also takes .test files, other extensions and subfolders, which no shard would name."""
    e2e = ROOT / "web" / "e2e"
    specs = {p for p in e2e.rglob("*") if p.is_file() and any(t in p.name for t in (".spec.", ".test."))}
    assert specs == set(e2e.glob("*.spec.ts"))
    config = (ROOT / "web" / "playwright.config.ts").read_text(encoding="utf-8-sig")
    assert 'testDir: "e2e"' in config and "testMatch" not in config and "...shardSpecs(process.env.PGDT_E2E_SHARD)," in config
