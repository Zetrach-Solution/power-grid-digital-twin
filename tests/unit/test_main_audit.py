"""governance/main_audit.py on fixed commits: it accepts merges the ruleset allowed and the project lead's own, lists a
bypass, and alarms on the rest (decision 0015 §4, decision 0046)."""
import importlib.util
import pathlib

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("main_audit", REPO / "governance" / "main_audit.py")
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)

CFG = {"bot_login": "pgdt-agents[bot]", "project_lead_login": "Zhihua-Zhong"}
BOT = {"login": "pgdt-agents", "type": "Bot"}
LEAD = {"login": "Zhihua-Zhong", "type": "User"}
BASE, HEAD, MERGE = "a" * 40, "b" * 40, "c" * 40
MERGED_AT = "2026-11-22T10:00:00Z"


def _checks(names=audit.CHECKS, conclusion="SUCCESS", at="2026-11-22T09:00:00Z"):
    return [{"name": n, "conclusion": conclusion, "completed_at": at} for n in names]


def _merge(parents=(BASE, HEAD), message="Merge pull request #9"):
    return {"sha": MERGE, "parents": list(parents), "author": "pgdt-agents[bot]", "message": message}


def _pr(merged_by=BOT, checks=None, head=HEAD):
    return {"number": 9, "head": head, "merged_by": merged_by, "merged_at": MERGED_AT,
            "checks": _checks() if checks is None else checks}


def test_an_agents_merge_with_every_required_check_green_is_accepted():
    ok, why = audit.classify(_merge(), _pr(), CFG)
    assert ok and why == "an agents merge of #9"


def test_a_check_that_is_not_required_does_not_make_an_agents_merge_an_alarm():
    red = _checks() + [{"name": "reviewer (live)", "conclusion": "FAILURE", "completed_at": "2026-11-22T09:30:00Z"}]
    assert audit.classify(_merge(), _pr(checks=red), CFG) == (True, "an agents merge of #9")
    assert audit.CHECKS == ("unit tests (no database)", "contracts, golden, imports (needs the database)")


def test_the_guard_of_the_result_is_the_third_required_check_from_the_day_the_ruleset_required_it():
    before, after = "2026-11-24T01:00:00Z", "2026-11-24T02:30:00Z"
    assert audit.required_checks(before) == audit.CHECKS and audit.required_checks(after) == audit.CHECKS + (audit.GUARD,)
    assert audit.GUARD == "guard of the result (C17 diff against the base)"
    two = _checks(at="2026-11-24T00:30:00Z")
    assert audit.missing_checks(two, audit.required_checks(before), before) == []              # a merge before the ruleset change is not an alarm for lacking it
    assert audit.missing_checks(two, audit.required_checks(after), after) == [f"{audit.GUARD}: no run at the head"]
    three = _checks(names=audit.CHECKS + (audit.GUARD,), at="2026-11-24T02:00:00Z")
    assert audit.missing_checks(three, audit.required_checks(after), after) == []
    red = _checks(names=audit.CHECKS, at="2026-11-24T02:00:00Z") + [{"name": audit.GUARD, "conclusion": "FAILURE", "completed_at": "2026-11-24T02:00:00Z"}]
    assert audit.missing_checks(red, audit.required_checks(after), after) == [f"{audit.GUARD}: FAILURE"]


@pytest.mark.parametrize("checks,want", [
    (_checks(conclusion="FAILURE"), "FAILURE"),
    (_checks(at="2026-11-22T11:00:00Z"), "passed only after the merge"),
    (_checks()[:1], "no run at the head"),
    (_checks() + [{"name": audit.CHECKS[1], "conclusion": "FAILURE", "completed_at": "2026-11-22T09:30:00Z"}], "FAILURE"),
])
def test_an_agents_merge_without_its_required_checks_alarms(checks, want):
    ok, why = audit.classify(_merge(), _pr(checks=checks), CFG)
    assert not ok and "without its required checks" in why and want in why


def test_a_skipped_database_job_counts_as_passed_as_github_counts_it():
    checks = _checks(audit.CHECKS[:1]) + _checks(audit.CHECKS[1:], conclusion="SKIPPED")
    assert audit.classify(_merge(), _pr(checks=checks), CFG)[0]


def test_the_project_leads_merge_is_accepted_and_a_bypass_is_listed_not_alarmed():
    assert audit.classify(_merge(), _pr(merged_by=LEAD), CFG) == (True, "the project lead's merge of #9")
    ok, why = audit.classify(_merge(), _pr(merged_by=LEAD, checks=[]), CFG)
    assert ok and "a bypass" in why


QUEUE = {"login": "github-merge-queue", "type": "Bot"}


def _queued(checks=None, head=HEAD, head_checks=()):
    pr = _pr(merged_by=QUEUE, checks=list(head_checks), head=head)
    pr["merge_checks"] = _checks() if checks is None else checks
    return pr


def test_a_queued_merge_with_every_required_check_at_the_main_commit_is_accepted():
    assert audit.classify(_merge(), _queued(), CFG) == (True, "a queued merge of #9")


def test_a_queued_merge_is_judged_at_the_merge_groups_head_not_at_the_pull_requests_head():
    assert audit.classify(_merge(), _queued(checks=[], head_checks=_checks()), CFG)[0] is False
    assert audit.classify(_merge(), _queued(checks=_checks(), head_checks=_checks(conclusion="FAILURE")), CFG)[0] is True


def test_a_queued_merge_with_a_failing_check_at_the_main_commit_alarms():
    ok, why = audit.classify(_merge(), _queued(checks=_checks(conclusion="FAILURE")), CFG)
    assert not ok and "merge queue merged #9 without its required checks" in why and "FAILURE" in why


def test_the_queues_actor_on_a_commit_whose_second_parent_is_not_the_pull_requests_head_alarms():
    ok, why = audit.classify(_merge(), _queued(head="d" * 40), CFG)
    assert not ok and "not the head of #9" in why


def test_only_the_queues_own_actor_makes_a_queued_merge():
    assert not audit.is_queue({"login": "github-merge-queue", "type": "User"}) and not audit.is_queue(None)
    other = _queued()
    other["merged_by"] = {"login": "someone", "type": "Bot"}
    assert audit.classify(_merge(), other, CFG)[0] is False


@pytest.mark.parametrize("merge,pr,want", [
    (_merge(parents=(BASE,)), None, "pushed straight to main"),
    (_merge(), None, "no pull request"),
    (_merge(), _pr(head="d" * 40), "not the head of #9"),
    (_merge(), _pr(merged_by={"login": "pgdt-agents", "type": "User"}), "neither the agents App nor the project lead"),
    (_merge(), _pr(merged_by={"login": "Zhihua-Zhong", "type": "Bot"}), "neither the agents App nor the project lead"),
    (_merge(), _pr(merged_by={"login": "someone", "type": "User"}), "neither the agents App nor the project lead"),
])
def test_everything_else_alarms(merge, pr, want):
    ok, why = audit.classify(merge, pr, CFG)
    assert not ok and want in why


def _revert(author="pgdt-agents[bot]", parent=MERGE, named=MERGE):
    return {"sha": "e" * 40, "parents": [parent], "author": author, "message": f"Revert #9\n\nGate-Revert: #9 {named}\n"}


def _history(tree_before="T0", tree_revert="T0"):
    commits = {MERGE: _merge()}
    trees = {BASE: tree_before, "e" * 40: tree_revert}
    return commits.get, trees.get


def test_a_direct_gate_revert_from_before_reverts_went_through_pull_requests_is_checked_by_what_it_undoes():
    commit_of, tree_of = _history()
    assert audit.classify(_revert(), None, CFG, commit_of, tree_of) == (True, "a gate revert of #9")
    for bad, want in ((_revert(author="someone"), "did not author"), (_revert(parent="f" * 40), "not this commit's only parent"),
                      (_revert(named="f" * 40, parent="f" * 40), "not this commit's only parent")):
        ok, why = audit.classify(bad, None, CFG, commit_of, tree_of)
        assert not ok and want in why
    commit_of, tree_of = _history(tree_revert="T1")
    ok, why = audit.classify(_revert(), None, CFG, commit_of, tree_of)
    assert not ok and "tree is not what main held" in why


def test_the_app_login_is_matched_in_its_bare_graphql_form():
    assert audit.bot_bare_login(CFG) == "pgdt-agents"
    assert audit.is_bot(BOT, CFG) and not audit.is_bot({"login": "pgdt-agents[bot]", "type": "Bot"}, CFG)


def test_the_config_is_read_from_a_ref_and_fails_closed(monkeypatch):
    class R:
        def __init__(self, rc, out):
            self.returncode, self.stdout, self.stderr = rc, out, ""
    monkeypatch.setattr(audit, "_git", lambda *a: R(0, "bot_login: x[bot]\nproject_lead_login: y\n"))
    assert audit.load_config()["project_lead_login"] == "y"
    for r in (R(1, ""), R(0, "bot_login: x[bot]\n")):
        monkeypatch.setattr(audit, "_git", lambda *a, r=r: r)
        with pytest.raises(SystemExit):
            audit.load_config()


def test_the_real_config_names_both_accounts():
    import yaml
    cfg = yaml.safe_load((REPO / audit.CONFIG).read_text(encoding="utf-8"))
    assert cfg["bot_login"] == "pgdt-agents[bot]" and cfg["project_lead_login"] == "Zhihua-Zhong" and cfg["live_since"]


def test_the_real_config_pins_the_label_go_by_its_graphql_node_id():
    """pgdt-ops' governance/go_check.py reads go_label_id from this file, so the pin's test lives beside the file."""
    import re

    import yaml
    cfg = yaml.safe_load((REPO / audit.CONFIG).read_text(encoding="utf-8"))
    assert re.fullmatch(r"LA_[A-Za-z0-9_-]{10,}", cfg["go_label_id"])


def test_the_scheduled_run_audits_a_window_and_a_dispatch_can_ask_for_everything():
    """Walked in full (about 1,300 commits, three GitHub calls each) the scheduled run was cancelled at its 15-minute limit every time (2026-11-22)."""
    import yaml
    wf = yaml.safe_load((REPO / ".github" / "workflows" / "main_audit.yml").read_text(encoding="utf-8"))
    on = wf.get("on") or wf.get(True)
    assert on["workflow_dispatch"]["inputs"]["full"]["default"] is False
    job = wf["jobs"]["audit"]
    assert job["timeout-minutes"] >= 90
    run = next(s["run"] for s in job["steps"] if s.get("name") == "audit main")
    assert '--before="3 days ago"' in run and "--since" in run and 'FULL" != "true"' in run


def test_every_merge_starts_an_audit_and_a_replaced_pending_run_loses_nothing():
    """A push to main starts a run (the schedule alone was dropped or delayed for hours); the window covers what a coalesced run would have audited."""
    import yaml
    wf = yaml.safe_load((REPO / ".github" / "workflows" / "main_audit.yml").read_text(encoding="utf-8"))
    on = wf.get("on") or wf.get(True)
    assert on["push"]["branches"] == ["main"] and "schedule" in on and "workflow_dispatch" in on
    assert wf["concurrency"] == {"group": "main-audit", "cancel-in-progress": False}          # a run in progress is never cancelled by the next merge
    run = next(s["run"] for s in wf["jobs"]["audit"]["steps"] if s.get("name") == "audit main")
    assert "FULL" in run and '--before="3 days ago"' in run                                       # a push run audits the same three-day window: the newest run covers the replaced one


def test_a_full_walk_runs_weekly_and_a_timeout_is_a_red_run_with_its_own_line():
    import yaml
    text = (REPO / ".github" / "workflows" / "main_audit.yml").read_text(encoding="utf-8")
    wf = yaml.safe_load(text)
    crons = [c["cron"] for c in (wf.get("on") or wf.get(True))["schedule"]]
    assert "43 2 * * 0" in crons and len(crons) == 2 and "github.event.schedule == '43 2 * * 0'" in text
    assert "timeout 105m" in text and "timed out at $done of $total commits" in text
    assert wf["jobs"]["audit"]["timeout-minutes"] > 105         # the audit stops itself first, so the run reads red and not cancelled


def _fake_main(monkeypatch, commits, explained):
    monkeypatch.setattr(audit, "_fetch_main", lambda: None)
    monkeypatch.setattr(audit, "load_config", lambda ref="origin/main": {**CFG, "live_since": "0" * 40})
    monkeypatch.setattr(audit, "_git", lambda *a: type("P", (), {"returncode": 0, "stdout": ""})())
    monkeypatch.setattr(audit, "first_parent_commits", lambda since: commits)
    monkeypatch.setattr(audit, "pull_request_of", lambda sha: None)
    monkeypatch.setattr(audit, "load_exceptions", lambda ref="origin/main": explained)


def test_an_explained_commit_is_printed_and_does_not_turn_the_run_red(monkeypatch, capsys):
    bad = {"sha": "d" * 40, "parents": [BASE, HEAD], "author": "a", "author_email": "a@x", "message": "Merge pull request #1"}
    entry = {"sha": "d" * 40, "pr": 1, "reason": "a known gap", "date": "2026-11-04", "approved_by": "Lead 2026-11-23"}
    _fake_main(monkeypatch, [bad], {"d" * 40: entry})
    assert audit.main([]) == 0
    out = capsys.readouterr().out
    assert "explained ddddddd #1: a known gap (Lead 2026-11-23)" in out and "1 explained" in out and "0 alarm(s)" in out
    _fake_main(monkeypatch, [bad], {})                          # the same commit without an entry is an alarm
    assert audit.main([]) == 1


def test_an_exception_matches_the_full_sha_only_and_a_new_alarm_stays_red(monkeypatch):
    other = {"sha": "e" * 40, "parents": [BASE, HEAD], "author": "a", "author_email": "a@x", "message": "Merge pull request #2"}
    _fake_main(monkeypatch, [other], {"d" * 40: {"sha": "d" * 40}})
    assert audit.main([]) == 1


def test_the_exceptions_file_lists_the_two_explained_commits_and_ignores_half_entries(monkeypatch):
    real = audit.load_exceptions("HEAD") if audit._git("cat-file", "-e", "HEAD:" + audit.EXCEPTIONS).returncode == 0 else None
    if real is not None:
        assert {"9b15985dcb82b67b183b9c68d07f3e353d65b79e", "9c547ec83fb70b62e86aca5c29bddc68bce6abd0"} <= set(real)
    good = "a" * 40
    text = f"exceptions:\n  - {{sha: {good}, pr: 1, reason: r, date: 2026-11-04, approved_by: Lead}}\n  - {{sha: abc1234, pr: 2, reason: r, date: 2026-11-04, approved_by: Lead}}\n  - {{sha: {'b' * 40}, pr: 3, reason: r}}\n"
    monkeypatch.setattr(audit, "_git", lambda *a: type("P", (), {"returncode": 0, "stdout": text})())
    assert set(audit.load_exceptions()) == {good}
