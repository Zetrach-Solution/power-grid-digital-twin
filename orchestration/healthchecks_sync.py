"""Monitors as code: create or update the host jobs' Healthchecks checks and keep each ping URL in its local secret file.

    python orchestration/healthchecks_sync.py            # plan only: what would be created or updated; changes nothing
    python orchestration/healthchecks_sync.py --apply    # create or update the checks and write the ping URL files

The table CHECKS below is the one place that says which scheduled jobs have a check. How often each must ping (period) is not typed here: it is the
interval of the task, WSL timer or Airflow DAG that pings it, read from conf/deploy/host_tasks.yaml and the DAG files by the reader GET /v1/checks uses
(dt/publish/check_result.py ping_schedule); a check no declaration schedules stops the run. How late it may be before the alarm is grace().
Run again at any time: a check already in the wanted state, with its URL file already in place, is reported `unchanged` and nothing is sent or written.

Two secrets are involved and neither is printed, logged or put in an error message, as far as `redact` below can tell (see its limits). The API key is read from `$PGDT_STATE_DIR/secrets/healthchecks_api.key`
(one line, read-write, project scope). Each ping URL goes into `$PGDT_STATE_DIR/secrets/healthchecks_<name>.url`, the file `orchestration/liveness_ping.py` reads.
This program prints one line per check, `<check>: unchanged|created|updated|would create|would update|failed`. A failed call keeps its HTTP status and the
answer's body, with the key, every URL and every UUID taken out (`redact`). That redaction is a heuristic by shape and by known value: it removes the
key, each path segment of every ping URL this program knows (its URL files and the listing), URLs, scheme-less host paths, UUIDs with or without dashes
and any other run of 32 or more hex digits. A secret of some other shape would stay in the line, cut to DETAIL_CHARS and printed only on a failed call.
Before any call, in plan and apply alike, a CHECKS table larger than the account
may hold is reported as `account: declared N, limit L, N-L cannot exist`. A create answered 403 means the account has hit its check limit, and the line
names the check it could not create, the limit (the one the answer's body states by a JSON key or as `limit of N`, else `ACCOUNT_CHECK_LIMIT`) and the count CHECKS declares; a plan that
would take the account past the limit says so too.

Exit code: 0 when every check is in the wanted state, 1 otherwise. The hand-made check `pgdt-host-liveness` (file key `t0`) is in the table as update-only: its
period, grace and description are kept in line, it is never created here and its URL file is never rewritten.
This program does not add ping lines to the jobs themselves; each job's owner does that, with `liveness_ping.py <name>` (and `start` or `fail` as a second argument).
The five `-svc` checks are pinged by the ESI account pgdt-svc's units (svc_host_timers) themselves (ExecStartPre, then ExecStopPost by
$SERVICE_RESULT), one per job class so that a
success of one job never clears another's failure: one for each of its three backups, `warehouse-pitr-check-svc` for the pgBackRest
repository and `restore-drill-svc` for the restore drill. The pgBackRest backups (full, diff, incr) have no check of their own: the check
monitors their outcome, not each run. Its hourly unit runs check_backup_fresh.py --pgbackrest, which fails when the newest backup is over 26 h
old, the newest full over 8 days or WAL archiving fails, so a failed or missing backup of any type shows on that one check. A period is the
longest gap between two runs of a timer's OnCalendar= lines (read by host_tasks.timer_calendars, measured by check_result.calendar_gap), the
shortest over the timers that ping the check. That account has no state folder: `--apply` writes their URL files here, in the Lead's state
folder, and the Lead copies each, as `<key>.url`, into the account's PGDT_HEALTHCHECKS_DIR (RUNBOOK, "The record upgrade, as `pgdt-svc`").
The four availability checks, `members-site`, `members-api`, `docker-engine` and `pub-database`, are pinged by `orchestration/availability_ping.py`, which
probes each service and sends a success or a `/fail` ping. The two `watchdog-*` checks are pinged the same way by `governance/watchdog.py`, one per check it runs.
The engine has one check, `docker-engine`, and the warehouse of record's backup one, `warehouse-backup-svc`: the watchdog pings neither.
Retired from the table, its check deleted by hand (this program never deletes one): `warehouse-backup-wsl`, the frozen Windows warehouse's
backup (frozen and read-only since T0, 2026-12-04), and `airflow-db-backup-wsl`, whose timer is disabled and whose job `airflow-db-backup-svc`
watches. Outside the table but still on the account: `pub-backup-wsl`, `keycloak-backup-wsl` and `offsite-backup-wsl`, pinged by live WSL
timers while those back up the serving site (liveness_ping.WSL_UNTIL_EXIT). The account holds those three and the table's other 16, 19 of
20, so `--apply` creates the first of the four `-prd` checks and answers 403 for the other three, a line that names RUNBOOK_LIMIT_STEP,
until the Lead deletes the three `-wsl` checks when #468 makes pgdt-prd the serving site or at #744 (decision 0070), whichever comes first. The four `-prd` checks are pinged by the production account pgdt-prd's units
(prd_host_timers) the same way: `keycloak-backup-prd` by pgdt-prd-keycloak-backup, `pub-backup-prd` by pgdt-prd-pub-backup,
`offsite-backup-prd` by pgdt-prd-offsite-backup and `check-results-prd` by pgdt-prd-check-results; their URL files go into that account's
PGDT_HEALTHCHECKS_DIR. The table holds at most ACCOUNT_CHECK_LIMIT checks: with it, every slot of the free plan is used.
"""
import json
import os
import pathlib
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

API = os.environ.get("HEALTHCHECKS_API_URL", "https://healthchecks.io/api/v3").rstrip("/")
HOUR = 3600
ROOT = pathlib.Path(__file__).resolve().parents[1]
# The free plan's check limit. It lives on the provider's side (Healthchecks.io), not in this project: a create past it is answered HTTP 403
# (Management API v3, POST /checks/). The API has no call that reports the limit, so it is declared here; when a 403 body states one, the message
# uses that. Change this number only if the account's plan changes.
ACCOUNT_CHECK_LIMIT = 20
# Where the hand step that frees a slot is written: the checks this program never deletes, and when the Lead deletes each.
RUNBOOK_LIMIT_STEP = 'RUNBOOK, "The outside dead-man switch (Healthchecks.io)", "The free plan\'s limit"'
DETAIL_CHARS = 300  # an error body is cut to this many characters in a result line
TOKEN_CHARS = 8  # a ping URL path segment this long or longer is taken out of an error body by value; a shorter one is too common a string

# file key (healthchecks_<key>.url) -> check name, what a ping means. No period is typed here: periods() reads each check's from the task, WSL timer
# or Airflow DAG that pings it (conf/deploy/host_tasks.yaml `healthchecks`, a DAG's schedule), as GET /v1/checks reads its intervals.
CHECKS = {
    "pub-backup-prd": ("pgdt-pub-backup-prd", "the publication database's backup of pgdt_pub_prd, the systemd user timer pgdt-prd-pub-backup of "
                                           "the production account pgdt-prd, 02:50 daily, time limit 3 hours: the unit pings start, then "
                                           "success or fail by its result; the reason is in the unit's journal"),
    "seal-backups": ("pgdt-seal-backups", "PGDT_SealBackups, 02:30 daily, copies the WSL warehouse backup's new archives to the sealed "
                                         "folder; pings after the copy ends"),
    "keycloak-backup-prd": ("pgdt-keycloak-backup-prd", "the production Keycloak's backup (stack prd), the systemd user timer "
                                                     "pgdt-prd-keycloak-backup of the production account pgdt-prd, 01:45 daily, time "
                                                     "limit 15 minutes: the unit pings start, then success or fail by its result; the "
                                                     "reason is in archive_keycloak.log"),
    "offsite-backup-prd": ("pgdt-offsite-backup-prd", "the off-site copy of the kinds pub and keycloak, the systemd user timer "
                                                     "pgdt-prd-offsite-backup of the production account pgdt-prd, 04:00 daily, time "
                                                     "limit 3 hours: the unit pings start, then success or fail by its result; the reason "
                                                     "is in archive_offsite.log"),
    "warehouse-backup-svc": ("pgdt-warehouse-backup-svc", "the warehouse of record's backup, the systemd user timer pgdt-warehouse-backup of "
                                                         "the ESI account pgdt-svc, 02:00 daily, time limit 30 minutes: the unit pings start, "
                                                         "then success or fail by its result; the reason is in archive_warehouse.log"),
    "airflow-db-backup-svc": ("pgdt-airflow-db-backup-svc", "Airflow's metadata database backup, the systemd user timer "
                                                           "pgdt-airflow-db-backup of the ESI account pgdt-svc, 03:15 daily, time limit 30 "
                                                           "minutes: the unit pings start, then success or fail by its result; the reason "
                                                           "is in archive_airflow.log"),
    "offsite-backup-svc": ("pgdt-offsite-backup-svc", "the off-site copy of the kinds warehouse and airflow, the systemd user timer "
                                                     "pgdt-offsite-backup of the ESI account pgdt-svc, 04:00 daily, time limit 3 hours: "
                                                     "the unit pings start, then success or fail by its result; the reason is in "
                                                     "archive_offsite.log"),
    "warehouse-pitr-check-svc": ("pgdt-warehouse-pitr-check-svc", "the outcome of the warehouse of record's pgBackRest backups: pgbackrest "
                                                                 "check and repository freshness (check_backup_fresh.py --pgbackrest), the "
                                                                 "systemd user timer pgdt-warehouse-pitr-check of the ESI account pgdt-svc, "
                                                                 "hourly at :20: the unit pings start, then success or fail by its result. It "
                                                                 "fails when the newest backup is over 26 h old, the newest full over 8 days or "
                                                                 "WAL archiving fails, so a failed or missing full, diff or incr backup shows "
                                                                 "here; while the full backup runs, pgbackrest check is skipped and the run "
                                                                 "stays green; the reason is in the unit's journal"),
    "restore-drill-svc": ("pgdt-restore-drill-svc", "the warehouse of record's monthly restore drill, the systemd user timer pgdt-restore-drill "
                                                   "of the ESI account pgdt-svc, the first Sunday 06:00, time limit 8 hours: a point-in-time "
                                                   "restore into pgdt_wh_drill; the unit pings start, then success or fail by its result; "
                                                   "the reason and the measured RTO and RPO are in the unit's journal"),
    "retention": ("pgdt-retention", "PGDT_Retention, 03:40 daily"),
    "verify": ("pgdt-verify", "Airflow DAG pgdt_verify (Ubuntu), 05:00 JST daily, about 35 minutes: its last task ping_alive pings only "
                            "when sync_clone, check_contracts, golden_check and verify.py all passed. Silence means a red night, or a night "
                            "the DAG did not run (Airflow or WSL down); the task logs in the Airflow UI say which"),
    "check-results": ("pgdt-check-results", "Airflow DAG pgdt_check_results of the ESI account pgdt-svc, 04:00 JST daily, task limits 24 minutes "
                                          "at most: its last task ping_alive pings only when sync_clone and freshness passed, so the freshness "
                                          "rows are in the landing folder, where pgdt-prd's check results unit loads them. Silence means a red "
                                          "night, or a night the DAG did not run; the task logs in the Airflow UI say which"),
    "check-results-prd": ("pgdt-check-results-prd", "the check results of the production account pgdt-prd, the systemd user timer "
                                                  "pgdt-prd-check-results, 04:30 daily, time limit 1 hour: the restore check of pgdt_pub_prd "
                                                  "(restore_check.py --key-numbers source), its rows and every file of the landing folder "
                                                  "loaded into its metadata.check_result; the unit pings start, then success or fail by its "
                                                  "result (a failed restore check fails it after its rows are loaded); the reason is in the "
                                                  "unit's journal"),
    "t0": ("pgdt-host-liveness", "the WSL systemd timer pgdt-liveness-ping-wsl every 5 minutes; silence means the host, WSL or the account's systemd is down; "
                                 "a fail ping names the mount point of a disk under a folder the runtime writes at 90% used or more, and a success ping's body one at 80% or more"),
    "members-site": ("pgdt-members-site", "availability_ping.py from PGDT_LivenessPing every 5 minutes: the members' site (8443) answered /healthz with 200; "
                                          "a fail ping carries the reason"),
    "docker-engine": ("pgdt-docker-engine", "availability_ping.py from PGDT_LivenessPing every 5 minutes: the Docker engine answered docker info; "
                                            "a fail ping carries the reason"),
    "members-api": ("pgdt-members-api", "availability_ping.py from PGDT_LivenessPing every 5 minutes: the API answered GET /api/v1/copy "
                                        "through the members' site (8443) with 200, so the proxy, the API and its read of pgdt_pub are up; "
                                        "a fail ping carries the reason"),
    "pub-database": ("pgdt-pub-database", "availability_ping.py from PGDT_LivenessPing every 5 minutes: the publication database pgdt_pub "
                                          "accepts connections (docker exec pg_isready, no credential); a fail ping carries the reason"),
    "watchdog-databases": ("pgdt-watchdog-databases", "governance/watchdog.py every 10 minutes: the warehouse pgdt-db (5432) "
                                                      "accepts connections (pg_isready); a fail ping names the database. Recovery: RUNBOOK, When "
                                                      "Docker will not start"),
    "watchdog-exposure": ("pgdt-watchdog-exposure", "governance/watchdog.py every 10 minutes: no service port is open to any address "
                                                    "(check_exposure.py); a fail ping names the firewall rule"),
}
# The grace of a check is grace(period) unless it is here, for a job that may run longer than an hour after its start.
GRACE = {
    "seal-backups": 5400,  # pings after the copy of the night's archives ends
    "verify": 7200,  # more than pgdt_verify's five task limits together (10+45+20+30+2 = 107 min)
    "pub-backup-prd": 12600,  # pings start, then the end: past the unit's 3-hour limit, so a killed run alarms as a failed one, not a late one
    "offsite-backup-prd": 12600,  # the same unit limit, the off-site copy of the production account
    "offsite-backup-svc": 12600,  # the same unit limit, on the ESI account
    "warehouse-pitr-check-svc": 7200,  # two of its hourly runs
    "restore-drill-svc": 36000,  # the drill's run, up to its unit's 8-hour limit, plus margin
}
# Checks that already exist and whose ping URL is in use: only their period, grace and description are kept in line. Never created here (a new check
# would have a new URL and the pingers would go quiet), and their URL file is never rewritten.
UPDATE_ONLY = {"t0"}


def grace(period, key=""):
    """The grace in seconds: GRACE's for the check when it has one, else two periods and at most an hour (a 5-minute check 600, a daily one 3600)."""
    return GRACE.get(key) or min(2 * period, HOUR)


def periods(checks=None, declared=None, dags=None):
    """{file key: period in seconds}, read by dt/publish/check_result.py ping_schedule() from conf/deploy/host_tasks.yaml and the DAG files (or the
    `declared` and `dags` given). Raises ValueError naming every check that no declaration schedules: a period is never guessed."""
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    import yaml

    from dt.publish import check_result

    checks = CHECKS if checks is None else checks
    declared = yaml.safe_load(check_result.SCHEDULES.read_text(encoding="utf-8")) if declared is None else declared
    dags = check_result.read_dags() if dags is None else dags
    got = {k: check_result.ping_schedule(k, declared, dags)[0] for k in checks}
    missing = sorted(k for k, interval in got.items() if not interval)
    if missing:
        raise ValueError(f"no enabled task, WSL timer or DAG declares a schedule for {', '.join(missing)}")
    return {k: check_result.seconds(interval) for k, interval in got.items()}


def plan(checks=None, declared=None, dags=None):
    """{file key: (check name, period, grace, what a ping means)}: what each check of the table must be on Healthchecks."""
    checks = CHECKS if checks is None else checks
    period = periods(checks, declared, dags)
    return {k: (name, period[k], grace(period[k], k), desc) for k, (name, desc) in checks.items()}


def state_dir():
    d = os.environ.get("PGDT_STATE_DIR")
    return pathlib.Path(d) if d else None


def secret_path(state, filename):
    return pathlib.Path(state) / "secrets" / filename


def read_line(path):
    try:
        return path.read_text(encoding="utf-8").strip() if path.is_file() else ""
    except OSError:
        return ""


def ping_tokens(urls):
    """The path segments of the ping URLs given (a UUID, or a ping key and a slug), each at least TOKEN_CHARS long: what `redact` removes by value."""
    return {seg for u in urls if u for seg in urllib.parse.urlsplit(u).path.split("/") if len(seg) >= TOKEN_CHARS}


def redact(text, key="", tokens=()):
    """The text with the API key, each known ping URL segment (`tokens`), every URL, every UUID (the secret part of a ping URL, with or without
    dashes) and any other run of 32 or more hex digits taken out, its whitespace folded, cut to DETAIL_CHARS."""
    text = text.replace("\\/", "/")
    if key:
        text = text.replace(key, "[key]")
    for token in sorted(tokens, key=len, reverse=True):  # the longest first, so a shorter token never leaves part of a longer one behind
        text = text.replace(token, "[ping]")
    text = re.sub(r"[a-z][a-z0-9+.-]*://\S+", "[url]", text, flags=re.I)
    text = re.sub(r"\b[\w-]+(?:\.[\w-]+)+/\S*", "[url]", text)
    text = re.sub(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", "[uuid]", text, flags=re.I)
    text = re.sub(r"(?<![0-9a-z])[0-9a-f]{32,}(?![0-9a-z])", "[hex]", text, flags=re.I)
    text = " ".join(text.split())
    return text if len(text) <= DETAIL_CHARS else text[:DETAIL_CHARS] + "..."


def error_body(err, key, tokens=()):
    """The body of an HTTP error answer, redacted; "" when it has none or cannot be read."""
    try:
        raw = err.read() or b""
    except Exception:  # noqa: BLE001  (an unreadable body only loses the detail; the status still reaches the line)
        return ""
    return redact(raw.decode("utf-8", "replace"), key, tokens)


def call(opener, key, method, path, body=None, tokens=()):
    """(status, parsed JSON or None, redacted error body or ""). A network failure is status 0. The key goes in a header and nowhere else."""
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(API + path, data=data, method=method,
                                 headers={"X-Api-Key": key, "Content-Type": "application/json", "User-Agent": "pgdt-healthchecks-sync"})
    try:
        with opener(req, timeout=20) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else None), ""
    except urllib.error.HTTPError as e:
        return e.code, None, error_body(e, key, tokens)
    except Exception:  # noqa: BLE001  (the message of a network error can carry the request; say only that it failed)
        return 0, None, ""


def with_detail(head, detail):
    """`failed (<head>)`, with the redacted body after a colon when there is one."""
    return f"failed ({head}: {detail})" if detail else f"failed ({head})"


def stated_limit(detail):
    """The check limit an error body states, or None when it states none. Read only from a JSON body's key `limit` (or a key naming checks and a
    limit, such as `check_limit`) holding a positive integer, or from the words `limit of N` or `limit is N`. A rate limit is not a check limit:
    `rate limit, retry in 30 s`, `rate limit is 30` and a JSON `rate_limit` state none, and the caller falls back to ACCOUNT_CHECK_LIMIT."""
    try:
        parsed = json.loads(detail)
    except ValueError:
        parsed = None
    if isinstance(parsed, dict):
        for k, v in parsed.items():
            name = str(k).lower()
            if (name == "limit" or ("check" in name and "limit" in name)) and type(v) is int and v > 0:
                return v
    found = re.search(r"(?<!rate[ _-])\blimit (?:of|is) (\d+)\b", detail, re.I)
    return int(found.group(1)) if found else None


def limit_refused(name, detail, declared):
    """The line for a create answered 403: the check not created, the account's limit and the count CHECKS declares."""
    stated = stated_limit(detail)
    limit = ACCOUNT_CHECK_LIMIT if stated is None else stated
    source = "the free plan's, declared in ACCOUNT_CHECK_LIMIT" if stated is None else "as the API's answer states"
    over = declared - limit
    head = (f"HTTP 403: {name} not created, the account's check limit is reached; limit {limit} ({source}), CHECKS declares {declared}"
            + (f", {over} more than the limit holds" if over > 0 else "") + f"; free a check ({RUNBOOK_LIMIT_STEP}) or change the plan")
    return f"failed ({head}; the answer's body: {detail})" if detail else f"failed ({head})"


def declared_over_limit(checks=None):
    """`declared N, limit L, N-L cannot exist` when the table holds more checks than the account may, else "". Needs no API call."""
    checks = CHECKS if checks is None else checks
    over = len(checks) - ACCOUNT_CHECK_LIMIT
    if over <= 0:
        return ""
    return f"declared {len(checks)}, limit {ACCOUNT_CHECK_LIMIT}, {over} cannot exist; free a check or change the plan"


def write_url(state, name, url):
    p = secret_path(state, f"healthchecks_{name}.url")
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(url + "\n", encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, p)


def sync(state, apply=False, opener=urllib.request.urlopen, checks=None):
    """{file key: result word} for `checks`, a plan() (by default that of CHECKS). Never raises once it has the plan, never returns a URL or the key."""
    checks = plan() if checks is None else checks
    key = read_line(secret_path(state, "healthchecks_api.key")) if state is not None else ""
    if not key:
        return {"*": "no api key"}
    # the ping URLs this run knows, from the URL files and then from the listing, are taken out of any error body by value (`redact`)
    tokens = ping_tokens(read_line(secret_path(state, f"healthchecks_{fkey}.url")) for fkey in checks)
    status, listing, detail = call(opener, key, "GET", "/checks/", tokens=tokens)
    if status != 200 or not isinstance(listing, dict):
        return {"*": with_detail(f"list, HTTP {status}", detail)}
    existing = {c.get("name"): c for c in listing.get("checks", [])}
    declared = {v[0] for v in checks.values()}
    tokens |= ping_tokens(c.get("ping_url") or "" for n, c in existing.items() if n in declared)
    out = {}
    for fkey, (name, period, grace, desc) in checks.items():
        have = existing.get(name)
        file_url = read_line(secret_path(state, f"healthchecks_{fkey}.url"))
        in_place = have is not None and have.get("timeout") == period and have.get("grace") == grace
        update_only = fkey in UPDATE_ONLY
        if update_only and have is None:
            out[fkey] = "failed (check missing; not created here)"
            continue
        if in_place and (update_only or (file_url and file_url == have.get("ping_url"))):
            out[fkey] = "unchanged"
            continue
        if not apply:
            out[fkey] = "would update" if have is not None else "would create"
            continue
        body = {"name": name, "slug": name, "tags": "pgdt", "timeout": period, "grace": grace, "desc": desc, "unique": ["name"]}
        status, got, detail = call(opener, key, "POST", "/checks/", body, tokens)
        url = (got or {}).get("ping_url", "")
        if status == 403 and have is None:
            out[fkey] = limit_refused(name, detail, len(checks))
            continue
        if status not in (200, 201):
            out[fkey] = with_detail(f"HTTP {status}", detail)
            continue
        if not url.startswith("https://"):
            out[fkey] = f"failed (HTTP {status}: the answer carried no https ping URL)"
            continue
        if update_only:
            out[fkey] = "updated"
            continue
        try:
            write_url(state, fkey, url)
        except OSError:
            out[fkey] = "failed (URL file not written)"
            continue
        out[fkey] = "updated" if status == 200 else "created"
    would_create = sum(1 for v in out.values() if v == "would create")
    if would_create and len(existing) + would_create > ACCOUNT_CHECK_LIMIT:
        out["*"] = (f"would create {would_create} and the account already holds {len(existing)}: {len(existing) + would_create} exceeds "
                    f"the account's limit of {ACCOUNT_CHECK_LIMIT}; free a check ({RUNBOOK_LIMIT_STEP}) or change the plan first")
    return out


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    apply = "--apply" in argv
    over = declared_over_limit()
    if over:
        print(f"account: {over}")  # said before any call, so a run that fails early still shows it
    try:
        wanted = plan()
    except (OSError, ValueError, SyntaxError) as e:  # the declarations cannot be read, or a check has no schedule: nothing is sent
        print(f"*: failed (periods: {e})")
        return 1
    results = sync(state_dir(), apply=apply, checks=wanted)
    for k, v in results.items():
        print(f"{CHECKS[k][0] if k in CHECKS else k}: {v}")
    bad = [v for v in results.values() if v.startswith(("failed", "no api key"))]
    pending = [v for v in results.values() if v.startswith("would")]
    return 1 if bad or pending else 0


if __name__ == "__main__":
    sys.exit(main())
