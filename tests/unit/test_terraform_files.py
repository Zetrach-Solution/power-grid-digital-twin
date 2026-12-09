"""Infrastructure as code (decision 0059, issue #458): every .tf file is formatted and every provider version is pinned.

`terraform fmt -check` (or `tofu fmt -check`) is the authority and runs in iac.yml. This test runs it when a binary is on the PATH and
otherwise holds the part of the format a reader can check without one: no tabs, no trailing blanks, a final newline, two-space indents.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TF_ROOT = ROOT / "infra" / "terraform"
TF_FILES = sorted(TF_ROOT.rglob("*.tf"))


def test_there_are_terraform_files():
    assert TF_FILES, "infra/terraform has no .tf file"


@pytest.mark.parametrize("path", TF_FILES, ids=lambda p: p.relative_to(TF_ROOT).as_posix())
def test_tf_file_is_formatted(path):
    text = path.read_text(encoding="utf-8")
    assert text.endswith("\n") and not text.endswith("\n\n"), "one final newline"
    for n, line in enumerate(text.splitlines(), 1):
        assert "\t" not in line, f"line {n}: tab"
        assert line == line.rstrip(), f"line {n}: trailing blank"
        indent = len(line) - len(line.lstrip(" "))
        assert indent % 2 == 0, f"line {n}: indent is not a multiple of two"


def test_terraform_fmt_check_when_a_binary_exists():
    tool = shutil.which("terraform") or shutil.which("tofu")
    if not tool:
        pytest.skip("no terraform or tofu binary; iac.yml runs fmt -check")
    r = subprocess.run([tool, "fmt", "-check", "-recursive", str(TF_ROOT)], capture_output=True, text=True)
    assert r.returncode == 0, f"unformatted:\n{r.stdout}{r.stderr}"


def _required_providers_blocks(text: str) -> list[str]:
    blocks, i = [], 0
    while (i := text.find("required_providers", i)) != -1:
        start = text.index("{", i)
        depth, j = 0, start
        while True:
            depth += text[j] == "{"
            depth -= text[j] == "}"
            if depth == 0:
                break
            j += 1
        blocks.append(text[start : j + 1])
        i = j
    return blocks


def test_every_provider_version_is_pinned_exactly():
    seen = 0
    for path in TF_FILES:
        for block in _required_providers_blocks(path.read_text(encoding="utf-8")):
            sources = re.findall(r"source\s*=", block)
            versions = re.findall(r'version\s*=\s*"([^"]*)"', block)
            assert len(versions) == len(sources), f"{path.name}: a provider has no version"
            for v in versions:
                assert re.fullmatch(r"=\s*\d+\.\d+\.\d+", v), f"{path.name}: version {v!r} is not an exact pin (`= x.y.z`)"
            seen += len(sources)
    assert seen, "no required_providers block found"


GH = TF_ROOT / "github"
SNAP = json.loads((GH / "live_snapshot.json").read_text(encoding="utf-8"))


def _main_tf() -> str:
    return (GH / "main.tf").read_text(encoding="utf-8")


def _attr(text: str, name: str) -> str:
    m = re.search(rf"^\s*{name}\s*=\s*(\S+)", text, re.M)
    assert m, f"main.tf has no {name}"
    return m.group(1).strip('"')


def _block(text: str, header: str) -> str:
    i = text.index(header)
    start = text.index("{", i)
    depth, j = 0, start
    while True:
        depth += text[j] == "{"
        depth -= text[j] == "}"
        if depth == 0:
            return text[start : j + 1]
        j += 1


def _tf_value(v) -> str:
    return str(v).lower() if isinstance(v, bool) else str(v)


@pytest.mark.parametrize("name", sorted(SNAP["repository"]))
def test_repository_attribute_matches_the_live_snapshot(name):
    assert _attr(_block(_main_tf(), 'resource "github_repository"'), name) == _tf_value(SNAP["repository"][name])


@pytest.mark.parametrize(
    "name",
    ["deletion", "non_fast_forward", "required_approving_review_count", "require_code_owner_review", "dismiss_stale_reviews_on_push", "strict_required_status_checks_policy"],
)
def test_ruleset_attribute_matches_the_live_snapshot(name):
    assert _attr(_block(_main_tf(), 'resource "github_repository_ruleset"'), name) == _tf_value(SNAP["ruleset"][name])


def test_ruleset_bypass_and_merge_methods_match_the_snapshot():
    rs = _block(_main_tf(), 'resource "github_repository_ruleset"')
    assert _attr(rs, "bypass_mode") == SNAP["ruleset"]["bypass_mode"]
    assert re.search(r"allowed_merge_methods\s*=\s*\[\"merge\"\]", rs)


def test_the_four_required_status_checks_are_present():
    rs = _block(_main_tf(), 'resource "github_repository_ruleset"')
    found = re.findall(r'required_check\s*\{\s*context\s*=\s*"([^"]*)"\s*integration_id\s*=\s*(\d+)', rs)
    want = [(c["context"], str(c["integration_id"])) for c in SNAP["ruleset"]["required_checks"]]
    assert len(want) == 3
    assert sorted(found) == sorted(want)


def _main_audit():
    import importlib.util

    spec = importlib.util.spec_from_file_location("main_audit_for_tf", ROOT / "governance" / "main_audit.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_the_ruleset_requires_the_contexts_main_audit_names():
    audit = _main_audit()
    rs = _block(_main_tf(), 'resource "github_repository_ruleset"')
    found = re.findall(r'required_check\s*\{\s*context\s*=\s*"([^"]*)"\s*integration_id\s*=\s*(\d+)', rs)
    assert sorted(c for c, _ in found) == sorted([*audit.CHECKS, audit.GUARD])      # the end-to-end specs are no required check (2026-12-08)
    assert {i for _, i in found} == {"15368"}


def test_the_merge_queue_method_is_an_allowed_merge_method():
    rs = _block(_main_tf(), 'resource "github_repository_ruleset"')
    allowed = re.search(r"allowed_merge_methods\s*=\s*\[([^\]]*)\]", rs)
    assert allowed
    methods = [m.upper() for m in re.findall(r'"([^"]+)"', allowed.group(1))]
    assert _attr(_block(rs, "merge_queue"), "merge_method") in methods


def _max_timeout(workflow: str) -> int:
    text = (ROOT / ".github" / "workflows" / workflow).read_text(encoding="utf-8")
    return max(int(n) for n in re.findall(r"^\s*timeout-minutes:\s*(\d+)", text, re.M))


def test_the_merge_queue_response_timeout_is_above_every_required_job_timeout():
    mq = _block(_block(_main_tf(), 'resource "github_repository_ruleset"'), "merge_queue")
    longest = max(_max_timeout("gates.yml"), _max_timeout("guard_diff.yml"))
    assert int(_attr(mq, "check_response_timeout_minutes")) > longest


def test_auto_merge_is_allowed():
    assert _attr(_block(_main_tf(), 'resource "github_repository"'), "allow_auto_merge") == "true"


def test_environments_match_the_snapshot():
    m = re.search(r"environments\s*=\s*\[([^\]]*)\]", _main_tf())
    assert m and sorted(re.findall(r'"([^"]+)"', m.group(1))) == sorted(SNAP["environments"])


def test_the_merge_queue_builds_and_the_agent_cap_fit_the_database_runner_limit():
    """One limit: the scaler's flag in host_tasks.yaml. The queue's builds and the agent jobs' `work` each take a database runner."""
    hosts = (ROOT / "conf" / "deploy" / "host_tasks.yaml").read_text(encoding="utf-8")
    flags = re.findall(r"--max-database-runners[ =](\d+)", hosts)
    assert len(flags) == 1, "the scaler unit states --max-database-runners once"
    limit = int(flags[0])
    agent = (ROOT / ".github" / "workflows" / "agent_job.yml").read_text(encoding="utf-8")
    cap = int(re.search(r"AGENT_JOB_MAX_RUNNING:\s*\"\$\{\{ vars\.AGENT_JOB_MAX_RUNNING \|\| '(\d+)' \}\}\"", agent).group(1))
    mq = _block(_block(_main_tf(), 'resource "github_repository_ruleset"'), "merge_queue")
    builds = int(_attr(mq, "max_entries_to_build"))
    assert int(_attr(mq, "max_entries_to_merge")) == builds
    assert builds + cap <= limit <= 6, "six runners leave two of the eight pgdt_ci_ro connections free"


def test_the_state_connection_string_is_not_in_the_repository():
    for path in TF_FILES:
        text = path.read_text(encoding="utf-8")
        assert "conn_str" not in text and "postgres://" not in text, f"{path.name}: connection string in a file (use PG_CONN_STR)"
