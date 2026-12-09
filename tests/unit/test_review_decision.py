"""The approval decision (governance/review_decision.py): four conditions, and only at the head that was reviewed."""
import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "governance"))
import review_decision as rd  # noqa: E402

HEAD = "a" * 40
OTHER = "b" * 40
OWNERS = (ROOT / ".github" / "CODEOWNERS").read_text(encoding="utf-8")


def runs(**over):
    out = [{"name": n, "status": "completed", "conclusion": "success", "head_sha": HEAD, "started_at": "2026-12-06T01:00:00Z"} for n in rd.REQUIRED_CHECKS]
    for r in out:
        r.update(over.get(r["name"], {}))
    return out


def decide(**over):
    kw = dict(head=HEAD, reviewed=HEAD, check_runs=runs(), changed_paths=["dt/foo.py", "docs/x.md"], codeowners_text=OWNERS,
              findings={"reviewed_head": HEAD, "blocking": []}, labels=["agent:work"])
    kw.update(over)
    return rd.decide(**kw)


def test_all_four_conditions_approve():
    d = decide()
    assert d["approve"] and d["reasons"] == [] and all(d["conditions"].values())


def test_required_checks_are_the_rulesets_three():
    assert len(rd.REQUIRED_CHECKS) == 3


@pytest.mark.parametrize("state", [{"conclusion": "failure"}, {"conclusion": "cancelled"}, {"conclusion": None, "status": "in_progress"}])
def test_a_required_check_that_did_not_pass_refuses(state):
    d = decide(check_runs=runs(**{rd.REQUIRED_CHECKS[0]: state}))
    assert not d["approve"] and not d["conditions"]["checks"] and "(a)" in d["reasons"][0]


@pytest.mark.parametrize("conclusion", ["skipped", "neutral"])
def test_a_skipped_required_check_counts_as_passed_as_github_counts_it(conclusion):
    """2026-12-09: the database job is skipped on every pull request (#657); requiring `success` left every agent pull request unapproved (#680)."""
    d = decide(check_runs=runs(**{"contracts, golden, imports (needs the database)": {"conclusion": conclusion}}))
    assert d["approve"] and d["conditions"]["checks"]


def test_a_missing_required_check_refuses():
    d = decide(check_runs=runs()[1:])
    assert not d["approve"] and "missing" in d["reasons"][0]


def test_checks_of_another_sha_do_not_count():
    other = [dict(r, head_sha=OTHER) for r in runs()]
    assert not decide(check_runs=other)["approve"]


def test_the_latest_run_of_a_check_stands():
    old = dict(runs()[0], conclusion="failure", started_at="2026-12-06T00:00:00Z")
    assert decide(check_runs=[old] + runs())["approve"]
    new = dict(runs()[0], conclusion="failure", started_at="2026-12-06T02:00:00Z")
    assert not decide(check_runs=runs() + [new])["approve"]


@pytest.mark.parametrize("path", [".github/CODEOWNERS", ".github/workflows/guard_diff.yml", "governance/policy.py", "dt/engine/registry.py",
                                  "conf/model/engines/estimate.yaml", "x/y/z.pyc", "a/__pycache__/m.txt", "sub/.gitattributes"])
def test_a_path_with_an_owner_refuses(path):
    d = decide(changed_paths=["dt/foo.py", path])
    assert not d["approve"] and not d["conditions"]["owners"] and path in d["reasons"][0]


@pytest.mark.parametrize("path", ["governance/review_decision.py", "dt/engine/other.py", "docs/policy.py.md", "dt/__init__.pyx"])
def test_a_path_without_an_owner_passes(path):
    assert decide(changed_paths=[path])["conditions"]["owners"]


def test_the_last_matching_rule_wins_and_a_rule_without_owner_clears():
    text = "/a/ @lead\n/a/free/ \n*.md @lead\n"
    rules = rd.parse_codeowners(text)
    assert rd.owners_of("a/x.py", rules) == ["@lead"]
    assert rd.owners_of("a/free/x.py", rules) == []
    assert rd.owners_of("docs/n.md", rules) == ["@lead"]
    assert rd.owners_of("b/a/x.py", rules) == []          # anchored


def test_no_changed_files_read_refuses():
    assert not decide(changed_paths=[])["approve"]


@pytest.mark.parametrize("findings", [None, [], "ok", {"reviewed_head": HEAD}, {"reviewed_head": HEAD, "blocking": "none"}, {"reviewed_head": HEAD, "blocking": [1]}, {"reviewed_head": HEAD, "blocking": None}])
def test_findings_that_are_not_the_expected_shape_refuse(findings):
    d = decide(findings=findings)
    assert not d["approve"] and not d["conditions"]["blocking"]


def test_findings_made_at_another_head_refuse():
    d = decide(findings={"reviewed_head": OTHER, "blocking": []})
    assert not d["approve"] and "not at the current head" in d["reasons"][0]
    assert not decide(findings={"blocking": []})["approve"]


def test_a_blocking_finding_refuses_and_is_quoted():
    d = decide(findings={"reviewed_head": HEAD, "blocking": ["dt/foo.py:3: types a published figure"]})
    assert not d["approve"] and "types a published figure" in " ".join(d["reasons"])


def test_a_blank_blocking_entry_is_not_a_finding():
    assert decide(findings={"reviewed_head": HEAD, "blocking": ["  "]})["approve"]


def test_the_waiting_label_refuses():
    d = decide(labels=["agent:work", "state/waiting-human"])
    assert not d["approve"] and not d["conditions"]["label"]


@pytest.mark.parametrize("head,reviewed", [(HEAD, OTHER), (HEAD, ""), (HEAD, None), ("short", "short"), ("", "")])
def test_a_head_that_was_not_reviewed_is_never_approved(head, reviewed):
    d = decide(head=head, reviewed=reviewed, check_runs=[dict(r, head_sha=head) for r in runs()])
    assert not d["approve"]


def test_every_failed_condition_is_reported_once():
    d = decide(check_runs=[], changed_paths=[".github/CODEOWNERS"], findings={"reviewed_head": HEAD, "blocking": ["x"]}, labels=["state/waiting-human"])
    assert not d["approve"] and not any(d["conditions"].values())
    assert [r[:3] for r in d["reasons"]] == ["(a)", "(b)", "(c)", "(d)"]


def test_the_audit_line_names_the_pull_request_the_sha_and_the_four_conditions():
    line = rd.summary_line(7, decide())
    assert line == f"auto-approved: pull request #7, sha {HEAD}, checks=yes owners=yes blocking=yes label=yes"


def test_the_approval_names_the_sha_in_a_marker_the_audit_reads():
    body = rd.approval_body(7, decide())
    assert f"<!-- {rd.MARKER} pr=7 sha={HEAD} -->" in body


def test_the_refusal_comment_lists_the_reasons_and_names_the_label():
    body = rd.comment_body(decide(labels=["state/waiting-human"]))
    assert rd.WAITING_LABEL in body and "(d)" in body


BOT = {"event": "labeled", "label": {"name": rd.WAITING_LABEL}, "actor": {"login": "github-actions[bot]"}}
PERSON = {"event": "labeled", "label": {"name": rd.WAITING_LABEL}, "actor": {"login": "lead"}}
FINDING = {"reviewed_head": HEAD, "blocking": ["tests/unit/test_x.py:1: names a test file that does not exist"]}


def test_e40_red_check_alone_sets_no_label_and_pending_waits():
    red = decide(check_runs=runs(**{rd.REQUIRED_CHECKS[0]: {"conclusion": "failure"}}))
    assert not red["approve"] and red["action"] == "none" and rd.comment_body(red) == ""
    queued = decide(check_runs=runs(**{rd.REQUIRED_CHECKS[1]: {"status": "queued", "conclusion": None}}))
    assert queued["action"] == "wait" and rd.comment_body(queued) == ""
    assert decide(check_runs=[])["action"] == "wait"        # a check that is missing has not completed


def test_e40_a_label_the_policy_set_is_cleared_and_the_decision_uses_current_facts():
    d = decide(labels=["state/waiting-human"], label_events=[BOT])
    assert d["approve"] and d["clear_label"] and d["action"] == "approve"
    # the cause still holds: cleared, and decided as refused on the current facts
    d = decide(labels=["state/waiting-human"], label_events=[BOT], check_runs=runs(**{rd.REQUIRED_CHECKS[0]: {"conclusion": "failure"}}))
    assert d["clear_label"] and d["action"] == "none"


def test_e40_a_label_a_person_set_stays():
    for events in ([PERSON], [BOT, PERSON], None, []):
        d = decide(labels=["state/waiting-human"], label_events=events)
        assert not d["approve"] and not d["clear_label"] and d["action"] == "human" and "(d)" in d["reasons"][0]
        assert not d["set_label"]       # it is already on; the policy adds nothing


def test_e40_findings_on_an_ordinary_path_go_to_the_agent():
    d = decide(findings=FINDING, labels=["revision/1"])
    assert d["action"] == "revise" and "agent revision loop" in rd.comment_body(d)


def test_e40_findings_at_the_cap_go_to_a_person_and_say_so():
    d = decide(findings=FINDING, labels=["revision/3"])
    assert d["action"] == "human" and "cap of 3 rounds" in rd.comment_body(d)


def test_e40_findings_on_a_firewall_path_go_to_a_person_and_on_a_workflow_to_the_agent():
    d = decide(findings=FINDING, changed_paths=[".github/workflows/reviewer.yml"])
    assert d["action"] == "revise"                     # workflows left the human-only paths on 2026-12-09 (the project lead)
    assert rd.risk_tier([".github/workflows/reviewer.yml"], 1, "")[0] == "high"   # still the high-risk tier: the full review
    d = decide(findings=FINDING, changed_paths=["docs/HOLDOUT_CONTRACT.md.x", "dbt/firewall_check.py"], firewall_paths=("dbt/firewall_check.py",))
    assert d["action"] == "human"
    d = decide(findings={"reviewed_head": HEAD, "blocking": ["breaks the disclosure rules"]})
    assert d["action"] == "human"


OWNED = ["governance/policy.py"]


def test_item11_codeowners_with_findings_goes_to_the_agent():
    d = decide(findings=FINDING, changed_paths=OWNED, labels=["revision/1"])
    assert d["action"] == "revise" and not d["set_label"] and "agent revision loop" in rd.comment_body(d)


def test_item11_a_waiting_label_does_not_stop_the_agent():
    for events in (None, [PERSON], [BOT]):
        d = decide(findings=FINDING, labels=["state/waiting-human"], label_events=events)
        assert d["action"] == "revise" and not d["set_label"]
    d = decide(findings=FINDING, changed_paths=OWNED, labels=["state/waiting-human"], label_events=[BOT])
    assert d["action"] == "revise" and d["clear_label"]


def test_item11_codeowners_and_clean_is_final_approval_with_no_label():
    d = decide(changed_paths=OWNED)
    assert d["action"] == "human" and not d["approve"] and not d["set_label"] and not d["clear_label"]
    body = rd.comment_body(d)
    assert "ready for the code owner" in body and rd.WAITING_LABEL not in body


def test_item11_codeowners_and_red_checks_is_not_yet_for_a_person():
    d = decide(changed_paths=OWNED, check_runs=runs(**{rd.REQUIRED_CHECKS[0]: {"conclusion": "failure"}}))
    assert d["action"] == "none" and not d["set_label"]


def test_item11_the_label_is_set_for_the_cap_a_firewall_word_and_unreadable_findings():
    assert (lambda d: (d["action"], d["set_label"]))(decide(findings=FINDING, changed_paths=OWNED, labels=["revision/3"])) == ("human", True)
    d = decide(findings={"reviewed_head": HEAD, "blocking": ["leaks proprietary data"]}, changed_paths=OWNED)
    assert (d["action"], d["set_label"]) == ("human", True)
    d = decide(findings={"reviewed_head": HEAD, "blocking": ["x"]}, changed_paths=["dbt/firewall_check.py"], firewall_paths=("dbt/firewall_check.py",))
    assert (d["action"], d["set_label"]) == ("human", True)
    for bad in (None, {"reviewed_head": HEAD, "blocking": "none"}):
        d = decide(findings=bad, changed_paths=OWNED)
        assert (d["action"], d["set_label"]) == ("human", True)


def test_item11_a_policy_label_whose_cause_still_holds_is_not_cleared():
    d = decide(findings=FINDING, labels=["state/waiting-human", "revision/3"], label_events=[BOT])
    assert d["action"] == "human" and d["set_label"] and not d["clear_label"]


def test_item11_clean_on_an_ordinary_path_is_approved():
    assert decide()["action"] == "approve" and not decide()["set_label"]


def test_e40_policy_set_label_reads_the_latest_event_and_the_actor():
    assert rd.policy_set_label([PERSON, BOT]) and not rd.policy_set_label([BOT, PERSON]) and not rd.policy_set_label(None)
    assert rd.revision_round(["agent:work", "revision/2", "revision/1"]) == 2 and rd.revision_round([]) == 0


def test_e40_guarded_paths_file_gives_the_firewall_paths():
    paths = rd._firewall_paths(str(ROOT / "governance" / "policies" / "guarded_paths.yaml"))
    assert "dbt/firewall_check.py" in paths and "docs/key_numbers.json" not in paths and rd._firewall_paths(None) == ()


def _write(tmp_path, name, data):
    p = tmp_path / name
    p.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
    return str(p)


def _cli(tmp_path, findings, labels=()):
    return ["--pr", "7", "--head", HEAD, "--reviewed", HEAD, "--checks", _write(tmp_path, "c.json", runs()),
            "--files", _write(tmp_path, "f.json", ["dt/foo.py"]), "--codeowners", str(ROOT / ".github" / "CODEOWNERS"),
            "--findings", findings, "--labels", _write(tmp_path, "l.json", list(labels)), "--out", str(tmp_path / "d.json"),
            "--comment", str(tmp_path / "comment.md"), "--summary", str(tmp_path / "summary.md")]


def test_cli_approves_and_writes_one_summary_line(tmp_path):
    assert rd.main(_cli(tmp_path, _write(tmp_path, "r.json", {"reviewed_head": HEAD, "blocking": []}))) == 0
    assert json.loads((tmp_path / "d.json").read_text())["approve"] is True
    assert len((tmp_path / "summary.md").read_text().splitlines()) == 1
    assert not (tmp_path / "comment.md").exists()


def test_pending_names_the_required_checks_that_have_not_completed():
    assert rd.pending(runs(), HEAD) == []
    assert rd.pending(runs(**{rd.REQUIRED_CHECKS[1]: {"status": "queued", "conclusion": None}}), HEAD) == [rd.REQUIRED_CHECKS[1]]
    assert rd.pending(runs()[:1], HEAD) == list(rd.REQUIRED_CHECKS[1:])
    assert rd.pending(runs(), OTHER) == list(rd.REQUIRED_CHECKS)


def test_cli_pending_prints_the_names(tmp_path, capsys):
    assert rd.main(["pending", "--head", HEAD, "--checks", _write(tmp_path, "c.json", runs()[:2])]) == 0
    assert capsys.readouterr().out.split("\n")[:-1] == [rd.REQUIRED_CHECKS[2]]


def test_cli_writes_the_approval_body_only_when_approving(tmp_path):
    args = _cli(tmp_path, _write(tmp_path, "r.json", {"reviewed_head": HEAD, "blocking": []})) + ["--approval", str(tmp_path / "a.md")]
    rd.main(args)
    assert f"sha={HEAD}" in (tmp_path / "a.md").read_text()


def test_cli_refuses_on_a_missing_or_broken_findings_file(tmp_path):
    for name, text in (("missing.json", None), ("bad.json", "{not json")):
        path = str(tmp_path / name) if text is None else _write(tmp_path, name, text)
        assert rd.main(_cli(tmp_path, path)) == 0
        assert json.loads((tmp_path / "d.json").read_text())["approve"] is False
    assert not (tmp_path / "summary.md").exists() and (tmp_path / "comment.md").exists()


MODEL_OWNERS = "docs/charter/ @lead\n"
FIREWALL = ("dt/firewall/",)


def _tier(paths, lines=10):
    return rd.risk_tier(paths, lines, MODEL_OWNERS, FIREWALL)[0]


@pytest.mark.parametrize("paths", [
    ["docs/charter/x.md"], [".github/workflows/ci.yml"], [".github/actions/setup/action.yml"], ["dt/firewall/rules.py"],   # owner, workflow, action, firewall
    ["db/schema.sql"], ["dt/foo.py"], ["governance/x.py"],                                                                 # the data layer and the core
])
def test_high_risk_paths_are_high_whatever_the_size(paths):
    assert _tier(paths, 1) == "high"


@pytest.mark.parametrize("paths,lines", [(["docs/x.md"], 500), (["tests/unit/test_x.py"], 500), (["README.md"], 500), (["web/src/copy.ts"], rd.LOW_LINES)])
def test_documents_tests_and_small_changes_are_low(paths, lines):
    assert _tier(paths, lines) == "low"


@pytest.mark.parametrize("paths,lines", [(["web/src/copy.ts"], rd.LOW_LINES + 1), (["docs/key_numbers.json"], 500), (["orchestration/x.py", "docs/x.md"], 500)])
def test_other_code_is_standard(paths, lines):
    assert _tier(paths, lines) == "standard"


def test_the_decision_names_the_tier_in_the_comment_and_the_approval():
    low = decide(changed_paths=["docs/x.md"], changed_lines=3)
    assert low["tier"].startswith("low") and "Risk tier: low" in rd.approval_body("7", low)
    high = decide(findings={"reviewed_head": HEAD, "blocking": ["x"]}, changed_paths=["dt/foo.py"])
    assert high["tier"].startswith("high") and "Risk tier: high" in rd.comment_body(high)


def test_a_low_risk_change_approves_on_green_checks_and_empty_findings():
    assert decide(changed_paths=["docs/x.md"], changed_lines=3)["approve"]


def test_fast_state_is_red_wait_or_green():
    fast = rd.FAST_CHECKS
    assert rd.fast_state(runs(), HEAD) == "green"
    assert rd.fast_state(runs(**{fast[0]: {"conclusion": "failure"}}), HEAD) == "red"
    assert rd.fast_state(runs(**{fast[1]: {"conclusion": None, "status": "in_progress"}}), HEAD) == "wait"
    assert rd.fast_state(runs(**{rd.REQUIRED_CHECKS[1]: {"conclusion": "failure"}}), HEAD) == "green"   # the database check is not a fast check
    assert rd.fast_state(runs()[:1], HEAD) == "wait"


def test_the_tier_command_reads_the_files_and_the_checks(tmp_path, capsys):
    (tmp_path / "f").write_text(json.dumps([{"filename": "docs/x.md", "additions": 3, "deletions": 2}]), encoding="utf-8")
    (tmp_path / "c").write_text(json.dumps(runs()), encoding="utf-8")
    (tmp_path / "o").write_text(MODEL_OWNERS, encoding="utf-8")
    assert rd.main(["tier", "--head", HEAD, "--checks", str(tmp_path / "c"), "--files", str(tmp_path / "f"), "--codeowners", str(tmp_path / "o")]) == 0
    out = capsys.readouterr().out
    assert "fast=green" in out and "tier=low" in out
