"""The approval decision (governance/review_decision.py): empty findings and no firewall_widening path, only at the head that was reviewed."""
import json
import pathlib
import re
import sys

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "governance"))
import review_decision as rd  # noqa: E402

HEAD = "a" * 40
OTHER = "b" * 40
RULES = ("dbt/firewall_check.py", "dt/firewall/")
CLEAN = {"reviewed_head": HEAD, "blocking": []}


def decide(**over):
    kw = dict(head=HEAD, findings=CLEAN, changed_paths=["dt/foo.py", "docs/x.md"], rules=RULES)
    kw.update(over)
    return rd.decide(**kw)


def test_empty_findings_and_no_firewall_path_approve():
    d = decide()
    assert d["approve"] and d["action"] == "approve" and d["reasons"] == [] and all(d["conditions"].values())


@pytest.mark.parametrize("path", [".github/CODEOWNERS", ".github/workflows/reviewer.yml", "governance/policy.py", "dt/engine/registry.py"])
def test_owned_and_workflow_paths_do_not_stop_the_approval(path):
    assert decide(changed_paths=[path])["approve"]      # the ruleset holds the merge for the code owner by itself


@pytest.mark.parametrize("path", ["dbt/firewall_check.py", "dt/firewall/rules.py"])
def test_a_firewall_widening_path_is_a_person_s_and_asks_for_changes(path):
    d = decide(changed_paths=["dt/foo.py", path])
    assert not d["approve"] and d["action"] == "revise" and not d["conditions"]["firewall"] and path in d["reasons"][0]


def test_a_blocking_finding_asks_for_changes_and_is_quoted():
    d = decide(findings={"reviewed_head": HEAD, "blocking": ["dt/foo.py:3: types a published figure"]})
    assert not d["approve"] and d["action"] == "revise" and "types a published figure" in rd.request_body(d)


def test_a_blank_blocking_entry_is_not_a_finding():
    assert decide(findings={"reviewed_head": HEAD, "blocking": ["  "]})["approve"]


@pytest.mark.parametrize("findings", [None, [], "ok", {"reviewed_head": HEAD}, {"reviewed_head": HEAD, "blocking": "none"}, {"reviewed_head": HEAD, "blocking": [1]}])
def test_findings_that_are_not_the_expected_shape_approve_nothing_and_ask_for_nothing(findings):
    d = decide(findings=findings)
    assert not d["approve"] and d["action"] == "none"
    assert decide(findings=findings, changed_paths=["dbt/firewall_check.py"])["action"] == "none"


@pytest.mark.parametrize("head,findings", [(HEAD, {"reviewed_head": OTHER, "blocking": []}), (HEAD, {"blocking": []}), ("short", {"reviewed_head": "short", "blocking": []}), ("", CLEAN)])
def test_a_head_that_was_not_reviewed_is_never_approved(head, findings):
    d = decide(head=head, findings=findings)
    assert not d["approve"] and d["action"] == "none"


def test_no_changed_files_read_approves_nothing():
    assert not decide(changed_paths=[])["approve"]


def test_firewall_rules_are_read_from_guarded_paths_without_a_yaml_library():
    text = (ROOT / "governance" / "policies" / "guarded_paths.yaml").read_text(encoding="utf-8")
    doc = yaml.safe_load(text)["paths"]
    assert set(rd.firewall_paths(text)) == {p for p, v in doc.items() if isinstance(v, dict) and v.get("class") == "firewall_widening"}
    assert "dbt/firewall_check.py" in rd.firewall_paths(text) and "docs/key_numbers.json" not in rd.firewall_paths(text)
    assert rd._rules(None) == () and rd._rules("/no/such/file") == ()


def test_the_approval_names_the_sha_in_a_marker_the_audit_reads():
    body = rd.approval_body(7, decide())
    assert f"<!-- {rd.MARKER} pr=7 sha={HEAD} -->" in body
    assert rd.summary_line(7, decide()) == f"auto-approved: pull request #7, sha {HEAD}, blocking=yes firewall=yes"


def test_the_comment_is_the_review_and_says_when_the_diff_was_cut():
    f = {"reviewed_head": HEAD, "summary": "Small and sound.", "blocking": [], "notes": ["a name"], "not_checked": ["the tests"]}
    text = rd.review_comment(HEAD, f, 3000)
    assert "Small and sound." in text and "Nothing blocks." in text and "only the first 3000 were read" in text and "- a name" in text
    assert "only the first" not in rd.review_comment(HEAD, f)
    assert "could not be read" in rd.review_comment(HEAD, None)


def _write(tmp_path, name, data):
    p = tmp_path / name
    p.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
    return str(p)


def _cli(tmp_path, findings, files=("dt/foo.py",)):
    return ["--pr", "7", "--head", HEAD, "--files", _write(tmp_path, "f.json", list(files)), "--findings", findings,
            "--guarded", str(ROOT / "governance" / "policies" / "guarded_paths.yaml"), "--out", str(tmp_path / "d.json"),
            "--comment", str(tmp_path / "comment.md"), "--review", str(tmp_path / "review.md"), "--summary", str(tmp_path / "summary.md")]


def test_cli_approves_and_writes_the_comment_the_approval_and_one_summary_line(tmp_path):
    assert rd.main(_cli(tmp_path, _write(tmp_path, "r.json", CLEAN))) == 0
    assert json.loads((tmp_path / "d.json").read_text())["action"] == "approve"
    assert f"sha={HEAD}" in (tmp_path / "review.md").read_text() and (tmp_path / "comment.md").exists()
    assert len((tmp_path / "summary.md").read_text().splitlines()) == 1


def test_cli_asks_for_changes_on_a_finding_and_on_a_firewall_path(tmp_path):
    blocked = _write(tmp_path, "r.json", {"reviewed_head": HEAD, "blocking": ["x.py:1: wrong"]})
    assert rd.main(_cli(tmp_path, blocked)) == 0
    assert json.loads((tmp_path / "d.json").read_text())["action"] == "revise" and "x.py:1: wrong" in (tmp_path / "review.md").read_text()
    assert not (tmp_path / "summary.md").exists()
    assert rd.main(_cli(tmp_path, _write(tmp_path, "c.json", CLEAN), files=("dbt/firewall_check.py",))) == 0
    assert json.loads((tmp_path / "d.json").read_text())["action"] == "revise"


def test_cli_posts_nothing_on_a_missing_or_broken_findings_file(tmp_path):
    for name, text in (("missing.json", None), ("bad.json", "{not json")):
        path = str(tmp_path / name) if text is None else _write(tmp_path, name, text)
        assert rd.main(_cli(tmp_path, path)) == 0
        assert json.loads((tmp_path / "d.json").read_text())["action"] == "none"
    assert not (tmp_path / "summary.md").exists() and not (tmp_path / "comment.md").exists() and not (tmp_path / "review.md").exists()


def test_the_workflow_is_one_fast_pass_with_the_model_pinned():
    doc = yaml.safe_load((ROOT / ".github" / "workflows" / "reviewer.yml").read_text(encoding="utf-8"))
    text = (ROOT / ".github" / "workflows" / "reviewer.yml").read_text(encoding="utf-8")
    assert set(doc["jobs"]) == {"review"} and doc[True]["pull_request_target"]["types"] == ["opened", "synchronize"] and set(doc[True]) == {"pull_request_target"}
    job = doc["jobs"]["review"]
    assert job["timeout-minutes"] <= 4 and job["runs-on"] == "ubuntu-latest"
    assert "setup-pgdt" not in text and "sleep" not in text and "seq 1" not in text and "check-runs" not in text
    # Claude Code is called directly: no action, no Bun (PR #688: the action's `bun install` outlasted the job). The one install is the CLI, at the image's pin.
    assert "claude-code-action" not in text and not re.search(r"\bbun\b", text, re.I) and "pip install" not in text
    install = next(s for s in job["steps"] if s.get("id") == "claude")["run"]
    assert "s/^ARG CLAUDE_CODE_VERSION=" in install and '"@anthropic-ai/claude-code@${version}"' in install and text.count("npm install") == 1
    pinned = re.search(r"^ARG CLAUDE_CODE_VERSION=(\d+\.\d+\.\d+)$", (ROOT / ".devcontainer" / "Dockerfile").read_text(encoding="utf-8"), re.M)
    assert pinned, "the reviewer installs the version .devcontainer/Dockerfile pins"
    model = next(s for s in job["steps"] if s.get("id") == "model")
    args = " ".join(model["run"].split())
    assert '"$CLAUDE" -p --model claude-opus-5-5 --tools "" --max-turns 2 --output-format json --json-schema' in args
    assert set(model["env"]) == {"CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE"} and model["timeout-minutes"] <= 2       # no GitHub token for the model
