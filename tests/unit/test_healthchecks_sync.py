"""orchestration/healthchecks_sync.py: monitors as code. Idempotent, plan by default, and neither the API key nor a ping URL is ever printed."""
import contextlib
import io
import json
import pathlib
import sys
import types
import urllib.error

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "orchestration"))
import healthchecks_sync as hs  # noqa: E402

from dt.publish import check_result as cr  # noqa: E402

KEY = "api-key-secret"
HOST = "https://hc-ping.com/"


class FakeApi:
    """The slice of the Healthchecks API the script uses: list checks, and upsert by name."""

    def __init__(self, preset=None, fail_post=None, fail_list=None, fail_body=b"", limit=None):
        self.checks = {c["name"]: c for c in (preset or [])}
        self.calls = []
        self.fail_post, self.fail_list, self.fail_body = fail_post, fail_list, fail_body
        self.limit = limit  # when set, a create past this many checks is answered 403, as the account's plan does

    @contextlib.contextmanager
    def __call__(self, req, timeout):
        method, path = req.get_method(), req.full_url.split("/api/v3", 1)[1]
        self.calls.append((method, path))
        assert req.get_header("X-api-key") == KEY
        if method == "GET":
            if self.fail_list:
                raise urllib.error.HTTPError(req.full_url, self.fail_list, "x", {}, io.BytesIO(self.fail_body))
            yield self._resp(200, {"checks": list(self.checks.values())})
            return
        if self.fail_post:
            raise urllib.error.HTTPError(req.full_url, self.fail_post, "x", {}, io.BytesIO(self.fail_body))
        body = json.loads(req.data)
        had = body["name"] in self.checks
        if not had and self.limit is not None and len(self.checks) >= self.limit:
            raise urllib.error.HTTPError(req.full_url, 403, "x", {}, io.BytesIO(self.fail_body))
        self.checks[body["name"]] = {"name": body["name"], "timeout": body["timeout"], "grace": body["grace"],
                                     "ping_url": HOST + "uuid-" + body["name"]}
        yield self._resp(200 if had else 201, self.checks[body["name"]])

    @staticmethod
    def _resp(status, payload):
        return types.SimpleNamespace(status=status, read=lambda: json.dumps(payload).encode())


def state(tmp_path, key=KEY):
    (tmp_path / "secrets").mkdir(exist_ok=True)
    if key:
        (tmp_path / "secrets" / "healthchecks_api.key").write_text(key + "\n", encoding="utf-8")
    return tmp_path


def url_file(tmp_path, k):
    return tmp_path / "secrets" / f"healthchecks_{k}.url"


FIVE_MINUTE = {"t0", "members-site", "docker-engine", "members-api", "pub-database"}   # every 5 minutes: t0 by the WSL timer, the rest by PGDT_LivenessPing
WATCHDOG = {"watchdog-databases", "watchdog-exposure"}   # pinged every 10 minutes by governance/watchdog.py
PLAN = hs.plan()                                                   # each check's name, period, grace and description, the periods read from the declarations
NEW = len(hs.CHECKS) - len(hs.UPDATE_ONLY)                         # the checks sync creates: all but the hand-made one
T0_OLD = {"name": "pgdt-host-liveness", "timeout": 300, "grace": 36000, "ping_url": HOST + "uuid-t0"}   # the hand-made check as it was: grace 10 h
# pgdt-svc's checks, one per job class (#740): (period read from the timer's longest gap between two runs, grace). The pgBackRest backups (full,
# diff, incr) have no check of their own: warehouse-pitr-check-svc's hourly freshness judge carries their outcome. The drill's period is the
# first Sundays' 35 days apart.
SVC_PERIOD_GRACE = {"warehouse-backup-svc": (86400, 3600), "airflow-db-backup-svc": (86400, 3600), "offsite-backup-svc": (86400, 12600),
                    "warehouse-pitr-check-svc": (3600, 2 * 3600), "restore-drill-svc": (35 * 86400, 10 * 3600)}
# pgdt-prd's backups and off-site copy (#809): (period, grace), the publication backup and the off-site copy past their units' 3-hour limit.
PRD_PERIOD_GRACE = {"keycloak-backup-prd": (86400, 3600), "pub-backup-prd": (86400, 12600), "offsite-backup-prd": (86400, 12600)}
# Out of the table (the free plan's limit): the per-run pgBackRest checks, the frozen Windows warehouse's backup and the disabled WSL Airflow
# database backup, retired; and the three WSL backup and off-site checks, still pinged by their live timers and kept on the account by
# hand until #468 or #744 (decision 0070). healthchecks_sync never deletes a check; the Lead deletes each by hand.
RETIRED = {"warehouse-pitr-full-svc", "warehouse-pitr-diff-svc", "warehouse-pitr-incr-svc", "warehouse-backup-wsl", "airflow-db-backup-wsl",
           "pub-backup-wsl", "keycloak-backup-wsl", "offsite-backup-wsl"}


def test_the_plan_lists_the_esi_accounts_checks_with_periods_read_from_their_timers(tmp_path):
    """Issue #740: the backups of pgdt-svc have checks, their periods read from the timers' OnCalendar= lines, and the plan would create them."""
    svc = set(SVC_PERIOD_GRACE)
    assert svc <= set(PLAN) and all(PLAN[k][0] == f"pgdt-{k}" for k in svc)
    assert {k: PLAN[k][1:3] for k in svc} == SVC_PERIOD_GRACE
    out = hs.sync(state(tmp_path), apply=False, opener=FakeApi(preset=[T0_OLD]))
    assert all(out[k] == "would create" for k in svc)
    assert not RETIRED & set(hs.CHECKS) and not RETIRED & set(PLAN)


def test_the_plan_lists_the_production_accounts_backup_checks_with_periods_read_from_their_timers(tmp_path):
    """Issue #809: pgdt-prd's Keycloak backup, publication backup and off-site copy each have a check, made room for by the WSL checks
    that give way at #468 or #744; the plan would create them."""
    prd = set(PRD_PERIOD_GRACE)
    assert prd <= set(PLAN) and all(PLAN[k][0] == f"pgdt-{k}" for k in prd)
    assert {k: PLAN[k][1:3] for k in prd} == PRD_PERIOD_GRACE
    out = hs.sync(state(tmp_path), apply=False, opener=FakeApi(preset=[T0_OLD]))
    assert all(out[k] == "would create" for k in prd)


def test_the_declared_checks_fit_the_plan():
    """The account is on Healthchecks' free plan (ACCOUNT_CHECK_LIMIT) and the project spends nothing extra: since check-results-prd (#494) the
    table uses every slot, so a new check means retiring one first."""
    assert len(hs.CHECKS) == hs.ACCOUNT_CHECK_LIMIT and hs.declared_over_limit() == ""


def test_the_table_is_the_host_jobs_the_two_dags_the_liveness_check_the_four_availability_checks_and_the_two_watchdog_checks():
    assert [v[0] for v in hs.CHECKS.values()] == ["pgdt-pub-backup-prd",
                                                  "pgdt-seal-backups",
                                                  "pgdt-keycloak-backup-prd", "pgdt-offsite-backup-prd",
                                                  "pgdt-warehouse-backup-svc", "pgdt-airflow-db-backup-svc", "pgdt-offsite-backup-svc",
                                                  "pgdt-warehouse-pitr-check-svc", "pgdt-restore-drill-svc",
                                                  "pgdt-retention",
                                                  "pgdt-verify",
                                                  "pgdt-check-results", "pgdt-check-results-prd", "pgdt-host-liveness",
                                                  "pgdt-members-site", "pgdt-docker-engine", "pgdt-members-api", "pgdt-pub-database",
                                                  "pgdt-watchdog-databases", "pgdt-watchdog-exposure"]
    # one check per job class of pgdt-svc (#740), the pgBackRest backups monitored by their outcome, and pgdt-prd's check results (#494) and
    # backups (#809): 20 checks, every slot of the free plan
    assert len(hs.CHECKS) == 20 and hs.declared_over_limit() == ""
    # a daily job's grace is an hour unless its run may last longer: the sealed copy pings after the night's copy ends, and pgdt_verify's five task
    # limits add up to 107 minutes (the warehouse backup's timer stops a run at 30 minutes), and the off-site copies' uploads and pgdt-prd's
    # publication backup may take their units' 3 hours; pgdt-svc's pgBackRest check and drill checks cover their units' runs with margin
    assert {k: PLAN[k][1:3] for k in hs.GRACE} == {"seal-backups": (86400, 5400), "verify": (86400, 7200),
                                                   **{k: v for k, v in PRD_PERIOD_GRACE.items() if k in hs.GRACE},
                                                   **{k: v for k, v in SVC_PERIOD_GRACE.items() if k in hs.GRACE}}
    assert set(hs.GRACE) >= set(SVC_PERIOD_GRACE) - {"warehouse-backup-svc", "airflow-db-backup-svc"}
    assert set(hs.GRACE) >= set(PRD_PERIOD_GRACE) - {"keycloak-backup-prd"}
    assert all(PLAN[k][1:3] == (86400, 3600) for k in hs.CHECKS if k not in FIVE_MINUTE | WATCHDOG | set(hs.GRACE))
    assert all(PLAN[k][1:3] == (600, 1200) for k in WATCHDOG)
    assert all(PLAN[k][1:3] == (300, 600) for k in FIVE_MINUTE) and hs.UPDATE_ONLY == {"t0"}
    for key, job in [("keycloak-backup-prd", "pgdt-prd-keycloak-backup"),
                     ("pub-backup-prd", "pgdt-prd-pub-backup"), ("verify", "pgdt_verify"),
                     ("offsite-backup-prd", "pgdt-prd-offsite-backup"),
                     ("warehouse-backup-svc", "pgdt-warehouse-backup"), ("airflow-db-backup-svc", "pgdt-airflow-db-backup"),
                     ("offsite-backup-svc", "pgdt-offsite-backup"),
                     ("warehouse-pitr-check-svc", "pgdt-warehouse-pitr-check"), ("restore-drill-svc", "pgdt-restore-drill"),
                     ("check-results", "pgdt_check_results"), ("check-results-prd", "pgdt-prd-check-results")]:
        assert job in PLAN[key][3], key


def test_no_period_is_typed_in_the_table_and_each_is_the_interval_of_the_declaration_that_pings_the_check():
    """One interval source: a check's period is the trigger of the task or WSL timer whose `healthchecks` lists it, or the schedule of the DAG that runs
    liveness_ping.py with it, read by dt/publish/check_result.py as GET /v1/checks reads its intervals. The table cannot state a second one."""
    assert all(len(v) == 2 and all(isinstance(x, str) for x in v) for v in hs.CHECKS.values())
    declared = yaml.safe_load(cr.SCHEDULES.read_text(encoding="utf-8"))
    dags = cr.read_dags()
    for key, (_, period, _, _) in PLAN.items():
        interval, by = cr.ping_schedule(key, declared, dags)
        assert by and cr.seconds(interval) == period, key
    assert cr.ping_schedule("verify", declared, dags) == ("P1D", "pgdt_verify")
    assert cr.ping_schedule("t0", declared, dags) == ("PT5M", "liveness ping")
    # moving a trigger moves the period; a disabled task, or a check nobody pings, stops the plan rather than keep an old number
    declared["tasks"]["PGDT_DatabaseWatchdog"]["triggers"] = ["every PT15M"]
    assert hs.periods(hs.CHECKS, declared, dags)["watchdog-exposure"] == 900
    declared["tasks"]["PGDT_DatabaseWatchdog"]["enabled"] = False
    with pytest.raises(ValueError, match="watchdog-databases, watchdog-exposure"):
        hs.plan(hs.CHECKS, declared, dags)
    with pytest.raises(ValueError, match="nobody-pings"):
        hs.periods({"nobody-pings": ("pgdt-nobody-pings", "x")}, declared, dags)


def test_a_plan_changes_nothing(tmp_path):
    api = FakeApi(preset=[T0_OLD])
    out = hs.sync(state(tmp_path), apply=False, opener=api)
    assert [v for k, v in out.items() if k not in ("t0", "*")] == ["would create"] * NEW and out["t0"] == "would update"
    assert api.calls == [("GET", "/checks/")]
    assert not list((tmp_path / "secrets").glob("healthchecks_*.url"))


def test_apply_creates_each_check_and_writes_its_url_file_then_a_second_run_is_unchanged(tmp_path):
    api = FakeApi(preset=[T0_OLD])
    st = state(tmp_path)
    out = hs.sync(st, apply=True, opener=api)
    assert [v for k, v in out.items() if k != "t0"] == ["created"] * NEW and out["t0"] == "updated"
    assert api.checks["pgdt-host-liveness"]["grace"] == 600
    assert url_file(tmp_path, "retention").read_text(encoding="utf-8").strip() == HOST + "uuid-pgdt-retention"
    api.calls.clear()
    assert set(hs.sync(st, apply=True, opener=api).values()) == {"unchanged"} and api.calls == [("GET", "/checks/")]


def test_the_liveness_check_is_only_updated_never_created_and_its_url_file_is_never_written(tmp_path):
    st = state(tmp_path)
    (tmp_path / "secrets" / "healthchecks_t0.url").write_text(HOST + "uuid-t0\n", encoding="utf-8")
    gone = FakeApi()                                                    # the check does not exist at all
    out = hs.sync(st, apply=True, opener=gone)
    assert out["t0"].startswith("failed") and "pgdt-host-liveness" not in gone.checks
    assert [c for m, c in gone.calls if m == "POST"].count("/checks/") == NEW        # the checks it may create, and no ping for the hand-made one
    there = FakeApi(preset=[T0_OLD])
    assert hs.sync(st, apply=True, opener=there)["t0"] == "updated"
    assert url_file(tmp_path, "t0").read_text(encoding="utf-8").strip() == HOST + "uuid-t0"


def test_a_check_with_the_wrong_grace_is_updated_and_a_missing_url_file_is_rewritten(tmp_path):
    st = state(tmp_path)
    api = FakeApi(preset=[{"name": "pgdt-retention", "timeout": 86400, "grace": 60, "ping_url": HOST + "uuid-pgdt-retention"}])
    out = hs.sync(st, apply=True, opener=api)
    assert out["retention"] == "updated" and api.checks["pgdt-retention"]["grace"] == 3600
    assert url_file(tmp_path, "retention").is_file()


def test_no_key_a_list_error_and_a_post_error_are_reported_and_nothing_is_written(tmp_path):
    assert hs.sync(state(tmp_path, key=""), opener=FakeApi()) == {"*": "no api key"}
    assert hs.sync(state(tmp_path), opener=FakeApi(fail_list=401)) == {"*": "failed (list, HTTP 401)"}
    out = hs.sync(state(tmp_path), apply=True, opener=FakeApi(preset=[T0_OLD], fail_post=403))
    assert out["t0"] == "failed (HTTP 403)"                            # an update of an existing check is not a create: the status alone
    assert all(v.startswith("failed (HTTP 403: ") and "check limit is reached" in v for k, v in out.items() if k != "t0")
    assert not list((tmp_path / "secrets").glob("healthchecks_*.url"))


def test_main_prints_one_line_per_check_and_exits_by_the_outcome(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("PGDT_STATE_DIR", str(state(tmp_path)))
    api = FakeApi(preset=[T0_OLD])
    original = hs.sync

    def bound(st, apply=False, opener=None, checks=None):
        return original(st, apply=apply, opener=api, checks=checks)
    monkeypatch.setattr(hs, "sync", bound)
    assert hs.main([]) == 1                                  # a plan with work pending: not yet in the wanted state, so a drift check can use the exit code
    plan = capsys.readouterr().out
    lines = plan.splitlines()
    assert sum(line.endswith(": would create") for line in lines) == NEW and plan.count("would update") == 1 and KEY not in plan and "uuid" not in plan
    # the table fits the account with one slot free: neither the declared count nor the listing's count gives a line of its own
    assert not any(line.startswith(("account:", "*:")) for line in lines)
    assert hs.main(["--apply"]) == 0
    applied = capsys.readouterr().out
    assert applied.count("created") == NEW and applied.count("updated") == 1 and KEY not in applied and "uuid" not in applied and "hc-ping" not in applied
    assert hs.main([]) == 0 and capsys.readouterr().out.count("unchanged") == NEW + 1


def test_a_403_on_an_update_keeps_the_plain_status(tmp_path):
    changed = {"name": "pgdt-retention", "timeout": 86400, "grace": 60, "ping_url": HOST + "uuid-pgdt-retention"}
    out = hs.sync(state(tmp_path), apply=True, opener=FakeApi(preset=[changed], fail_post=403))
    assert out["retention"] == "failed (HTTP 403)"


def test_a_plan_past_the_account_limit_says_so_and_one_within_it_does_not(tmp_path):
    assert hs.ACCOUNT_CHECK_LIMIT == 20
    held = [{"name": f"other-{i}", "timeout": 60, "grace": 60, "ping_url": HOST + f"uuid-{i}"} for i in range(hs.ACCOUNT_CHECK_LIMIT - 1)]
    api = FakeApi(preset=held)
    out = hs.sync(state(tmp_path), apply=False, opener=api)
    assert api.calls == [("GET", "/checks/")]                          # the count comes from the listing the plan already fetches
    note = out["*"]
    assert f"would create {NEW}" in note and f"holds {len(held)}" in note and f"{len(held) + NEW} exceeds" in note
    assert hs.RUNBOOK_LIMIT_STEP in note                               # the plan names the hand step that frees a slot
    assert KEY not in note and "uuid" not in note and "hc-ping" not in note
    few = {k: PLAN[k] for k in ("t0", "retention")}
    assert "*" not in hs.sync(state(tmp_path), apply=False, opener=FakeApi(preset=[T0_OLD]), checks=few)


def test_a_create_refused_at_the_limit_names_the_check_the_limit_and_the_declared_count(tmp_path):
    held = [T0_OLD] + [{"name": f"other-{i}", "timeout": 60, "grace": 60, "ping_url": HOST + f"uuid-{i}"} for i in range(hs.ACCOUNT_CHECK_LIMIT - 1)]
    out = hs.sync(state(tmp_path), apply=True, opener=FakeApi(preset=held, fail_post=403))
    line = out["keycloak-backup-prd"]
    declared = len(hs.CHECKS)
    assert line == ("failed (HTTP 403: pgdt-keycloak-backup-prd not created, the account's check limit is reached; limit 20 (the free plan's, "
                    f"declared in ACCOUNT_CHECK_LIMIT), CHECKS declares {declared}; free a check (RUNBOOK, \"The outside dead-man switch "
                    "(Healthchecks.io)\", \"The free plan's limit\") or change the plan)")
    # a body that states the limit wins over the declared constant, and the body itself stays in the line
    stated = hs.sync(state(tmp_path), apply=True, opener=FakeApi(preset=held, fail_post=403, fail_body=b'{"error": "checks limit exceeded", "limit": 50}'))
    line = stated["keycloak-backup-prd"]
    runbook = (ROOT / "RUNBOOK.md").read_text(encoding="utf-8")       # the step the line names is there
    assert "## The outside dead-man switch (Healthchecks.io)" in runbook and "**The free plan's limit.**" in runbook
    assert "limit 50 (as the API's answer states)" in line and f"CHECKS declares {declared};" in line and "more than the limit" not in line
    assert line.endswith("; the answer's body: {\"error\": \"checks limit exceeded\", \"limit\": 50})")


def test_while_the_three_wsl_checks_stand_one_prd_check_fits_and_deleting_them_fits_the_rest(tmp_path):
    """#809, as the Lead's plan found the account: the 16 other checks of CHECKS and the three -wsl checks, 19 of 20. The first --apply
    creates the first -prd check in the free slot and is refused at the limit for the other three; once the three -wsl checks are deleted
    (#468 or #744), the next --apply creates those three and the account holds 20 of 20: no fourth check has to go."""
    prd = ["pub-backup-prd", "keycloak-backup-prd", "offsite-backup-prd", "check-results-prd"]
    assert [k for k in hs.CHECKS if k.endswith("-prd")] == prd
    st = state(tmp_path)
    held = []
    for k, (name, period, grace, _) in PLAN.items():
        if k not in prd:
            held.append({"name": name, "timeout": period, "grace": grace, "ping_url": HOST + "uuid-" + name})
            url_file(tmp_path, k).write_text(HOST + "uuid-" + name + "\n", encoding="utf-8")
    wsl = [{"name": f"pgdt-{k}", "timeout": 86400, "grace": 3600, "ping_url": HOST + f"uuid-{k}"} for k in lp_wsl()]
    api = FakeApi(preset=held + wsl, limit=hs.ACCOUNT_CHECK_LIMIT)
    assert len(held) == 16 and len(api.checks) == 19
    plan_note = hs.sync(st, apply=False, opener=api)["*"]
    assert "would create 4 and the account already holds 19: 23 exceeds" in plan_note
    first = hs.sync(st, apply=True, opener=api)
    assert first["pub-backup-prd"] == "created" and all(first[k].startswith("failed (HTTP 403: ") for k in prd[1:])
    assert all(hs.RUNBOOK_LIMIT_STEP in first[k] for k in prd[1:]) and len(api.checks) == 20
    for c in wsl:
        del api.checks[c["name"]]                                       # the Lead's hand step 2
    second = hs.sync(st, apply=True, opener=api)
    assert {k: second[k] for k in prd} == {"pub-backup-prd": "unchanged", "keycloak-backup-prd": "created",
                                           "offsite-backup-prd": "created", "check-results-prd": "created"}
    assert len(api.checks) == hs.ACCOUNT_CHECK_LIMIT and all(v in ("unchanged", "created") for v in second.values())


def lp_wsl():
    import liveness_ping  # orchestration/ is on sys.path (above)
    return liveness_ping.WSL_UNTIL_EXIT


def test_a_rate_limit_is_not_read_as_the_check_limit_only_a_limit_key_or_limit_of_n_is(tmp_path):
    for body in ("rate limit, retry in 30 s", "Rate limit is 30 per minute", "rate-limit of 30", "limit exceeded; retry in 30 s",
                 '{"error": "too many requests", "rate_limit": 30, "retry_after": 30}', '{"limit": true}', '{"limit": "30"}', '{"limit": 0}'):
        assert hs.stated_limit(body) is None, body
    assert hs.stated_limit('{"error": "checks limit exceeded", "limit": 50}') == 50 and hs.stated_limit('{"check_limit": 40}') == 40
    assert hs.stated_limit("You have reached the check limit of 25.") == 25 and hs.stated_limit("the account's limit is 25") == 25
    held = [T0_OLD] + [{"name": f"other-{i}", "timeout": 60, "grace": 60, "ping_url": HOST + f"uuid-{i}"} for i in range(hs.ACCOUNT_CHECK_LIMIT - 1)]
    for body in (b"rate limit, retry in 30 s", b'{"error": "too many requests", "rate_limit": 30}'):
        line = hs.sync(state(tmp_path), apply=True, opener=FakeApi(preset=held, fail_post=403, fail_body=body))["keycloak-backup-prd"]
        assert "limit 20 (the free plan's, declared in ACCOUNT_CHECK_LIMIT)" in line and "as the API's answer states" not in line
        assert line.endswith(f"; the answer's body: {body.decode()})")


def test_an_undashed_hex_run_and_a_known_ping_url_segment_are_taken_out_of_an_error_body(tmp_path):
    bare = "5f2c1a3e1b2c4d5e8f90123456789abc"
    assert hs.redact(f"id {bare}, ID {bare.upper()}, digest {'ab' * 32}; short cafe1234, word {bare}x") == (
        f"id [hex], ID [hex], digest [hex]; short cafe1234, word {bare}x")   # a hex run inside a longer word is a word, not a secret
    from_file, from_listing = "Zq3pK9xYbW2mN7tR4vL8sA", "Hn5rT2wQ8kLm4Xc7Vb9ZpD"
    st = state(tmp_path)
    url_file(tmp_path, "verify").write_text(f"https://hc-ping.com/{from_file}/pgdt-verify\n", encoding="utf-8")
    listed = hs.sync(st, opener=FakeApi(fail_list=401, fail_body=f"unknown ping key {from_file}".encode()))["*"]
    assert listed == "failed (list, HTTP 401: unknown ping key [ping])"   # the URL files are read before the first call
    changed = {"name": "pgdt-retention", "timeout": 86400, "grace": 60, "ping_url": f"https://hc-ping.com/{from_listing}/pgdt-retention"}
    body = f'{{"error": "bad ping key {from_listing} or {from_file}"}}'.encode()
    line = hs.sync(st, apply=True, opener=FakeApi(preset=[T0_OLD, changed], fail_post=400, fail_body=body))["retention"]
    assert line == 'failed (HTTP 400: {"error": "bad ping key [ping] or [ping]"})'


def test_any_other_error_keeps_its_status_and_body_with_the_key_urls_and_uuids_taken_out(tmp_path):
    body = (rf'{{"error": "bad desc", "key": "{KEY}", "ping_url": "https:\/\/hc-ping.com\/5f2c1a3e-1b2c-4d5e-8f90-123456789abc", '
            '"see": "hc-ping.com/5f2c1a3e-1b2c-4d5e-8f90-123456789abc", "id": "5F2C1A3E-1B2C-4D5E-8F90-123456789ABC"}').encode()
    out = hs.sync(state(tmp_path), apply=True, opener=FakeApi(preset=[T0_OLD], fail_post=400, fail_body=body))
    line = out["retention"]
    assert line.startswith("failed (HTTP 400: ") and '"error": "bad desc"' in line and "[key]" in line and "[url]" in line and "[uuid]" in line
    assert KEY not in line and "hc-ping" not in line and "5f2c1a3e" not in line.lower() and "https" not in line
    listed = hs.sync(state(tmp_path), opener=FakeApi(fail_list=401, fail_body=b"invalid API key " + KEY.encode()))["*"]
    assert listed == "failed (list, HTTP 401: invalid API key [key])"
    long = hs.sync(state(tmp_path), opener=FakeApi(fail_list=500, fail_body=b"x" * 1000))["*"]
    assert long == "failed (list, HTTP 500: " + "x" * hs.DETAIL_CHARS + "...)"


def test_the_declared_count_past_the_limit_is_said_before_any_call(tmp_path, monkeypatch, capsys):
    extra = {f"extra-{i}": (f"pgdt-extra-{i}", "x") for i in range(max(0, hs.ACCOUNT_CHECK_LIMIT - len(hs.CHECKS)) + 3)}   # at least three past it
    monkeypatch.setattr(hs, "CHECKS", {**hs.CHECKS, **extra})
    monkeypatch.setattr(hs, "plan", dict)
    assert hs.declared_over_limit() == f"declared {len(hs.CHECKS)}, limit 20, {len(hs.CHECKS) - 20} cannot exist; free a check or change the plan"
    assert hs.declared_over_limit({"t0": hs.CHECKS["t0"]}) == ""
    seen = []

    def no_call(st, apply=False, opener=None, checks=None):
        seen.append(capsys.readouterr().out)                            # what was printed by the time sync starts
        return {"*": "no api key"}
    monkeypatch.setattr(hs, "sync", no_call)
    for argv in ([], ["--apply"]):
        assert hs.main(argv) == 1
        assert seen.pop() == f"account: {hs.declared_over_limit()}\n" and capsys.readouterr().out == "*: no api key\n"
