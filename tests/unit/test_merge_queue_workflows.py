"""The merge queue (`merge_group`) and guard_diff.yml: in the queue the workflow file comes from the queue's commit, so the job judges with the merge group's base_sha copy of
governance/guard_diff.py, lays out its head_sha as the tree that script reads, and `fork-gate` never runs. (Kept apart from test_guard_diff.py, which is code of class
firewall_widening and stays with the project lead.) The gates.yml side is in test_contracts_tiers.py."""
import pathlib

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]


def test_in_the_merge_queue_the_base_shas_copy_judges_the_head_sha_tree_and_fork_gate_never_runs():
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "guard_diff.yml").read_text(encoding="utf-8"))
    on = wf.get("on") or wf.get(True)
    assert on["merge_group"] == {"types": ["checks_requested"]} and "pull_request" not in on
    job = wf["jobs"]["guard-diff"]
    steps = job["steps"]
    checkouts = [s for s in steps if str(s.get("uses", "")).startswith("actions/checkout")]
    assert len(checkouts) == 2                                              # one per event: test_guard_diff.py reads the first one's ref as the default branch
    by_event = {s["if"]: s for s in checkouts}
    pr_checkout = by_event["${{ github.event_name == 'pull_request_target' }}"]
    mg_checkout = by_event["${{ github.event_name == 'merge_group' }}"]
    assert checkouts[0] is pr_checkout and pr_checkout["with"]["ref"] == "${{ github.event.repository.default_branch }}"
    assert mg_checkout["with"]["ref"] == "${{ github.event.merge_group.base_sha }}"
    assert all(c["with"]["persist-credentials"] is False for c in checkouts) and "head_sha" not in str(checkouts)   # the queue's own tree is never what is checked out to judge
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
