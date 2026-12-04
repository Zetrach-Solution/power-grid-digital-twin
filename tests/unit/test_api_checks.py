"""GET /v1/checks: the latest result of each check, or its last `history` results, read from the check-result table. The parameters are closed, the member answer never names
the run, the producer, the audience or the row id (decision 0039), the SQL names one table and binds every value."""
import datetime
import json
import pathlib
import sys

import pytest
import yaml

REPO = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "tests" / "unit"))
from test_api_disclosure import call, resolve  # noqa: E402

from dt.api import app as api  # noqa: E402
from dt.api import store as pubstore  # noqa: E402
from dt.api.routes.checks import CHECK_DEFAULT_LIMIT, CHECK_MAX_HISTORY, CHECK_MAX_LIMIT  # noqa: E402
from dt.publish.check_result import expected as EXPECTED  # noqa: E402  (the module's own function, kept before any test patches it)

FIXED = {"code": "bad-request", "message": "invalid request"}
WHEN = datetime.datetime(2026, 11, 24, 5, 0, 1, 250000, tzinfo=datetime.UTC)
INTERNAL_ONLY = {"runId", "producer", "audience", "resultId"}
MEMBER_FIELDS = {"checkId", "subject", "columnName", "scope", "source", "status", "measured", "threshold", "detail", "failures", "durationMs", "checkedAt"}


def result_row(**kw):
    base = dict(result_id="00000000-0000-0000-0000-000000000001", checked_at=WHEN, check_id="C31", subject="publication", column_name=None, scope={},
                source="contract", status="pass", audience="member", measured=None, threshold=None, detail=None, failures=None, run_id="r1",
                producer="check_contracts@abc1234", duration_ms=12)
    base.update(kw)
    return base


class ResultTableDB:
    """Answers the check-result statement with fixed rows and records what it was asked."""

    def __init__(self, rows):
        self.rows, self.calls = rows, []

    def __call__(self, view, sql, params=()):
        self.calls.append((view, sql, params))
        assert "FROM metadata.check_result" in sql, sql
        return self.rows


def make(rows=None):
    db = ResultTableDB([result_row(), result_row(check_id="C32", status="fail", scope={"area": "KYUSHU", "fy": 2024}, detail="a table is missing")] if rows is None else rows)
    return db, api.create_app(pubstore.PubStore(db, "0.4.1"), resolve=resolve)


def get(app, audience, query=""):
    got = call(app, "/v1/checks", audience=audience, query=query)
    return got["status"], json.loads(got["body"])


def test_the_member_answer_has_the_twelve_fields_and_never_the_internal_ones():
    for audience in ("authenticated", "partner"):
        db, app = make()
        status, body = get(app, audience)
        assert status == 200 and len(body["results"]) == 2
        for r in body["results"]:
            assert set(r) == MEMBER_FIELDS and not set(r) & INTERNAL_ONLY
        assert body["results"][0]["checkedAt"] == "2026-11-24T05:00:01.250000Z" and body["results"][1]["scope"] == {"area": "KYUSHU", "fy": 2024}
        assert db.calls[0][0] == "member"


def test_the_internal_answer_adds_the_run_the_producer_and_the_audience_but_not_the_row_id():
    db, app = make()
    status, body = get(app, "internal")
    assert status == 200 and db.calls[0][0] == "internal"
    for r in body["results"]:
        assert set(r) == MEMBER_FIELDS | {"runId", "producer", "audience"} and "resultId" not in r
    assert body["results"][0]["runId"] == "r1" and body["results"][0]["producer"] == "check_contracts@abc1234" and body["results"][0]["audience"] == "member"


def test_no_audience_is_refused_before_the_store_is_asked():
    db, app = make()
    assert call(app, "/v1/checks")["status"] in (401, 403) and db.calls == []


@pytest.mark.parametrize("query", ["extra=1", "subject=publication&extra=1", "limit=0", "limit=1001", "limit=x", "limit=", "limit=-1", "limit=9999999999", "limit=5&limit=6",
                                   "subject=Upper", "subject=has%20space", "subject=" + "a" * 81, "subject=", "check_id=has%20space", "check_id=", "check_id=" + "C" * 81,
                                   "subject=a&subject=b", "history=0", f"history={CHECK_MAX_HISTORY + 1}", "history=x", "history=", "history=-1", "history=100",
                                   "history=2&history=3", "history=1.5"])
def test_an_unknown_parameter_or_a_bad_value_is_the_one_fixed_400_and_the_store_is_not_asked(query):
    db, app = make()
    assert get(app, "partner", query) == (400, FIXED), query
    assert db.calls == []


def test_the_parameters_reach_the_statement_as_bound_values_limit_defaults_to_200_and_history_to_1():
    db, app = make()
    assert get(app, "partner")[0] == 200
    assert db.calls[-1][2] == (None, None, None, None, False, 1, 200)
    assert get(app, "partner", "subject=flow_measured&check_id=C31&limit=1000")[0] == 200
    assert db.calls[-1][2] == ("flow_measured", "flow_measured", "C31", "C31", False, 1, 1000)
    assert get(app, "partner", "limit=1")[0] == 200 and db.calls[-1][2][-1] == 1
    assert get(app, "partner", f"history={CHECK_MAX_HISTORY}&limit=7")[0] == 200 and db.calls[-1][2][-2:] == (CHECK_MAX_HISTORY, 7)
    assert get(app, "internal", "history=14")[0] == 200 and db.calls[-1][2] == (None, None, None, None, True, 14, 200)


def test_the_statement_names_one_table_binds_every_value_and_keeps_the_last_rows_per_check_and_scope():
    db, app = make()
    get(app, "partner", "subject=x'%3B%20DROP%20TABLE%20t")                      # refused by the pattern: nothing reaches the database
    assert db.calls == []
    get(app, "partner", "subject=x&check_id=y&history=3")
    sql = db.calls[-1][1]
    assert sql.count("%s") == 7 and "'x'" not in sql and "'y'" not in sql and " 3" not in sql
    assert "PARTITION BY subject COLLATE \"C\", check_id COLLATE \"C\", scope::text ORDER BY checked_at DESC, result_id DESC" in sql
    assert sql.endswith("WHERE nth <= %s AND series <= %s ORDER BY subject COLLATE \"C\", check_id COLLATE \"C\", scope::text, checked_at DESC, result_id DESC")
    # the audience filter sits inside the ranked rows, so a member's history is ranked over member rows only
    assert sql.index("(%s OR audience = 'member')") < sql.index(") ranked") < sql.index("WHERE nth <= %s")
    assert sql.count("FROM metadata.check_result") == 1 and "FROM " + "pub" not in sql.replace("metadata.check_result", "")
    for word in ("INSERT", "UPDATE", "DELETE", "TRUNCATE", "pub_internal", "validation", "proprietary"):
        assert word not in sql, word


def test_an_empty_check_result_table_answers_an_empty_list():
    _, app = make(rows=[])
    status, body = get(app, "partner")
    assert status == 200 and body["results"] == [] and set(body) == {"results", "expected"}


def test_the_route_declares_the_coarsest_grain_and_the_one_table_it_reads():
    app = api.create_app(object(), resolve=resolve)
    op = app.openapi()["paths"]["/v1/checks"]["get"]
    assert op[api.GRAIN_KEY] == "area_hourly" and op[api.READS_KEY] == ["metadata.check_result"]


def test_a_run_id_is_not_a_parameter_of_the_checks():
    db, app = make()
    assert get(app, "partner", "run_id=r1")[0] == 400 and db.calls == []


def test_a_member_never_gets_an_internal_row_even_when_the_database_returns_one():
    rows = [result_row(), result_row(check_id="restore.dump", audience="internal", producer="restore_check@abc1234", detail="dumped 10 bytes")]
    for audience in ("authenticated", "partner"):
        db, app = make(rows=rows)
        status, body = get(app, audience)
        assert status == 200 and [r["checkId"] for r in body["results"]] == ["C31"]
        assert db.calls[-1][2][4] is False and "(%s OR audience = 'member')" in db.calls[-1][1]
    db, app = make(rows=rows)
    status, body = get(app, "internal")
    assert status == 200 and [r["checkId"] for r in body["results"]] == ["C31", "restore.dump"] and db.calls[-1][2][4] is True


# ---- history: the last N results of each check ------------------------------------------------------------------------------------------------

class RankingDB(ResultTableDB):
    """Does what the statement asks, read from its bound values: the filters and the audience (unless `leaky`, a database whose policy and filter both failed), then the
    last `history` rows of each (subject, check_id, scope), newest first (result_id breaks a tie), for the first `limit` of these series in byte order."""

    def __init__(self, rows, leaky=False):
        super().__init__(rows)
        self.leaky = leaky

    def __call__(self, view, sql, params=()):
        super().__call__(view, sql, params)
        subject, _, check_id, _, internal, history, limit = params
        kept = [r for r in self.rows if (subject is None or r["subject"] == subject) and (check_id is None or r["check_id"] == check_id)
                and (internal or self.leaky or r["audience"] == "member")]

        def series(r):
            return r["subject"].encode(), r["check_id"].encode(), json.dumps(r["scope"], sort_keys=True)

        out = []
        for key in sorted({series(r) for r in kept})[:limit]:
            out += sorted((r for r in kept if series(r) == key), key=lambda r: (r["checked_at"], r["result_id"]), reverse=True)[:history]
        return out


def run_row(n, **kw):
    """A result `n` hours after WHEN, with a row id that grows with n."""
    return result_row(result_id=f"00000000-0000-0000-0000-{n:012d}", checked_at=WHEN + datetime.timedelta(hours=n), **kw)


def ranked(rows, leaky=False):
    db = RankingDB(rows, leaky=leaky)
    return db, api.create_app(pubstore.PubStore(db, "0.4.1"), resolve=resolve)


def stamp(n):
    return (WHEN + datetime.timedelta(hours=n)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


HISTORY_ROWS = [run_row(3, check_id="C32", scope={"area": "TOHOKU"}), *(run_row(n) for n in (2, 5, 1, 4, 0)),
                *(run_row(n, check_id="C32", scope={"area": "KYUSHU"}, status="fail" if n == 6 else "pass") for n in (7, 6, 8))]


def test_history_answers_the_last_n_results_of_each_check_and_scope_newest_first_and_history_1_is_the_latest():
    db, app = ranked(HISTORY_ROWS)
    status, body = get(app, "partner", "history=3")
    assert status == 200 and db.calls[-1][2][-2:] == (3, 200)
    got = [(r["checkId"], r["scope"].get("area"), r["checkedAt"]) for r in body["results"]]
    assert got == [("C31", None, stamp(5)), ("C31", None, stamp(4)), ("C31", None, stamp(2)),
                   ("C32", "KYUSHU", stamp(8)), ("C32", "KYUSHU", stamp(7)), ("C32", "KYUSHU", stamp(6)),
                   ("C32", "TOHOKU", stamp(3))]
    assert body["results"][5]["status"] == "fail"
    latest = [(r["checkId"], r["scope"].get("area"), r["checkedAt"]) for r in get(app, "partner")[1]["results"]]
    assert latest == [("C31", None, stamp(5)), ("C32", "KYUSHU", stamp(8)), ("C32", "TOHOKU", stamp(3))]
    assert get(app, "partner", "history=1")[1] == get(app, "partner")[1]


def test_a_tie_on_checked_at_is_broken_by_the_row_id_so_the_history_is_the_same_every_time():
    rows = [result_row(result_id=f"00000000-0000-0000-0000-00000000000{i}", status=s) for i, s in ((1, "pass"), (3, "warn"), (2, "fail"))]
    _, app = ranked(rows)
    assert [r["status"] for r in get(app, "partner", "history=2")[1]["results"]] == ["warn", "fail"]


def test_history_is_bounded_by_the_constant_and_limit_counts_checks_not_rows():
    rows = [run_row(n) for n in range(CHECK_MAX_HISTORY + 10)] + [run_row(n, check_id="C32") for n in range(3)]
    db, app = ranked(rows)
    body = get(app, "partner", f"history={CHECK_MAX_HISTORY}")[1]["results"]
    assert [r["checkId"] for r in body] == ["C31"] * CHECK_MAX_HISTORY + ["C32"] * 3
    assert body[0]["checkedAt"] == stamp(CHECK_MAX_HISTORY + 9) and body[CHECK_MAX_HISTORY - 1]["checkedAt"] == stamp(10)
    asked = len(db.calls)
    assert get(app, "partner", f"history={CHECK_MAX_HISTORY + 1}") == (400, FIXED) and len(db.calls) == asked
    one = get(app, "partner", "history=3&limit=1")[1]["results"]
    assert [r["checkId"] for r in one] == ["C31"] * 3                      # one series, whole: a limit never cuts a series short


def test_a_member_history_never_holds_an_internal_row_and_counts_member_rows_only():
    rows = [run_row(n) for n in (0, 1, 2)] + [run_row(n, audience="internal", producer="restore_check@abc1234", detail="dumped 10 bytes") for n in (3, 4)]
    for audience in ("authenticated", "partner"):
        db, app = ranked(rows)
        status, body = get(app, audience, "history=2")
        assert status == 200 and db.calls[-1][2][4] is False
        assert [r["checkedAt"] for r in body["results"]] == [stamp(2), stamp(1)] and all(set(r) == MEMBER_FIELDS for r in body["results"])
    _, app = ranked(rows)
    internal = get(app, "internal", "history=2")[1]["results"]
    assert [(r["checkedAt"], r["audience"]) for r in internal] == [(stamp(4), "internal"), (stamp(3), "internal")]
    # the database's policy and the statement's filter both failed: the store's own look at each row still drops the internal ones
    _, app = ranked(rows, leaky=True)
    leaked = get(app, "partner", "history=5")[1]["results"]
    assert [r["checkedAt"] for r in leaked] == [stamp(2), stamp(1), stamp(0)] and not any(r["detail"] for r in leaked)


def test_the_contract_states_the_bounds_the_route_enforces():
    spec = yaml.safe_load((REPO / "dt" / "api" / "openapi.yaml").read_text(encoding="utf-8"))
    params = {p["name"]: p["schema"] for p in spec["paths"]["/v1/checks"]["get"]["parameters"]}
    assert (params["history"]["minimum"], params["history"]["maximum"], params["history"]["default"]) == (1, CHECK_MAX_HISTORY, 1)
    assert (params["limit"]["minimum"], params["limit"]["maximum"], params["limit"]["default"]) == (1, CHECK_MAX_LIMIT, CHECK_DEFAULT_LIMIT)


def test_an_empty_check_result_table_answers_an_empty_history():
    for audience in ("partner", "internal"):
        _, app = ranked([])
        status, body = get(app, audience, f"history={CHECK_MAX_HISTORY}")
        assert status == 200 and body["results"] == []


# ---- what is expected: each check a producer writes, with the interval its schedule declares (Zetrach-Solution/power-grid-dt-history#1808, proposal section 6.2) ---------------------------------------------
DECLARED = """\
tasks:
  PGDT_RestoreCheck:
    enabled: true
    triggers: [daily 04:10]
    actions:
      - command: '${PGDT_JOBS_CHECKOUT}\\.venv\\Scripts\\pythonw.exe'
        arguments: '"${PGDT_JOBS_CHECKOUT}\\db\\pub\\restore_check.py" --results-jsonl out.jsonl'
"""


def scheduled(tmp_path, monkeypatch, member_freshness=False):
    """An app whose expected checks come from a declared file in which a daily task runs the restore check; freshness rows member when asked."""
    from dt.api.routes import checks as route
    from dt.publish import check_result as cr

    path = tmp_path / "host_tasks.yaml"
    path.write_text(DECLARED, encoding="utf-8")
    (tmp_path / "dags").mkdir(exist_ok=True)                                     # no DAG runs a producer here: the host task alone sets an interval
    monkeypatch.setattr(route.check_result, "expected", lambda: EXPECTED(path, tmp_path / "dags"))
    if member_freshness:
        monkeypatch.setattr(cr, "freshness_audience", lambda: "member")
    return make()[1]


def test_the_internal_answer_lists_every_expected_check_with_its_derived_interval_and_where_it_comes_from(tmp_path, monkeypatch):
    app = scheduled(tmp_path, monkeypatch)
    expected = get(app, "internal")[1]["expected"]
    assert [(e["subject"], e["checkId"]) for e in expected] == [("flow_measured", "freshness.loaded_vs_published"), ("pipeline", "pipeline.hand_back"),
                                                                ("publication", "restore.dump"), ("publication", "restore.key_numbers"),
                                                                ("publication", "restore.migrations_and_privileges"), ("publication", "restore.restored")]
    assert all(set(e) == {"checkId", "subject", "source", "expectedEvery", "scheduledBy", "audience"} for e in expected)
    restore = [e for e in expected if e["source"] == "restore"]
    assert {(e["expectedEvery"], e["scheduledBy"], e["audience"]) for e in restore} == {("P1D", "PGDT_RestoreCheck", "internal")}
    assert (expected[0]["expectedEvery"], expected[0]["scheduledBy"]) == (None, None)          # nothing declared runs the freshness producer: no interval, never a guess
    assert (expected[1]["expectedEvery"], expected[1]["scheduledBy"], expected[1]["audience"]) == (None, None, "internal")   # nor the hand-back's row


def test_a_member_sees_only_the_expected_checks_whose_rows_are_member_rows_and_never_the_task(tmp_path, monkeypatch):
    app = scheduled(tmp_path, monkeypatch)
    for audience in ("authenticated", "partner"):
        assert get(app, audience)[1]["expected"] == []                    # the freshness and restore rows are internal today
    app = scheduled(tmp_path, monkeypatch, member_freshness=True)
    for audience in ("authenticated", "partner"):
        assert get(app, audience)[1]["expected"] == [{"checkId": "freshness.loaded_vs_published", "subject": "flow_measured", "source": "freshness", "expectedEvery": None}]


def test_subject_and_check_id_narrow_the_expected_checks_as_they_narrow_the_rows_and_limit_does_not(tmp_path, monkeypatch):
    app = scheduled(tmp_path, monkeypatch)
    assert {e["checkId"] for e in get(app, "internal", "subject=publication")[1]["expected"]} == {"restore.dump", "restore.restored", "restore.migrations_and_privileges",
                                                                                                 "restore.key_numbers"}
    assert [e["checkId"] for e in get(app, "internal", "check_id=restore.dump&limit=1")[1]["expected"]] == ["restore.dump"]
    assert len(get(app, "internal", "limit=1&history=2")[1]["expected"]) == 6
    assert get(app, "internal", "subject=nothing_here")[1]["expected"] == []


def test_the_route_reads_the_repository_declarations_once_when_the_app_is_built(monkeypatch):
    from dt.api.routes import checks as route
    from dt.publish import check_result as cr

    calls = []
    monkeypatch.setattr(route.check_result, "expected", lambda: calls.append(1) or EXPECTED())
    db, app = make()
    for _ in range(3):
        body = get(app, "internal")[1]
    assert calls == [1]
    assert {e["checkId"] for e in body["expected"]} == {c for checks in cr.producers().values() for c, *_ in checks}


def test_a_declared_file_that_cannot_be_read_stops_the_app_rather_than_serve_a_guessed_interval(tmp_path, monkeypatch):
    from dt.api.routes import checks as route

    monkeypatch.setattr(route.check_result, "expected", lambda: EXPECTED(tmp_path / "missing.yaml"))
    with pytest.raises(OSError):
        make()
