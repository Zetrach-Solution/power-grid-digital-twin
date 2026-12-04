"""conf/deploy/dora.py (Zetrach-Solution/power-grid-dt-history#1772): the four DORA metrics from recorded production deployments and release tags, on a fixture whose answers are worked by hand."""
import importlib.util
import json
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("dora", ROOT / "conf" / "deploy" / "dora.py")
dora = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dora)

A, B, C, D, E, F = ("a" * 40), ("b" * 40), ("c" * 40), ("d" * 40), ("e" * 40), ("f" * 40)


def dep(id_, ref, sha, created, states=(), task="promote", payload=None):
    return {"id": id_, "ref": ref, "sha": sha, "task": task, "environment": "production", "created_at": created, "payload": payload or {},
            "statuses": [{"id": id_ * 10 + i, "state": s, "created_at": t} for i, (s, t) in enumerate(states)]}


DEPLOYMENTS = [
    # grid-0.6.0: succeeds
    dep(1, "grid-0.6.0", A, "2026-11-02T00:00:00Z", [("in_progress", "2026-11-02T00:00:01Z"), ("success", "2026-11-02T01:00:00Z"), ("inactive", "2026-11-05T02:00:00Z")]),
    # grid-0.6.1: succeeds, then is rolled back to grid-0.6.0 (a failed change, restored in 1 h)
    dep(2, "grid-0.6.1", B, "2026-11-05T00:00:00Z", [("success", "2026-11-05T02:00:00Z")]),
    dep(3, "grid-0.6.0", A, "2026-11-05T03:00:00Z", [("success", "2026-11-05T04:00:00Z")], task="rollback", payload={"rolled_back_from_tag": "grid-0.6.1"}),
    # grid-0.6.2: its deploy fails (a failed change, restored by grid-0.6.3 29 h later)
    dep(4, "grid-0.6.2", C, "2026-11-08T00:00:00Z", [("failure", "2026-11-08T01:00:00Z")]),
    dep(5, "grid-0.6.3", D, "2026-11-09T00:00:00Z", [("success", "2026-11-09T06:00:00Z")]),
    # grid-0.6.4: still pending
    dep(6, "grid-0.6.4", E, "2026-11-10T00:00:00Z", [("in_progress", "2026-11-10T00:00:01Z")]),
    # Actions' own deployment of the job's environment: not a record
    dep(7, "main", F, "2026-11-10T00:00:00Z", [("success", "2026-11-10T00:01:00Z")], task="deploy"),
    # the other product, and one promotion before the window
    dep(8, "data-platform-0.3.0", F, "2026-11-03T00:00:00Z", [("success", "2026-11-03T00:30:00Z")]),
    dep(9, "grid-0.5.9", F, "2026-10-20T00:00:00Z", [("failure", "2026-10-20T01:00:00Z")]),
]
TAGS = [{"name": "grid-0.5.1", "date": "2026-10-22T00:00:00Z"}, {"name": "grid-0.6.0", "date": "2026-11-01T23:00:00Z"},
        {"name": "grid-0.6.1", "date": "2026-11-04T23:00:00Z"}, {"name": "grid-0.6.2", "date": "2026-11-07T23:00:00Z"},
        {"name": "grid-0.6.3", "date": "2026-11-08T23:00:00Z"}, {"name": "data-platform-0.2.1", "date": "2026-10-28T00:00:00Z"},
        {"name": "data-platform-0.3.0", "date": "2026-11-02T23:00:00Z"}, {"name": "estimate-0.6.5", "date": "2026-09-01T00:00:00Z"}]
COMMITS = {
    # grid-0.6.0 has no earlier production record: its base is the previous grid tag, grid-0.5.1 (commits 25 h and 13 h before its success)
    f"grid-0.5.1...{A}": ["2026-11-01T00:00:00Z", "2026-11-01T12:00:00Z"],
    f"{A}...{B}": ["2026-11-04T02:00:00Z"],                       # 24 h
    # grid-0.6.3's base is what production served just before it: grid-0.6.0 again, after the rollback
    f"{A}...{D}": ["2026-11-08T06:00:00Z"],                       # 24 h
    f"data-platform-0.2.1...{F}": ["2026-11-02T00:30:00Z"],       # 24 h
}


def report():
    return dora.metrics(DEPLOYMENTS, TAGS, between, dora.when("2026-11-01"), dora.when("2026-11-15"))


def between(base, head):
    times = COMMITS.get(f"{base}...{head}", [])
    return times, len(times)


def test_deployment_frequency_counts_successful_promotions_per_week_and_rollbacks_beside_them():
    g = report()["by_product"]["grid"]["deployment_frequency"]
    assert g == {"successful_promotions": 3, "weeks": 2.0, "per_week": 1.5, "successful_rollbacks": 1}


def test_lead_time_runs_from_each_commit_to_the_promotion_that_brought_it():
    assert report()["by_product"]["grid"]["lead_time_hours"] == {"commits": 4, "commits_total": 4, "truncated": False, "promotions_without_base": 0,
                                                                 "median": 24.0, "p90": 25.0}
    assert report()["by_product"]["data-platform"]["lead_time_hours"]["median"] == 24.0


def test_overall_sums_the_products_counts_and_takes_medians_over_their_union():
    o = report()["overall"]
    assert o["deployment_frequency"] == {"successful_promotions": 4, "weeks": 2.0, "per_week": 2.0, "successful_rollbacks": 1}
    assert o["lead_time_hours"] == {"commits": 5, "commits_total": 5, "truncated": False, "promotions_without_base": 0, "median": 24.0, "p90": 25.0}
    assert o["change_failure_rate"] == {"failed": 2, "ended": 5, "pending": 1, "rate": 0.4}
    assert o["time_to_restore_hours"] == {"restored": 2, "by_rollback": 1, "not_restored": 0, "median": 15.0}


def test_a_comparison_cut_short_is_reported_as_truncated_with_its_total():
    def short(base, head):
        times, _ = between(base, head)
        return times[:1], len(times) + 300
    lt = dora.metrics(DEPLOYMENTS, TAGS, short, dora.when("2026-11-01"), dora.when("2026-11-15"))["by_product"]["grid"]["lead_time_hours"]
    assert (lt["commits"], lt["commits_total"], lt["truncated"]) == (3, 904, True)


def test_a_promotion_with_no_base_is_counted_beside_the_lead_time():
    ds = [dep(1, "grid-0.6.0", A, "2026-11-02T00:00:00Z", [("success", "2026-11-02T01:00:00Z")])]
    lt = dora.metrics(ds, [], between, dora.when("2026-11-01"), dora.when("2026-11-08"))["by_product"]["grid"]["lead_time_hours"]
    assert lt["promotions_without_base"] == 1 and lt["commits"] == 0 and lt["median"] is None


def test_the_compare_is_read_100_a_page_until_its_total():
    pages = {1: [{"commit": {"committer": {"date": f"2026-11-01T00:00:{i % 60:02d}Z"}}} for i in range(100)],
             2: [{"commit": {"committer": {"date": "2026-11-01T01:00:00Z"}}} for _ in range(20)]}
    asked = []

    def fetch(path):
        asked.append(path)
        page = int(path.rsplit("page=", 1)[1])
        return {"total_commits": 120, "commits": pages.get(page, [])}
    times, total = dora.compare_commits("o/r", "x", "y", fetch=fetch)
    assert (len(times), total) == (120, 120) and len(asked) == 2 and "per_page=100" in asked[0]


def test_a_list_read_100_a_page_stops_when_the_last_page_allowed_is_full():
    full = [{"id": i} for i in range(100)]
    assert len(dora.paged("repos/o/r/git/matching-refs/tags/", fetch=lambda p: full if p.endswith("page=1") else full[:5])) == 105
    with pytest.raises(SystemExit, match="may be incomplete"):
        dora.paged("repos/o/r/git/matching-refs/tags/", fetch=lambda p: full, max_pages=3)


def test_change_failure_rate_counts_failed_and_rolled_back_promotions_over_those_that_ended():
    assert report()["by_product"]["grid"]["change_failure_rate"] == {"failed": 2, "ended": 4, "pending": 1, "rate": 0.5}


def test_time_to_restore_runs_from_the_failure_or_the_rollback_to_the_next_success():
    assert report()["by_product"]["grid"]["time_to_restore_hours"] == {"restored": 2, "by_rollback": 1, "not_restored": 0, "median": 15.0}


def test_an_unrestored_failure_is_counted_apart():
    ds = [dep(1, "grid-0.6.0", A, "2026-11-02T00:00:00Z", [("success", "2026-11-02T01:00:00Z")]),
          dep(2, "grid-0.6.1", B, "2026-11-03T00:00:00Z", [("failure", "2026-11-03T01:00:00Z")])]
    m = dora.metrics(ds, [], lambda b, h: ([], 0), dora.when("2026-11-01"), dora.when("2026-11-08"))["by_product"]["grid"]
    assert m["time_to_restore_hours"] == {"restored": 0, "by_rollback": 0, "not_restored": 1, "median": None}
    assert m["change_failure_rate"]["rate"] == 0.5


def test_time_to_restore_is_computed_from_rollbacks_by_digest_as_promote_records_them():
    """The records as conf/deploy/promote.py writes them (decision 0051, slice 5): each grid record carries its digests, a rollback copies its target's."""
    spec = importlib.util.spec_from_file_location("promote_for_dora", ROOT / "conf" / "deploy" / "promote.py")
    pr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pr)

    def images(ch):
        return {"pgdt-api": "sha256:" + ch * 64, "pgdt-web": "sha256:" + chr(ord(ch) + 1) * 64}

    def written(id_, plan, created, states):
        body = pr.deployment_body(plan, "")
        return dep(id_, body["ref"], plan["sha"], created, states, task=body["task"], payload=body["payload"])

    def promoted(id_, tag, sha, ch, created, states):
        return written(id_, {"action": "promote", "tag": tag, "sha": sha, "product": "grid", "images": images(ch)}, created, states)

    ds = [written(1, {"action": "promote", "tag": "grid-0.6.0", "sha": A, "product": "grid"}, "2026-11-01T00:00:00Z",
                  [("success", "2026-11-01T01:00:00Z")]),                                              # recorded before digests
          promoted(2, "grid-0.6.1", B, "a", "2026-11-02T00:00:00Z", [("success", "2026-11-02T01:00:00Z")]),
          promoted(3, "grid-0.6.2", C, "c", "2026-11-03T00:00:00Z", [("failure", "2026-11-03T01:00:00Z")])]   # its deploy failed
    plan = pr.plan_rollback(ds)
    assert (plan["tag"], plan["images"]) == ("grid-0.6.1", images("a"))
    ds.append(written(4, plan, "2026-11-03T01:30:00Z", [("success", "2026-11-03T02:00:00Z")]))             # restored 1 h after the failure
    ds.append(promoted(5, "grid-0.6.3", D, "e", "2026-11-04T00:00:00Z", [("success", "2026-11-04T01:00:00Z")]))
    plan = pr.plan_rollback(ds)                                                                          # 0.6.3 succeeded and is rolled back
    assert (plan["tag"], plan["target_deployment"], plan["images"]) == ("grid-0.6.1", 4, images("a"))
    ds.append(written(6, plan, "2026-11-04T03:00:00Z", [("failure", "2026-11-04T03:10:00Z")]))
    ds.append(written(7, {**plan, "rolled_back_from": 6}, "2026-11-04T03:20:00Z", [("success", "2026-11-04T03:30:00Z")]))  # run again
    m = dora.metrics(ds, [], lambda b, h: ([], 0), dora.when("2026-11-01"), dora.when("2026-11-08"))["by_product"]["grid"]
    # 0.6.2: failure 11-03 01:00, restored by the rollback's success at 02:00 (1 h); 0.6.3: from the first rollback's creation, 11-04 03:00, to the
    # second rollback's success at 03:30 (0.5 h): the failed rollback restores nothing
    assert m["time_to_restore_hours"] == {"restored": 2, "by_rollback": 2, "not_restored": 0, "median": 0.75}
    assert m["change_failure_rate"] == {"failed": 2, "ended": 4, "pending": 0, "rate": 0.5}
    assert m["deployment_frequency"]["successful_rollbacks"] == 2


def test_the_report_names_its_window_records_and_the_release_tags_in_it():
    r = report()
    assert r["recorded_deployments"] == 8                              # Actions' own deployment is not one
    assert r["release_tags_in_window"] == ["data-platform-0.3.0", "grid-0.6.0", "grid-0.6.1", "grid-0.6.2", "grid-0.6.3"]
    assert set(r["by_product"]) == {"grid", "data-platform"}


def test_no_records_gives_empty_metrics_not_an_error():
    r = dora.metrics([], TAGS, lambda b, h: ([], 0), dora.when("2026-10-01"), dora.when("2026-11-01"))
    assert r["recorded_deployments"] == 0 and r["by_product"] == {} and r["release_tags_in_window"] == ["data-platform-0.2.1", "grid-0.5.1"]


def test_the_command_reads_a_saved_record(tmp_path, capsys):
    f = tmp_path / "saved.json"
    f.write_text(json.dumps({"deployments": DEPLOYMENTS, "tags": TAGS, "commits": COMMITS}), encoding="utf-8")
    assert dora.main(["--since", "2026-11-01", "--until", "2026-11-15", "--from-json", str(f)]) == 0
    assert json.loads(capsys.readouterr().out) == json.loads(json.dumps(report()))
