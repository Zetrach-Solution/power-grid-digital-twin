"""The reviewer job trusts its own checkout folder for git, and only it (2026-11-24): the runner folder is owned by BUILTIN\Administrators after the ACL fix and the job runs as
pgdt-ai, so git refuses the repository ("dubious ownership") unless the path is a safe.directory. Read as YAML; nothing runs."""
import pathlib

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
DOC = yaml.safe_load((ROOT / ".github" / "workflows" / "reviewer.yml").read_text(encoding="utf-8"))
STEPS = next(iter(DOC["jobs"].values()))["steps"]


def _names():
    return [s.get("name", "") for s in STEPS]


def test_the_trust_step_comes_right_after_the_checkout_and_before_any_git_step():
    names = _names()
    i = next(k for k, n in enumerate(names) if n.startswith("trust this job's checkout folder"))
    assert i == 1 and "check out main" in names[0]
    first_git = next(k for k, s in enumerate(STEPS) if "git " in (s.get("run") or "") and k != i)
    assert i < first_git


def test_it_trusts_exactly_the_workspace_by_command_scope_config_and_never_a_wildcard():
    run = STEPS[1]["run"]
    assert "GIT_CONFIG_COUNT=1" in run and "GIT_CONFIG_KEY_0=safe.directory" in run and "GIT_CONFIG_VALUE_0=$ws" in run
    assert "$env:GITHUB_WORKSPACE" in run and "$env:GITHUB_ENV" in run
    assert "safe.directory '*'" not in run and 'safe.directory "*"' not in run and "--global" not in run and "--system" not in run   # no file is written, no wildcard
    assert "throw" in run and "[*?]" in run                                                  # an empty or wildcard path is refused
