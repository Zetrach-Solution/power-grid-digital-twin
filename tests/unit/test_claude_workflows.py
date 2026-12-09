"""The agent job's workflows (decision 0066; RUNBOOK.md, "Agent jobs"): who may start one, and what publish refuses. Read as YAML; nothing runs."""
import pathlib

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
WF = ROOT / ".github" / "workflows"


def _load(name):
    return yaml.safe_load((WF / name).read_text(encoding="utf-8"))


def _needs(job):
    n = job.get("needs") or []
    return {n} if isinstance(n, str) else set(n)


def test_every_job_after_admit_needs_it_in_both_workflows():
    for name in ("claude.yml", "claude_db.yml"):
        jobs = _load(name)["jobs"]
        assert jobs["admit"]["uses"] == "./.github/workflows/claude_admit.yml", name
        assert all("admit" in _needs(j) for k, j in jobs.items() if k != "admit"), name


def test_a_comment_starts_a_run_only_when_it_begins_with_the_trigger_and_only_on_agent_work():
    cond = " ".join(_load("claude.yml")["jobs"]["admit"]["if"].split())
    assert "startsWith(github.event.comment.body, '@claude')" in cond and "contains(github.event.comment.body" not in cond
    assert "github.event.issue.pull_request != null || contains(github.event.issue.labels.*.name, 'agent:work')" in cond


def test_admit_reads_the_trust_list_of_merge_gate_yaml_and_the_author_s_association():
    run = _load("claude_admit.yml")["jobs"]["admit"]["steps"][-1]["run"]
    assert "governance/policies/merge_gate.yaml" in run and ".project_lead_login" in run and ".bot_login" in run
    assert "OWNER|MEMBER|COLLABORATOR" in run
    gate = yaml.safe_load((ROOT / "governance" / "policies" / "merge_gate.yaml").read_text(encoding="utf-8"))
    assert gate["project_lead_login"] and gate["bot_login"] == "pgdt-agents[bot]"


def _action(name, job):
    return next(s for s in _load(name)["jobs"][job]["steps"] if str(s.get("uses", "")).startswith("anthropics/claude-code-action@"))


def test_the_model_is_denied_by_default_loads_no_project_settings_and_no_mcp_server_of_the_checkout():
    fw = yaml.safe_load((ROOT / "governance" / "policies" / "guarded_paths.yaml").read_text(encoding="utf-8"))["paths"]
    firewall = [p for p, r in fw.items() if isinstance(r, dict) and r.get("class") == "firewall_widening"]
    assert firewall
    for name, job in (("claude.yml", "agent"), ("claude_db.yml", "work")):
        args = _action(name, job)["with"]["claude_args"]
        for flag in ("--permission-mode dontAsk", "--setting-sources user", "--strict-mcp-config"):
            assert flag in args, (name, flag)
        deny = args.split("--disallowedTools", 1)[1]
        for rule in ("Edit(/${{ github.workspace }}/.github/**)", "Edit(/${{ github.workspace }}/.claude/**)", "Edit(**/.gitattributes)",
                     "Edit(**/*.pyc)", "Edit(**/*.so)", "Bash(git push:*)", "Bash(gh:*)"):
            assert rule in deny, (name, rule)
        for p in firewall:                                      # guarded_paths.yaml's firewall_widening paths, every one
            assert f"Edit(/${{{{ github.workspace }}}}/{p})" in deny, (name, p)


def test_the_hosted_model_job_starts_with_harden_runner_blocking_egress():
    first = _load("claude.yml")["jobs"]["agent"]["steps"][0]
    assert first["uses"].startswith("step-security/harden-runner@")
    assert first["with"]["egress-policy"] == "block"
    hosts = first["with"]["allowed-endpoints"].split()
    assert "api.anthropic.com:443" in hosts and all(h.endswith(":443") for h in hosts)
    assert not any(h.startswith("*") for h in hosts)                         # no wildcard: every host by name


def test_publish_refuses_the_token_s_value_and_only_its_check_step_holds_the_secret():
    steps = _load("claude_publish.yml")["jobs"]["publish"]["steps"]
    holding = [s for s in steps if "secrets.CLAUDE_CODE_OAUTH_TOKEN" in str(s)]
    assert len(holding) == 1 and holding[0]["id"] == "check"
    run = holding[0]["run"]
    assert 'grep -qF -f <(printf \'%s\\n\' "$TOKEN")' in run and "PRIVATE KEY-----" in run
    assert "echo \"$TOKEN" not in run
    # The model's job holds no App token: only publish mints one.
    for name, job in (("claude.yml", "agent"), ("claude_db.yml", "work")):
        assert "create-github-app-token" not in str(_load(name)["jobs"][job]), name
