"""A pull request that changes the lock gets the database job, the whole unit suite and the python dependency audit (Zetrach-Solution/power-grid-dt-history#1859), and each rule that says so is load-bearing.

Two rules decide it: DEPENDENCY_FILES in governance/contract_scope.py (the database job) and the `changes` filter with the `python` job's condition in
.github/workflows/supply_chain.yml (the audit). Each test of a rule runs the rule's check on the real file, then on a mutant of that file with the lock dropped from the
rule, and asserts the check holds on the first and fails on the second: a rule that stops listing the lock cannot go unnoticed. The whole unit suite needs no rule: the
shards of .github/workflows/gates.yml's unit tests (`unit_pytest`) run every test between them on every pull request, whatever it changes, and tests hold that (this
file, and tests/unit/test_ci_shard.py, which holds the shards to a partition of the suite).
"""
import fnmatch
import pathlib
import re
import types

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCOPE = ROOT / "governance" / "contract_scope.py"
GATES = ROOT / ".github" / "workflows" / "gates.yml"
SUPPLY = ROOT / ".github" / "workflows" / "supply_chain.yml"
LOCK = "requirements_lock.txt"


def _text(path):
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


def _load(path, src):
    """A fresh module built from `src` as if it were `path`, so a mutant never touches the module other tests import."""
    mod = types.ModuleType(path.stem)
    mod.__file__ = str(path)
    exec(compile(src, str(path), "exec"), mod.__dict__)
    return mod


def _drop(src, name):
    """The mutant: every quoted listing of `name` renamed, so the rule no longer lists it and the source still parses."""
    assert src.count(f'"{name}"') >= 1, f"{name} is not listed in the source at all"
    return src.replace(f'"{name}"', f'"{name}.mutant"')


def scope_runs_the_database_job(src, name):
    """contract_scope: a change to `name` runs the database job and every database contract, even if a safe place lists it (the state that skipped Zetrach-Solution/power-grid-dt-history#1858's job)."""
    mod = _load(SCOPE, src)
    if not (mod.db_job_needed([name]) and mod.plan(_text(ROOT / "governance" / "check_contracts.py"), [name])[0] == []):
        return False
    mod.SKIP_DB_FILES = mod.SKIP_DB_FILES | {name}
    return mod.db_job_needed([name]) and mod.db_contracts_needed([name])


def audit_runs_on_a_lock_change(text):
    """supply_chain.yml: the `dependency audit (python)` job runs on a pull request that changes the lock, by a paths-filter output it needs, and still runs on a schedule."""
    jobs = yaml.safe_load(text)["jobs"]
    job = next((j for j in jobs.values() if j.get("name") == "dependency audit (python)"), None)
    if job is None:
        return False
    cond = str(job.get("if", ""))
    m = re.search(r"needs\.(\w+)\.outputs\.(\w+)\s*!=\s*'false'", cond)
    if not m or "!cancelled()" not in cond or "github.event_name != 'pull_request' ||" not in cond or m[1] not in (job.get("needs") or []):
        return False
    source = jobs[m[1]]
    out = re.fullmatch(r"\$\{\{\s*steps\.(\w+)\.outputs\.(\w+)\s*\}\}", str((source.get("outputs") or {}).get(m[2], "")))
    if not out:
        return False
    step = next((s for s in source.get("steps", []) if s.get("id") == out[1]), None)
    if step is None or not str(step.get("uses", "")).startswith("dorny/paths-filter@"):
        return False
    patterns = (yaml.safe_load(step["with"]["filters"]) or {}).get(out[2]) or []
    return any(fnmatch.fnmatch(LOCK, p) for p in patterns if not p.startswith("!"))


@pytest.mark.parametrize("name", [LOCK, "pyproject.toml"])
def test_dropping_a_dependency_file_from_the_database_job_rule_is_caught(name):
    src = _text(SCOPE)
    assert scope_runs_the_database_job(src, name)
    assert not scope_runs_the_database_job(_drop(src, name), name), f"the mutant without {name} still runs the database job: the rule is not load-bearing"


def test_the_unit_shards_run_the_whole_suite_on_every_pull_request():
    """gates.yml's `unit_pytest` shards: no `needs` and no path condition that could skip them, and their one pytest step runs the folder `tests` with no
    selection but its shard (`--ci-shard`, a partition: tests/unit/test_ci_shard.py), so the shards together run every test."""
    jobs = yaml.safe_load(_text(GATES))["jobs"]
    job = jobs["unit_pytest"]
    assert "needs" not in job and "outputs." not in str(job.get("if", "")), job.get("if")
    runs = [str(st.get("run", "")) for st in job["steps"] if "-m pytest" in str(st.get("run", ""))]
    assert len(runs) == 1 and re.search(r"-m pytest tests\s", runs[0]), runs
    assert not re.search(r"\s(-k|-m|--deselect|--ignore|--ignore-glob|--lf|--sw)\b", runs[0].split("-m pytest", 1)[1]), runs
    assert runs[0].count("--ci-shard") == 1 and "unit_pytest" in jobs["unit"]["needs"]          # the required check waits for every shard


def test_dropping_the_lock_from_the_audit_rule_is_caught():
    text = _text(SUPPLY)
    assert audit_runs_on_a_lock_change(text)
    line = f"              - '{LOCK}'\n"
    assert text.count(line) == 1
    assert not audit_runs_on_a_lock_change(text.replace(line, "")), "the mutant without the lock in the filter still runs the audit"


def test_the_condition_that_skipped_the_audit_on_a_lock_only_pull_request_is_caught():
    """Before Zetrach-Solution/power-grid-dt-history#1859 the job's condition was `github.event_name != 'pull_request'`: no pull request ran it, whatever it changed."""
    text = _text(SUPPLY)
    old = re.sub(r"(\n    name: dependency audit \(python\)\n(?:    #.*\n|    needs:.*\n)*)    if: .*\n", r"\1    if: ${{ github.event_name != 'pull_request' }}\n", text)
    assert old != text
    assert not audit_runs_on_a_lock_change(old)
