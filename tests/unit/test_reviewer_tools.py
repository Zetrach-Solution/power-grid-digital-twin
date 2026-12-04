"""The CI Reviewer's tools are read-only: no git, only Read, Grep, Glob and three `gh pr` reads.

Prefix rules cannot make a git subcommand read-only: `git grep -O<cmd>` runs a program, and `git diff`, `git show` and
`git log -p` take --output=<file>, --ext-diff and --textconv. The model reads text the pull request wrote, so a git entry
turns prompt injection into code execution on the runner. The job writes the head as files under .review/ instead.

Two layers. The YAML text of both role files, always. The argv the step would pass to the claude CLI, built by onloop's
own code path (config.load, then step.build_command, as `onloop step` does), when ONLOOP_PYTHON names an interpreter
with onloop installed; the project's .venv does not carry onloop, so that layer is skipped without it.
"""
import json
import os
import pathlib
import re
import subprocess

import pytest
import yaml

REPO = pathlib.Path(__file__).resolve().parents[2]
ONLOOP_DIR = REPO / ".github" / "onloop"
WORKFLOW = REPO / ".github" / "workflows" / "reviewer.yml"
MODES = ("shadow", "live")
ALLOWED = {"Read", "Grep", "Glob", "Bash(gh pr view *)", "Bash(gh pr diff *)", "Bash(gh pr checks *)"}


def tool_problems(tools) -> list[str]:
    """Why a list of allowed tools is not the read-only set; empty when it is."""
    out = [f"git entry: {t}" for t in tools if t.replace(" ", "").startswith("Bash(git")]
    out += [f"outside the read-only set: {t}" for t in tools if t not in ALLOWED]
    if ALLOWED - set(tools):
        out.append(f"missing: {sorted(ALLOWED - set(tools))}")
    if len(tools) != len(set(tools)):
        out.append("duplicate entries")
    return out


def reviewer_role(mode: str) -> dict:
    raw = yaml.safe_load((ONLOOP_DIR / f"reviewer.{mode}.yaml").read_text(encoding="utf-8"))
    (role,) = [r for r in raw["roles"] if r["name"] == "reviewer"]
    return role


@pytest.mark.parametrize("mode", MODES)
def test_role_file_allows_only_the_read_only_tools(mode):
    role = reviewer_role(mode)
    assert tool_problems(role["allowed_tools"]) == []
    assert role["permission_mode"] == "dontAsk"
    assert role["setting_sources"] == ["user"]


def test_the_check_bites():
    assert tool_problems(sorted(ALLOWED)) == []
    assert tool_problems([*sorted(ALLOWED), "Bash(git grep *)"])
    assert tool_problems([*sorted(ALLOWED), "Bash(git  show *)"])
    assert tool_problems([*sorted(ALLOWED), "Bash"])
    assert tool_problems(sorted(ALLOWED - {"Glob"}))


_ARGV = """
import json, sys, uuid
from onloop.supervisor import config, step
cfg = config.load(sys.argv[1])
print(json.dumps(step.build_command(cfg.claude, cfg.role("reviewer"), str(uuid.uuid4()))))
"""


@pytest.mark.parametrize("mode", MODES)
def test_the_argv_onloop_builds_is_read_only(mode):
    py = os.environ.get("ONLOOP_PYTHON")
    if not py:
        pytest.skip("ONLOOP_PYTHON is not set: onloop is not in this environment")
    # -I makes the child ignore PYTHONUTF8, so it would write the console code page while this side decodes utf-8; "-X utf8"
    # survives -I. A decode failure inside subprocess's reader thread does not raise: stdout comes back None with rc=0.
    done = subprocess.run([py, "-I", "-X", "utf8", "-c", _ARGV, str(ONLOOP_DIR / f"reviewer.{mode}.yaml")],
                          capture_output=True, text=True, encoding="utf-8", check=False)
    assert isinstance(done.stdout, str) and isinstance(done.stderr, str), f"the child's output was lost: {done.stdout!r} {done.stderr!r}"
    assert done.returncode == 0, done.stderr
    argv = json.loads(done.stdout)

    def value(flag):
        assert argv.count(flag) == 1, f"{flag} appears {argv.count(flag)} times in {argv}"
        return argv[argv.index(flag) + 1]

    assert tool_problems(value("--allowedTools").split(",")) == []
    assert value("--tools").split(",") == ["Read", "Grep", "Glob", "Bash"]
    assert value("--permission-mode") == "dontAsk"
    assert value("--setting-sources") == "user"
    assert "--strict-mcp-config" in argv and "--mcp-config" not in argv
    assert "--dangerously-skip-permissions" not in argv


def test_the_workflow_runs_the_role_files_and_writes_the_head_as_files():
    steps = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]["review"]["steps"]
    names = [s.get("name", "") for s in steps]
    review = names.index("review (onloop step)")
    model = steps[review]["run"]
    assert re.search(r"-m onloop\.cli step --config \"\.github/onloop/reviewer\.\$\(\$env:MODE\)\.yaml\"", model)
    assert "git " not in model
    writes = names.index("write the head's tree, diff and log as files for the model")
    assert writes < review
    run = steps[writes]["run"]
    for f in ("head", "diff.patch", "files.txt", "log.txt", "head_sha.txt"):
        assert f"'{f}'" in run, f
    assert "filter='data'" in run
    assert "--no-ext-diff" in run and "--no-textconv" in run
    assert steps[0]["with"]["ref"] == "${{ github.event.repository.default_branch }}"


def test_the_selftest_runs_this_file_before_the_model_and_without_secrets():
    doc = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    on = doc.get("on", doc.get(True))      # PyYAML reads the bare key `on` as True
    assert on["workflow_dispatch"]["inputs"]["selftest"]["default"] is False
    steps = doc["jobs"]["review"]["steps"]
    names = [s.get("name", "") for s in steps]
    test = names.index("selftest (the reviewer's tools, on this runner)")
    assert names.index("fetch the head's commits as objects, then drop the credential") < test
    assert test < names.index("review (onloop step)")
    selftest = steps[test]
    assert selftest["if"] == "${{ github.event_name == 'workflow_dispatch' && inputs.selftest }}"
    assert "env" not in selftest
    assert "tests/unit/test_reviewer_tools.py --noconftest" in selftest["run"]
    assert "--only-binary=:all:" in selftest["run"] and "--no-deps" in selftest["run"]


def test_the_route_is_written_by_main_s_code_before_the_model_and_the_prompts_use_it():
    steps = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]["review"]["steps"]
    names = [s.get("name", "") for s in steps]
    route = names.index("write the route for the model")
    assert names.index("write the head's tree, diff and log as files for the model") < route < names.index("review (onloop step)")
    step = steps[route]
    assert set(step.get("env") or {}) == {"GH_TOKEN"}            # the job's read-only token; no Claude login, no App key
    assert "governance/review_route.py --pr $env:PR" in step["run"]
    assert "--no-ext-diff" in step["run"] and "--no-textconv" in step["run"] and "--no-renames" in step["run"]
    assert "'route.txt'" in step["run"]
    for mode in MODES:
        prompt = (ONLOOP_DIR / f"reviewer.{mode}.prompt.md").read_text(encoding="utf-8")
        assert "`.review/route.txt`" in prompt
        assert "at least the route's tier" in prompt
        assert "check the premise in main's copy" in prompt
        assert "Only a note turns merge into merge_after_notes" in prompt


def test_the_ci_test_result_is_read_not_run_and_a_failed_section_5_check_is_a_must_fix():
    steps = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]["review"]["steps"]
    names = [s.get("name", "") for s in steps]
    tests = names.index("write the head's CI test result for the model")
    assert names.index("write the route for the model") < tests < names.index("review (onloop step)")
    step = steps[tests]
    assert set(step.get("env") or {}) == {"GH_TOKEN"}
    assert "governance/review_tests.py --repo $env:GITHUB_REPOSITORY --head $head" in step["run"]
    assert "pytest" not in step["run"]                          # it reads CI's result; it runs no test
    for mode in MODES:
        prompt = (ONLOOP_DIR / f"reviewer.{mode}.prompt.md").read_text(encoding="utf-8")
        assert "`.review/tests.txt`" in prompt
        assert "A check in reviewer.md section 5 that fails is a must-fix, never a risk" in prompt
        assert "`<path>: reserved: yes|no, <the reason>`" in prompt
        assert "Say yes whenever the change can move who may merge or what a guard enforces" in " ".join(prompt.split())
