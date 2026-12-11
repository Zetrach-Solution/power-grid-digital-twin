"""db/pub/restore_drill.py: the comparisons it makes after a restore, on fixed data, and the rehearsal of a pending migration (--rehearse-pending) against a
faked Docker. The drill itself needs Docker and the backup key; nothing here starts a container or reaches a database."""
import hashlib
import importlib.util
import json
import pathlib
import re
import subprocess
import sys
import time

import pytest
import yaml

REPO = pathlib.Path(__file__).resolve().parents[2]
PUB = REPO / "db" / "pub"
sys.path.insert(0, str(PUB))
import apply_pub  # noqa: E402
import restore_drill as d  # noqa: E402

import dt.api.routes.checks  # noqa: E402,F401  (the rehearsal imports the API lazily; imported here, before a test fakes subprocess.run, which importing it can call)
from dt.api import store  # noqa: E402,F401
from dt.api.routes.checks import CHECK_MAX_HISTORY  # noqa: E402

LIVE = "pgdt_pub"
PENDING = "pub_011"
MIGRATION = PUB / "migrate_pub_011_check_result.sql"
CHECKS = PUB / "rehearse_pub_011.sql"


def test_a_table_missing_or_larger_than_the_running_one_fails_and_a_smaller_one_is_a_note():
    failures, notes = d.compare({"pub.a": 5, "pub.b": 9}, {"pub.a": 5, "pub.b": 7, "pub.c": 1})
    assert any("pub.b" in f and "9" in f for f in failures) and any("pub.c" in f for f in failures)
    failures, notes = d.compare({"pub.a": 3}, {"pub.a": 5})
    assert failures == [] and len(notes) == 1 and "2 more rows" in notes[0]


def repo_of(tmp_path, files):
    """{version: recorded_form bound to a file} for {version: bytes}, as the drill builds it."""
    out = {}
    for v, data in files.items():
        f = tmp_path / f"{v}.sql"
        f.write_bytes(data)
        out[v] = lambda recorded, f=f: apply_pub.recorded_form(recorded, f)
    return out


def sha(b):
    return hashlib.sha256(b).hexdigest()


def test_the_migrations_the_restored_database_records_must_be_the_manifests_and_the_repositorys(tmp_path):
    a, b = b"select 1;\n", b"select 2;\n"
    done = {"pub_001": sha(a), "pub_002": sha(b)}
    listed = [f"{v}|{h}" for v, h in done.items()]
    assert d.compare_migrations(done, listed, repo_of(tmp_path, {"pub_001": a, "pub_002": b})) == ([], [])
    failures, _ = d.compare_migrations(done, listed[:1], repo_of(tmp_path, {"pub_001": a, "pub_002": b}))
    assert failures and "pub_002|" in failures[0]
    failures, _ = d.compare_migrations(done, listed, repo_of(tmp_path, {"pub_001": a, "pub_002": b"select 3;\n"}))
    assert any("pub_002" in f and "different hash" in f for f in failures)
    failures, _ = d.compare_migrations(done, [], {})
    assert failures == ["manifest.json lists no migrations"]


def test_a_hash_recorded_with_the_other_line_ends_is_a_note_and_a_different_content_a_failure(tmp_path):
    lf = b"select 1;\nselect 2;\n"
    crlf = lf.replace(b"\n", b"\r\n")
    # recorded from a CRLF checkout, file here LF
    done = {"pub_001": sha(crlf)}
    failures, notes = d.compare_migrations(done, [f"pub_001|{sha(crlf)}"], repo_of(tmp_path, {"pub_001": lf}))
    assert failures == [] and len(notes) == 1 and "CRLF" in notes[0]
    # recorded from an LF checkout, file here CRLF
    done = {"pub_001": sha(lf)}
    failures, notes = d.compare_migrations(done, [f"pub_001|{sha(lf)}"], repo_of(tmp_path, {"pub_001": crlf}))
    assert failures == [] and len(notes) == 1 and "LF" in notes[0] and "CRLF" not in notes[0]
    # the content differs, in either line-end form
    for data in (lf, crlf):
        failures, _ = d.compare_migrations(done, [f"pub_001|{sha(lf)}"], repo_of(tmp_path, {"pub_001": data.replace(b"1", b"9")}))
        assert any("different hash" in f for f in failures)


def test_apply_pub_verify_follows_the_same_rule(tmp_path):
    lf = b"select 1;\n"
    f = tmp_path / "m.sql"
    f.write_bytes(lf)
    assert apply_pub.recorded_form(sha(lf), f) == "disk"
    assert apply_pub.recorded_form(sha(lf.replace(b"\n", b"\r\n")), f) == "CRLF"
    assert apply_pub.recorded_form(sha(b"other\n"), f) is None
    f.write_bytes(lf.replace(b"\n", b"\r\n"))
    assert apply_pub.recorded_form(sha(lf), f) == "LF"


def test_a_migration_written_after_the_archive_is_a_note_not_a_failure(tmp_path):
    failures, notes = d.compare_migrations({"pub_001": sha(b"a")}, [f"pub_001|{sha(b'a')}"], repo_of(tmp_path, {"pub_001": b"a", "pub_002": b"b"}))
    assert failures == [] and notes == ["pub_002: in this repository, not in the archive: a recovery applies it next"]


def test_restore_check_judges_the_newest_run_with_key_numbers_when_none_is_named(monkeypatch):
    import restore_check as rc
    seen = []
    monkeypatch.setattr(rc, "psql_in", lambda container, sql=None, **kw: seen.append(sql) or "fill3.2026-11-16" + chr(10))
    assert rc.newest_run_with_key_numbers("c") == "fill3.2026-11-16"
    assert "ORDER BY built_at DESC" in seen[0] and "pub.key_number" in seen[0]
    monkeypatch.setattr(rc, "psql_in", lambda container, sql=None, **kw: "")
    assert rc.newest_run_with_key_numbers("c") is None


# ---- the rehearsal of a pending migration (--rehearse-pending) ------------------------------------------------------------------------------

def ok(stdout=b"", stderr=b"", code=0):
    return subprocess.CompletedProcess([], code, stdout=stdout, stderr=stderr)


def container_of(cmd):
    return cmd[cmd.index("psql") - 1]


CSV_HEADER = "result_id,checked_at,check_id,subject,column_name,scope,source,status,audience,measured,threshold,detail,failures,run_id,producer,duration_ms"


def csv_row(check_id, audience):
    return f'00000000-0000-0000-0000-00000000000{1 if audience == "member" else 2},2026-11-26 01:00:00+00,{check_id},rehearse,,{{}},restore,warn,{audience},,,,,,restore_drill,'


class Daemon:
    """The containers a faked Docker daemon holds, {name: the value of its label pgdt.throwaway}: docker inspect reads the label, docker run adds a container
    with the label it is given, docker rm removes one. `containers` are there before the drill starts."""

    def __init__(self, containers=None):
        self.containers = dict(containers or {})
        self.calls = []

    def lifecycle(self, cmd):
        if cmd[:2] == ["docker", "inspect"]:
            if cmd[-1] in self.containers:
                return ok(self.containers[cmd[-1]].encode() + b"\n")
            return ok(stderr=f"Error: No such object: {cmd[-1]}".encode(), code=1)
        if cmd[:2] == ["docker", "run"]:
            labels = [cmd[i + 1] for i, c in enumerate(cmd) if c == "--label"]
            self.containers[cmd[cmd.index("--name") + 1]] = next((v.split("=", 1)[1] for v in labels if v.startswith("pgdt.throwaway=")), "")
        if cmd[:2] == ["docker", "rm"]:
            self.containers.pop(cmd[-1], None)
        if cmd[:2] == ["docker", "logs"]:
            return ok(b"ready to accept connections\n" * 2)
        return None

    def docker_targets(self):
        """The container each Docker command acted on (docker version and docker ps act on none)."""
        out = []
        for cmd, _ in self.calls:
            if cmd[0] != "docker" or cmd[1] in ("version", "ps"):
                continue
            if "psql" in cmd:
                out.append(container_of(cmd))
            elif cmd[1] == "run":
                out.append(cmd[cmd.index("--name") + 1])
            elif cmd[1] == "cp":
                out.append(cmd[-1].split(":")[0])
            else:
                out.append(cmd[-1] if cmd[1] in ("rm", "logs", "inspect") else cmd[2])
        return out


class Docker(Daemon):
    """subprocess.run for the drill: Docker, the drill's psql sessions, the running database's read-only ones and apply_pub run as a child, all faked. It
    records every command, and it keeps the drill copy's recorded migrations so a second apply finds the first one's record."""

    def __init__(self, archived, live=None, verify_code=0, reapply=False, rerun_changes=False, checks_code=0, member_audience="member", containers=None):
        super().__init__(containers)
        self.drill = dict(archived)
        self.live = dict(archived if live is None else live)
        self.verify_code, self.reapply, self.rerun_changes = verify_code, reapply, rerun_changes
        self.checks_code, self.member_audience = checks_code, member_audience
        self.applies, self.mutated, self.sessions = 0, False, []

    def state(self):
        lines = ["relation metadata.schema_migrations r false", "rows metadata.schema_migrations " + str(len(self.drill))]
        lines += [f"migration {v}" for v in sorted(self.drill)]
        if PENDING in self.drill:
            lines += ["relation metadata.check_result r true", "trigger metadata.check_result check_result_no_update_delete"]
        return "\n".join(lines + (["rows metadata.check_result 1"] if self.mutated else [])) + "\n"

    def apply_pub(self, mode, env):
        assert env["DT_PUB_CONTAINER"] == d.DRILL
        if mode == "--verify":
            return ok(b"pub_011: applied\n", code=self.verify_code)
        self.applies += 1
        out = []
        for f in apply_pub.files():
            v = apply_pub.version_of(f)
            if v in self.drill and not (self.reapply and v == PENDING):
                out.append(f"{v}: applied")
            else:
                out += [f"{v}: not applied", f"{v}: applied now"]
                self.drill[v] = apply_pub.sha256(f)
        return ok(("\n".join(out) + "\n").encode())

    def psql(self, cmd, data):
        container = container_of(cmd)
        sql = cmd[cmd.index("-c") + 1] if "-c" in cmd else (data or b"").decode("utf-8")
        if container != d.DRILL:
            assert container == LIVE and apply_pub.READ_ONLY_OPTIONS in cmd, cmd
        if sql == d.STATE_SQL:
            return ok(self.state().encode())
        if "-1" in cmd:                                           # a migration file run again on its own
            if self.rerun_changes:
                self.mutated = True
                return ok()
            return ok(stderr=b"psql:<stdin>:20: ERROR:  migrate_pub_011: metadata.check_result already exists\n", code=3)
        if "-q" in cmd:                                           # the migration's checks and the API statements, in one session
            self.sessions.append(sql)
            out = ["ok: pub_api_ro reads", "ok: pub_api_internal reads", "@@rehearse member", CSV_HEADER, csv_row("rehearse.member", self.member_audience),
                   "@@rehearse internal", CSV_HEADER, csv_row("rehearse.member", "member"), csv_row("rehearse.internal", "internal"), "@@rehearse"]
            if self.checks_code:
                return ok(b"", b"psql:<stdin>:30: ERROR:  rehearse_pub_011: pub_api_ro was not refused by its grants\n", code=self.checks_code)
            return ok(("\n".join(out) + "\n").encode())
        if "to_regclass('metadata.schema_migrations')" in sql:
            return ok(b"t\n")
        if "FROM metadata.schema_migrations" in sql:
            records = self.drill if container == d.DRILL else self.live
            return ok("".join(f"{v}|{h}\n" for v, h in sorted(records.items())).encode())
        if "FROM pg_tables" in sql:
            return ok(b"pub.station\n")
        if sql.startswith("SELECT count(*) FROM"):
            return ok(b"5\n")
        if sql.startswith("-- Roles"):
            return ok()
        raise AssertionError(f"unexpected statement in {container}: {sql[:120]}")

    def __call__(self, cmd, input=None, env=None, **kw):
        cmd = list(cmd)
        self.calls.append((cmd, env))
        if cmd[0] == sys.executable:
            return self.apply_pub(cmd[-1], env)
        if cmd[:2] == ["docker", "exec"] and "psql" in cmd:
            return self.psql(cmd, input)
        return self.lifecycle(cmd) or ok()


def archived():
    """What an archive taken before migrate_pub_011 records: every migration of this repository but the last, with the hash of its file."""
    return {apply_pub.version_of(f): apply_pub.sha256(f) for f in apply_pub.files() if apply_pub.version_of(f) != PENDING}


def rehearse(monkeypatch, docker, live=None):
    monkeypatch.setattr(d.subprocess, "run", docker)
    return d.rehearse(archived(), docker.live if live is None else live, LIVE, lambda label, since: (print("step: " + label), time.monotonic())[1])


def test_the_rehearsal_applies_the_pending_migration_to_the_drill_alone_and_prints_its_hashes_and_the_live_command(monkeypatch, capsys):
    docker = Docker(archived())
    assert rehearse(monkeypatch, docker) == []
    out = capsys.readouterr().out
    assert docker.applies == 2 and PENDING in docker.drill and PENDING not in docker.live
    assert set(docker.docker_targets()) <= {d.DRILL, LIVE}
    disk, lf, blob = d.file_hashes(MIGRATION)
    assert f"sha256 on disk  {disk}" in out and f"sha256 LF       {lf}" in out and f"git blob        {blob}" in out
    assert "live command (not run; it applies pub_011 to pgdt_pub, then verifies):" in out
    assert "   DT_PUB_CONTAINER=pgdt_pub ALLOW_DB_WRITE=1 python db/pub/apply_pub.py --apply\n" in out
    assert "   DT_PUB_CONTAINER=pgdt_pub python db/pub/apply_pub.py --verify\n" in out
    assert "pub_011: the file run again on its own: refused (psql:<stdin>:20: ERROR:  migrate_pub_011: metadata.check_result already exists)" in out
    assert "the drill copy is unchanged" in out and "apply_pub --verify on pgdt_pub_drill: exit 0" in out
    assert "rehearse_pub_011.sql: ok: pub_api_ro reads" in out
    assert "the API statement for the member view, as pub_api_ro: 1 row(s), audience member; the store answers 1" in out
    assert "the API statement for the internal view, as pub_api_internal: 2 row(s), audience internal, member; the store answers 2" in out


def test_every_command_of_the_rehearsal_that_can_write_targets_the_drill_and_the_running_database_is_read_in_read_only_sessions(monkeypatch):
    docker = Docker(archived())
    rehearse(monkeypatch, docker)
    children = [(cmd, env) for cmd, env in docker.calls if cmd[0] == sys.executable]
    assert [c[-1] for c, _ in children] == ["--apply", "--apply", "--verify"]
    assert all(c[1] == str(PUB / "apply_pub.py") and env["DT_PUB_CONTAINER"] == d.DRILL for c, env in children)
    assert [env.get("ALLOW_DB_WRITE") for _, env in children] == ["1", "1", None]
    assert [env[apply_pub.READ_ONLY_ENV] for _, env in children] == ["0", "0", "1"]
    for cmd, _ in docker.calls:
        if cmd[0] == "docker" and "psql" in cmd and container_of(cmd) != d.DRILL:
            assert container_of(cmd) == LIVE and cmd[cmd.index("-e") + 1] == apply_pub.READ_ONLY_OPTIONS
    raw = [cmd for cmd, _ in docker.calls if cmd[0] == "docker" and "-1" in cmd]
    assert raw and all(container_of(cmd) == d.DRILL for cmd in raw)


def test_the_checks_session_is_the_checks_file_then_the_api_statements_in_one_transaction_that_is_rolled_back(monkeypatch):
    docker = Docker(archived())
    rehearse(monkeypatch, docker)
    (script,) = docker.sessions
    assert script.startswith("BEGIN;\n" + CHECKS.read_text(encoding="utf-8")) and script.rstrip().endswith("ROLLBACK;")
    assert script.count("SET LOCAL ROLE pub_api_ro;\nSELECT result_id,") == 1 and script.count("SET LOCAL ROLE pub_api_internal;\nSELECT result_id,") == 1


@pytest.mark.parametrize("kind, docker, expected", [
    ("a second apply that applies again", dict(reapply=True), "apply_pub --apply run a second time exited 0 and applied ['pub_011']"),
    ("a file run again that changes the copy", dict(rerun_changes=True), "pub_011: the file run again changed the drill copy"),
    ("a verify that finds a changed file", dict(verify_code=1), "apply_pub --verify on pgdt_pub_drill exited 1"),
    ("a check that does not hold", dict(checks_code=3), "pub_011: the checks on the drill copy stopped: psql:<stdin>:30: ERROR:  rehearse_pub_011: pub_api_ro was not refused"),
    ("a member read that returns an internal row", dict(member_audience="internal"), "pub_011: GET /v1/checks' statement under the member role returned rows of audience ['internal']"),
])
def test_each_way_the_rehearsal_can_go_wrong_is_a_failure_and_no_live_command_is_printed(monkeypatch, capsys, kind, docker, expected):
    failures = rehearse(monkeypatch, Docker(archived(), **docker))
    out = capsys.readouterr().out
    assert any(f.startswith(expected) for f in failures), (kind, failures)
    assert "live command: none, the rehearsal FAILED" in out and "ALLOW_DB_WRITE=1" not in out


def test_an_apply_that_does_not_apply_what_is_pending_stops_the_rehearsal_there(monkeypatch):
    docker = Docker(archived())
    monkeypatch.setattr(d, "apply_pub_on_drill", lambda mode: (3, "psql failed (3): ERROR:  migrate_pub_011: a role of migrate_pub_001 is missing"))
    failures = rehearse(monkeypatch, docker)
    assert len(failures) == 1 and failures[0].startswith("apply_pub --apply on pgdt_pub_drill exited 3 and applied nothing, expected ['pub_011']")


def test_nothing_newer_than_the_archive_is_nothing_to_rehearse(monkeypatch, capsys):
    docker = Docker(archived())
    monkeypatch.setattr(d.subprocess, "run", docker)
    everything = {apply_pub.version_of(f): apply_pub.sha256(f) for f in apply_pub.files()}
    assert d.rehearse(everything, everything, LIVE, lambda label, since: since) == []
    assert "nothing to rehearse" in capsys.readouterr().out and docker.calls == []


def test_a_migration_the_running_database_already_records_gives_no_live_command(monkeypatch, capsys):
    everything = {apply_pub.version_of(f): apply_pub.sha256(f) for f in apply_pub.files()}
    assert rehearse(monkeypatch, Docker(archived(), live=everything)) == []
    out = capsys.readouterr().out
    assert "note: pub_011 is already recorded by the running pgdt_pub" in out and "live command: none, the running pgdt_pub records every migration" in out


def test_a_migration_missing_from_the_running_database_but_in_the_archive_was_not_rehearsed_and_fails(monkeypatch):
    older = {v: h for v, h in archived().items() if v != "pub_010"}
    failures = rehearse(monkeypatch, Docker(archived(), live=older))
    assert failures == ["pub_010: not recorded by the running pgdt_pub but recorded in the archive, so not rehearsed here"]


def test_apply_pub_runs_as_its_own_process_pointed_at_the_drill_and_verify_never_has_the_write_opt_in(monkeypatch):
    seen = []
    monkeypatch.setattr(d.subprocess, "run", lambda cmd, env=None, **kw: seen.append((cmd, env)) or ok(b"pub_011: applied now\n"))
    monkeypatch.setenv("DT_PUB_CONTAINER", LIVE)
    monkeypatch.setenv("ALLOW_DB_WRITE", "1")
    assert d.apply_pub_on_drill("--apply") == (0, "pub_011: applied now\n")
    d.apply_pub_on_drill("--verify")
    (apply_cmd, apply_env), (verify_cmd, verify_env) = seen
    assert apply_cmd == [sys.executable, str(PUB / "apply_pub.py"), "--apply"] and verify_cmd[-1] == "--verify"
    assert apply_env["DT_PUB_CONTAINER"] == verify_env["DT_PUB_CONTAINER"] == d.DRILL
    assert apply_env["ALLOW_DB_WRITE"] == "1" and "ALLOW_DB_WRITE" not in verify_env and verify_env[apply_pub.READ_ONLY_ENV] == "1"
    with pytest.raises(ValueError):
        d.apply_pub_on_drill("--status")
    assert d.applied_now("pub_010: applied\npub_011: not applied\npub_011: applied now\n") == ["pub_011"]


def test_a_session_in_the_running_database_is_read_only_and_one_in_the_drill_is_not(monkeypatch):
    seen = []
    monkeypatch.setattr(d.subprocess, "run", lambda cmd, **kw: seen.append(cmd) or ok(b"1\n"))
    d.psql_in(LIVE, "SELECT 1")
    d.psql_in(d.DRILL, "SELECT 1")
    d.psql_run(d.DRILL, b"SELECT 1;", quiet=True, single_transaction=True)
    assert seen[0][:6] == ["docker", "exec", "-i", "-e", apply_pub.READ_ONLY_OPTIONS, LIVE]
    assert seen[1][:4] == ["docker", "exec", "-i", d.DRILL] and "-e" not in seen[1]
    assert seen[2][-4:] == ["-q", "-1", "-f", "-"]
    for container in (LIVE, d.DRILL, WH_LIVE):                 # a writing warehouse session is the drill copy's only
        with pytest.raises(ValueError):
            d.psql_run(container, b"SELECT 1;", write=True)
    assert len(seen) == 3


def test_the_hashes_are_of_the_bytes_on_disk_and_of_the_lf_bytes_git_holds(tmp_path):
    f = tmp_path / "m.sql"
    f.write_bytes(b"hello\r\n")
    disk, lf, blob = d.file_hashes(f)
    assert disk == hashlib.sha256(b"hello\r\n").hexdigest() and lf == hashlib.sha256(b"hello\n").hexdigest()
    assert blob == "ce013625030ba8dba906f756967f9e9ca394464a"            # git hash-object of "hello\n"
    f.write_bytes(b"hello\n")
    assert d.file_hashes(f)[0] == d.file_hashes(f)[1] == lf


def test_the_state_reads_the_four_schemas_of_the_drill():
    lists = re.findall(r"IN \(([^)]*)\)", d.STATE_SQL)
    schemas = [tuple(s.strip().strip("'") for s in group.split(",")) for group in lists]
    assert schemas.count(d.SCHEMAS) == len(schemas) - 1 and ("metadata", "tenancy") in schemas
    for kind in ("schema", "relation", "column", "constraint", "trigger", "function", "policy", "role", "rows", "contents"):
        assert f"SELECT '{kind} '" in d.STATE_SQL
    assert d.state_change(["a", "b"], ["b", "a"]) == "" and d.state_change(["a"], ["b"]).startswith("1 line(s) gone ['a'], 1 came ['b']")
    assert d.made(["relation x"], ["relation x", "relation y", "column y.a"]) == "column +1, relation +1"


# ---- what the rehearsal checks for migrate_pub_011 ------------------------------------------------------------------------------------------

GRANTS = yaml.safe_load((PUB / "grants.yml").read_text(encoding="utf-8"))
READERS = sorted(r for r, s in GRANTS["roles"].items() if "metadata.check_result" in s.get("select", []))


def test_the_api_statements_are_the_ones_the_store_sends_for_the_checks_route_under_each_role_that_grants_yml_lets_read_the_table():
    statements = d.checks_statements()
    assert sorted(role for _, role, _ in statements) == READERS == ["pub_api_internal", "pub_api_ro"]
    for view, _role, sql in statements:
        assert sql.startswith("SELECT result_id, checked_at, check_id,") and "FROM metadata.check_result" in sql
        assert "row_number() OVER (PARTITION BY subject COLLATE \"C\", check_id COLLATE \"C\", scope::text ORDER BY checked_at DESC, result_id DESC)" in sql
        assert "%s" not in sql and f"WHERE nth <= {CHECK_MAX_HISTORY} AND series <= 200 ORDER BY" in sql
        assert ("(false OR audience = 'member')" in sql) == (view == "member")
    assert d.API_READS == {"pub_011": (d.checks_statements, d.judge_checks)}


def test_the_checks_file_is_not_a_migration_holds_no_transaction_control_and_checks_both_readers_and_the_append_only_triggers():
    text = CHECKS.read_text(encoding="utf-8")
    code = "\n".join(re.sub(r"--.*$", "", line) for line in text.splitlines())
    assert CHECKS not in apply_pub.files() and d.CHECKS_FILE.format(version=apply_pub.version_of(MIGRATION)) == CHECKS.name
    assert not re.search(r"(?im)^\s*(BEGIN|COMMIT|ROLLBACK|START TRANSACTION)\s*;", code)
    assert sorted(set(re.findall(r"SET LOCAL ROLE (\w+);", code))) == READERS
    assert code.count("RESET ROLE;") == len(READERS)
    assert "FOREACH attempt IN ARRAY ARRAY['UPDATE', 'DELETE', 'TRUNCATE'] LOOP" in code
    assert "refused := (SQLERRM LIKE 'metadata.check_result is append-only: ' || attempt || ' is refused%');" in code
    assert code.count("WHEN insufficient_privilege THEN refused := true;") == len(READERS)
    assert "\\" not in code                                                        # nothing psql would read as a meta-command


def test_a_migration_without_checks_says_so_and_runs_nothing(monkeypatch, capsys, tmp_path):
    lone = tmp_path / "migrate_pub_099_x.sql"
    lone.write_text("SELECT 1;\n", encoding="utf-8")
    monkeypatch.setattr(d.subprocess, "run", lambda *a, **k: pytest.fail("nothing should run"))
    assert d.migration_checks(lone) == []
    assert "pub_099: no checks of its own (rehearse_pub_099.sql does not exist, no API statement)" in capsys.readouterr().out


# ---- the whole drill with --rehearse-pending, faked end to end ------------------------------------------------------------------------------

def drill(monkeypatch, tmp_path, docker, *args):
    archive = tmp_path / "pgdt_pub_20261126_024500.7z"
    archive.write_bytes(b"7z")
    dump = b"PGDMP fake dump"
    manifest = {"image": "postgres:16", "dump_sha256": hashlib.sha256(dump).hexdigest(), "migrations": [f"{v}|{h}" for v, h in sorted(archived().items())]}

    def open_archive(cmd, timeout, what, secret=False, **kw):
        assert kw["feed"] == b"key\nkey\n" and not [c for c in cmd if c.startswith("-p")], "the key on 7-Zip's stdin, never its command line"
        stage = pathlib.Path(next(c for c in cmd if c.startswith("-o"))[2:])
        (stage / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        (stage / "pgdt_pub_20261126_024500.dump").write_bytes(dump)
        (stage / "roles.sql").write_text("-- Roles of the publication database\nCREATE ROLE pub_owner NOLOGIN;\n", encoding="utf-8")
    monkeypatch.setattr(d.ap, "find_seven_zip", lambda: "7z")
    monkeypatch.setattr(d.ap, "read_password", lambda env_file: "key")
    monkeypatch.setattr(d.ap, "run", open_archive)
    monkeypatch.setattr(d.subprocess, "run", docker)
    monkeypatch.setattr(d.time, "sleep", lambda s: None)
    monkeypatch.delenv("DT_PUB_CONTAINER", raising=False)
    stage = tmp_path / "stage"
    stage.mkdir()
    return d.main(["--archive", str(archive), "--stage", str(stage), "--env-file", str(tmp_path / "key.env"), *args])


def test_the_drill_with_rehearse_pending_writes_only_its_own_container_and_removes_it(monkeypatch, tmp_path, capsys):
    docker = Docker(archived())
    assert drill(monkeypatch, tmp_path, docker, "--rehearse-pending") == 0
    out = capsys.readouterr().out
    assert set(docker.docker_targets()) == {d.DRILL, LIVE}
    for cmd, _ in docker.calls:
        if cmd[0] == "docker" and cmd[1] in ("run", "rm", "cp", "logs", "inspect"):
            assert d.DRILL in " ".join(cmd) and LIVE not in [c.split(":")[0] for c in cmd]
        if cmd[0] == "docker" and "psql" in cmd and container_of(cmd) == LIVE:
            assert apply_pub.READ_ONLY_OPTIONS in cmd and "-1" not in cmd and "-q" not in cmd
    assert docker.calls[-1][0] == ["docker", "rm", "-f", "-v", d.DRILL]
    assert "   note: pub_011: in this repository, not in the archive: a recovery applies it next" in out
    assert "DT_PUB_CONTAINER=pgdt_pub ALLOW_DB_WRITE=1 python db/pub/apply_pub.py --apply" in out
    assert re.search(r"restore drill and rehearsal clean: 5 rows in 1 tables", out)


def test_the_drill_without_the_option_rehearses_nothing(monkeypatch, tmp_path, capsys):
    docker = Docker(archived())
    assert drill(monkeypatch, tmp_path, docker) == 0
    assert not [cmd for cmd, _ in docker.calls if cmd[0] == sys.executable] and PENDING not in docker.drill
    assert "restore drill clean" in capsys.readouterr().out


def test_a_restore_that_did_not_come_back_whole_is_not_rehearsed(monkeypatch, tmp_path, capsys):
    docker = Docker(archived())
    real = docker.psql

    def fewer_live_rows(cmd, data):
        if container_of(cmd) == LIVE and "SELECT count(*) FROM" in (cmd[cmd.index("-c") + 1] if "-c" in cmd else data.decode()):
            return ok(b"4\n")
        return real(cmd, data)
    docker.psql = fewer_live_rows
    assert drill(monkeypatch, tmp_path, docker, "--rehearse-pending") == 1
    out = capsys.readouterr().out
    assert "rehearsal: not run, the restore did not come back whole" in out and PENDING not in docker.drill


def checks_session_output(broken):
    """(exit code, stdout, stderr) of the checks session as psql -q -At gives them, made from the checks file itself. `broken` is "guard": pub_api_ro holds
    INSERT, so the file's first DO block raises and ON_ERROR_STOP ends the session before any line is printed; or "member": the file's checks hold and the
    member view's @@rehearse section returns the internal probe row."""
    text = CHECKS.read_text(encoding="utf-8")
    if broken == "guard":
        end = next(i for i, line in enumerate(text.splitlines(), 1) if line.startswith("END $$;")) + 1     # +1: the drill's BEGIN; comes first
        attempt = re.search(r"'(INSERT INTO metadata\.check_result [^\n]*)',\n", text).group(1).replace("''", "'")
        err = (f"psql:<stdin>:{end}: ERROR:  rehearse_pub_011: pub_api_ro was not refused by its grants: {attempt}\n"
               "CONTEXT:  PL/pgSQL function inline_code_block line 24 at RAISE\n")
        return 3, "", err
    out = re.findall(r"^SELECT '(ok: [^']*)';", text, re.M)
    out += ["@@rehearse member", CSV_HEADER, csv_row("rehearse.member", "member"), csv_row("rehearse.internal", "internal"),
            "@@rehearse internal", CSV_HEADER, csv_row("rehearse.member", "member"), csv_row("rehearse.internal", "internal"), "@@rehearse"]
    return 0, "\n".join(out) + "\n", ""


@pytest.mark.parametrize("broken, fail_line", [
    ("guard", re.escape("   FAIL: pub_011: the checks on the drill copy stopped: psql:<stdin>:") + r"\d+"
              + re.escape(": ERROR:  rehearse_pub_011: pub_api_ro was not refused by its grants: INSERT INTO metadata.check_result (check_id,")),
    ("member", re.escape("   FAIL: pub_011: GET /v1/checks' statement under the member role returned rows of audience ['internal', 'member']") + "$"),
])
def test_a_broken_guard_or_api_read_in_the_checks_session_is_a_fail_line_and_the_drill_is_not_clean(monkeypatch, tmp_path, capsys, broken, fail_line):
    docker = Docker(archived())
    real = docker.psql

    def checks_session(cmd, data):
        if "-q" in cmd:
            docker.sessions.append(data.decode("utf-8"))
            code, out, err = checks_session_output(broken)
            return ok(out.encode(), err.encode(), code)
        return real(cmd, data)
    docker.psql = checks_session
    assert drill(monkeypatch, tmp_path, docker, "--rehearse-pending") == 1
    out = capsys.readouterr().out
    assert re.search(fail_line, out, re.M) and len(docker.sessions) == 1
    assert ("rehearse_pub_011.sql: ok: pub_api_ro reads" in out) == (broken == "member")
    assert "live command: none, the rehearsal FAILED" in out and "ALLOW_DB_WRITE=1" not in out
    assert re.search(r"restore drill and rehearsal FAILED: 5 rows in 1 tables", out) and "rehearsal clean" not in out
    assert docker.calls[-1][0] == ["docker", "rm", "-f", "-v", d.DRILL]


def test_the_drill_refuses_to_take_its_own_container_for_the_running_database(monkeypatch, capsys):
    monkeypatch.setenv("DT_PUB_CONTAINER", d.DRILL)
    monkeypatch.setattr(d.subprocess, "run", lambda *a, **k: pytest.fail("nothing should run"))
    assert d.main(["--rehearse-pending"]) == 1
    out = capsys.readouterr().out
    assert out.startswith("FAIL: DT_PUB_CONTAINER names the drill container pgdt_pub_drill") and out.count("\n") == 1


def test_the_folder_and_the_key_file_are_archive_pubs_host_settings(monkeypatch, tmp_path, capsys):
    monkeypatch.delenv("DT_PUB_CONTAINER", raising=False)
    monkeypatch.delenv("DT_PUB_BACKUP_DIR", raising=False)
    monkeypatch.setattr(d.ap, "find_seven_zip", lambda: "7z")
    assert d.main([]) == 1
    assert capsys.readouterr().out.startswith("FAIL: DT_PUB_BACKUP_DIR is not set")
    (tmp_path / "pgdt_pub_20261125_024500.7z").write_bytes(b"")
    (tmp_path / "pgdt_pub_20261126_024500.7z").write_bytes(b"")
    (tmp_path / "other.7z").write_bytes(b"")
    assert d.newest_archive(tmp_path).name == "pgdt_pub_20261126_024500.7z"


# ---- the drill containers: only its own, labelled, are started or removed ------------------------------------------------------------------

RUNNING = ("pgdt_pub", "pgdt_pub_prd", "pgdt-prd-kcdb", "pgdt-prd-keycloak", "pgdt_pub_drill2", "pgdt-db", "pgdt_kc_drill_old")


@pytest.mark.parametrize("name", RUNNING)
def test_a_container_without_a_drill_name_is_refused_before_docker_is_asked(monkeypatch, name):
    monkeypatch.setattr(d.subprocess, "run", lambda *a, **k: pytest.fail("Docker must not be asked"))
    assert d.remove_drill(name).startswith(f"refusing to remove {name}: this drill removes only its own containers")


def test_a_drill_named_container_without_the_throwaway_label_is_left_alone(monkeypatch):
    daemon = Daemon({d.DRILL: "", d.KC_DRILL: "false"})
    monkeypatch.setattr(d.subprocess, "run", lambda cmd, **kw: daemon.calls.append((list(cmd), None)) or daemon.lifecycle(list(cmd)) or ok())
    for name in (d.DRILL, d.KC_DRILL):
        assert "does not carry the label pgdt.throwaway=true" in d.remove_drill(name)
    assert not [c for c, _ in daemon.calls if c[1] == "rm"] and set(daemon.containers) == {d.DRILL, d.KC_DRILL}


def test_a_labelled_drill_container_is_removed_with_its_anonymous_volume_and_an_absent_one_is_nothing_to_do(monkeypatch):
    daemon = Daemon({d.KC_DRILL: "true"})
    monkeypatch.setattr(d.subprocess, "run", lambda cmd, **kw: daemon.calls.append((list(cmd), None)) or daemon.lifecycle(list(cmd)) or ok())
    assert d.remove_drill(d.KC_DRILL) is None and d.remove_drill(d.DRILL) is None
    assert [c for c, _ in daemon.calls if c[1] == "rm"] == [["docker", "rm", "-f", "-v", d.KC_DRILL]] and daemon.containers == {}


def test_the_drill_stops_on_an_unlabelled_leftover_and_starts_nothing(monkeypatch, tmp_path, capsys):
    docker = Docker(archived(), containers={d.DRILL: ""})
    assert drill(monkeypatch, tmp_path, docker) == 1
    out = capsys.readouterr().out
    assert out.startswith("FAIL: refusing to remove pgdt_pub_drill: it does not carry the label") and docker.containers == {d.DRILL: ""}
    assert not [c for c, _ in docker.calls if c[:2] in (["docker", "run"], ["docker", "rm"])]


def test_a_drill_container_is_labelled_has_no_network_and_no_port_and_gets_its_password_by_name(monkeypatch, tmp_path):
    docker = Docker(archived())
    assert drill(monkeypatch, tmp_path, docker) == 0
    ((run, env),) = [(c, e) for c, e in docker.calls if c[:2] == ["docker", "run"]]
    assert run[run.index("--label") + 1] == "pgdt.throwaway=true" and run[run.index("--network") + 1] == "none"
    assert "-p" not in run and "--publish" not in run and "-v" not in run and "--volume" not in run and "--mount" not in run
    assert run[run.index("-e") + 1] == "POSTGRES_PASSWORD" and len(env["POSTGRES_PASSWORD"]) == 32 and env["POSTGRES_PASSWORD"] not in " ".join(run)
    assert docker.containers == {}                                                   # removed at the end, with its volume


def test_the_drill_prints_the_archives_age_and_the_time_it_took(monkeypatch, tmp_path, capsys):
    assert drill(monkeypatch, tmp_path, Docker(archived())) == 0
    out = capsys.readouterr().out.splitlines()
    assert re.match(r"archive pgdt_pub_20261126_024500\.7z \(2 bytes, written \d{4}-\d\d-\d\d \d\d:\d\d UTC, 0\.0 h ago\)", out[0])
    assert re.fullmatch(r"restore drill clean: 5 rows in 1 tables; the whole run took \d+ s \(\d+\.\d min\); the archive was 0\.0 h old", out[-1])


def test_the_archives_age_is_from_its_written_time(tmp_path):
    f = tmp_path / "a.7z"
    f.write_bytes(b"")
    import os as _os
    _os.utime(f, (1_800_000_000, 1_800_000_000))
    written, age = d.archive_age(f, now=d.datetime.datetime.fromtimestamp(1_800_000_000 + 9 * 3600, d.datetime.UTC))
    assert written.isoformat() == "2027-01-15T08:00:00+00:00" and age == 9.0


# ---- the Keycloak drill (--keycloak prd) ----------------------------------------------------------------------------------------------------

KC_LIVE = "pgdt-prd-kcdb"
PERSONAL = b"alice@example.test|Alice|Liddell|$2a$10$hashhashhash"          # what a statement that read rows would get: it must never be sent


class KcDocker(Daemon):
    """subprocess.run for the Keycloak drill: docker ps finds the running database by its labels, psql sessions answer the drill's counting statements and
    nothing else, and every other Docker command is the daemon's."""

    def __init__(self, restored=None, live=None, realm=1, users=3, clients=2, restore_code=0, containers=None):
        super().__init__(containers)
        self.restored = dict(restored or {"realm": 2, "client": 14, "user_entity": 4, "credential": 4, "keycloak_role": 30, "user_session": 1})
        self.live = dict(self.restored if live is None else live)
        self.realm, self.users, self.clients, self.restore_code = realm, users, clients, restore_code
        self.statements = []

    def __call__(self, cmd, input=None, env=None, **kw):
        cmd = list(cmd)
        self.calls.append((cmd, env))
        if cmd[:2] == ["docker", "ps"]:
            assert "label=com.docker.compose.project=pgdt_prd" in cmd and "label=com.docker.compose.service=keycloak-db" in cmd
            return ok(KC_LIVE.encode() + b"\n")
        if cmd[:2] == ["docker", "exec"] and "psql" in cmd:
            sql = input.decode("utf-8")
            self.statements.append((container_of(cmd), sql))
            assert cmd[cmd.index("-U") + 1] == "keycloak" and cmd[cmd.index("-d") + 1] == "keycloak"
            counts = self.restored if container_of(cmd) == d.KC_DRILL else self.live
            answers = {d.KC_SQL["tables"]: "".join(f"{t}|{n}\n" for t, n in counts.items()), d.KC_SQL["realm"]: f"{self.realm}\n",
                       d.KC_SQL["users"]: f"{self.users}\n", d.KC_SQL["clients"]: f"{self.clients}\n"}
            return ok(answers[sql].encode() if sql in answers else PERSONAL)
        if cmd[:2] == ["docker", "exec"] and "pg_restore" in cmd:
            err = b'pg_restore: error: could not execute query: ERROR:  duplicate key value violates unique constraint "uk_ru8tt6t700s9v50bu18ws5ha6"\n' \
                  b"DETAIL:  Key (realm_id, username)=(pgdt, alice@example.test) already exists.\n"
            return ok(stderr=err if self.restore_code else b"", code=self.restore_code)
        return self.lifecycle(cmd) or ok()


def kc_drill(monkeypatch, tmp_path, docker, manifest_counts=None, dump=b"PGDMP keycloak", *args):
    archive = tmp_path / "prd-20261204T164500Z.7z"
    archive.write_bytes(b"7z")
    opened = []
    manifest = {"stack": "prd", "store": "postgres", "counts": manifest_counts or {"users": 3, "groups": 1, "clients": 2},
                "files": {"keycloak.dump": {"bytes": len(dump), "sha256": hashlib.sha256(b"PGDMP keycloak").hexdigest()}}}

    def open_archive(cmd, timeout, what, secret=False, **kw):
        assert kw["feed"] == b"key\nkey\n" and not [c for c in cmd if c.startswith("-p")], "the key on 7-Zip's stdin, never its command line"
        opened.append(cmd)
        stage = pathlib.Path(next(c for c in cmd if c.startswith("-o"))[2:])
        (stage / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        (stage / "keycloak.dump").write_bytes(dump)
    monkeypatch.setattr(d.ap, "find_seven_zip", lambda: "7z")
    monkeypatch.setattr(d.ap, "read_password", lambda env_file: "key")
    monkeypatch.setattr(d.ap, "run", open_archive)
    monkeypatch.setattr(d.subprocess, "run", docker)
    monkeypatch.setattr(d.time, "sleep", lambda s: None)
    stage = tmp_path / "stage"
    stage.mkdir()
    code = d.main(["--keycloak", "prd", "--archive", str(archive), "--stage", str(stage), "--env-file", str(tmp_path / "key.env"), *args])
    return code, opened, stage


def test_the_keycloak_drill_restores_the_newest_dump_into_its_own_container_and_counts_against_the_running_database(monkeypatch, tmp_path, capsys):
    docker = KcDocker()
    code, opened, stage = kc_drill(monkeypatch, tmp_path, docker)
    out = capsys.readouterr().out
    assert code == 0, out
    assert opened[0][-2:] == ["manifest.json", "keycloak.dump"]                    # the export's JSON files are never written out
    assert re.fullmatch(r"Keycloak restore drill of prd clean: 55 rows in 6 tables; the whole run took \d+ s \(\d+\.\d min\); the archive was \d+\.\d h old",
                        out.splitlines()[-1]), out
    assert "   realm pgdt: present; 3 users and 2 clients restored, the archive's export recorded 3 and 2" in out
    assert "   rows restored (running): realm 2 (2), client 14 (14), user_entity 4 (4), credential 4 (4)" in out
    ((run, env),) = [(c, e) for c, e in docker.calls if c[:2] == ["docker", "run"]]
    compose = yaml.safe_load((REPO / "conf" / "gateway" / "compose.yaml").read_text(encoding="utf-8"))["services"]["keycloak-db"]
    assert run[-1] == compose["image"] and run[run.index("--name") + 1] == d.KC_DRILL and run[run.index("--network") + 1] == "none"
    assert env["POSTGRES_USER"] == env["POSTGRES_DB"] == "keycloak" and env["POSTGRES_PASSWORD"] not in " ".join(run)
    assert docker.calls[-1][0] == ["docker", "rm", "-f", "-v", d.KC_DRILL] and docker.containers == {} and not stage.exists()
    assert not [c for c, _ in docker.calls if c[:2] == ["docker", "run"] and any("keycloak/keycloak" in x for x in c)]   # no Keycloak server is started


def test_the_keycloak_drill_never_names_the_running_database_but_in_read_only_sessions(monkeypatch, tmp_path):
    docker = KcDocker()
    kc_drill(monkeypatch, tmp_path, docker)
    assert set(docker.docker_targets()) == {d.KC_DRILL, KC_LIVE}
    for cmd, _ in docker.calls:
        if cmd[0] == "docker" and KC_LIVE in " ".join(cmd):
            assert cmd[:5] == ["docker", "exec", "-i", "-e", apply_pub.READ_ONLY_OPTIONS] and container_of(cmd) == KC_LIVE, cmd
        if cmd[0] == "docker" and "psql" in cmd:
            assert apply_pub.READ_ONLY_OPTIONS in cmd, cmd                                         # the drill copy too: the drill only counts
        if cmd[:2] in (["docker", "run"], ["docker", "rm"], ["docker", "cp"]) or (cmd[:2] == ["docker", "exec"] and "pg_restore" in cmd):
            assert d.KC_DRILL in " ".join(cmd) and KC_LIVE not in " ".join(cmd), cmd


def test_the_keycloak_drill_reads_and_prints_counts_only_never_a_column_of_personal_data(monkeypatch, tmp_path, capsys):
    docker = KcDocker(users=2)                                                     # a failure too: its lines must hold no personal data either
    code, _, _ = kc_drill(monkeypatch, tmp_path, docker)
    out = capsys.readouterr().out
    assert code == 1 and "FAIL: 2 users of the realm pgdt restored, but the archive's export recorded 3" in out
    assert {sql for _, sql in docker.statements} <= set(d.KC_SQL.values()) and len(docker.statements) == 5
    assert all(f"name = '{d.akc.REALM}'" in d.KC_SQL[name] for name in ("realm", "users", "clients"))          # the realm the backup exports
    assert "alice" not in out.lower() and "example.test" not in out and "$2a$" not in out
    for name, sql in d.KC_SQL.items():
        selected = re.match(r"SELECT (.*?) FROM (public\.\w+|pg_tables)", sql).group(1)
        assert selected == "count(*)" or (name == "tables" and selected.startswith("tablename || '|' || (xpath('/row/n/text()', query_to_xml(format('SELECT count(*) AS n")), name
        assert not re.search(r"\b(username|email|first_name|last_name|secret|secret_data|credential_data|value|hash|salt|password)\b", sql, re.I), name


def test_a_constraint_error_of_the_restore_is_one_line_without_its_key_values(monkeypatch, tmp_path, capsys):
    code, _, _ = kc_drill(monkeypatch, tmp_path, KcDocker(restore_code=1))
    out = capsys.readouterr().out
    assert code == 1 and out.splitlines()[-1].startswith('FAIL: pg_restore failed: pg_restore: error: could not execute query: ERROR:  duplicate key value')
    assert "alice" not in out and "DETAIL" not in out
    assert d.kc_reason("ERROR:  x\nDETAIL:  Key (a)=(b) exists.\n") == "ERROR:  x" and d.kc_reason("ERROR: k (a)=(secret) y") == "ERROR: k (a)=(...) y"


@pytest.mark.parametrize("docker, expected", [
    (dict(realm=0), "the realm pgdt is not in the restored copy"),
    (dict(clients=1), "1 clients of the realm pgdt restored, but the archive's export recorded 2"),
    (dict(restored={"realm": 2, "client": 14, "user_entity": 0, "credential": 4}), "user_entity: no rows in the restored copy"),
    (dict(restored={"realm": 2, "client": 14, "user_entity": 4}), "credential: not in the restored copy"),
])
def test_a_restore_that_is_not_whole_is_a_fail_line_and_the_container_is_still_removed(monkeypatch, tmp_path, capsys, docker, expected):
    docker = KcDocker(**docker)
    code, _, _ = kc_drill(monkeypatch, tmp_path, docker)
    out = capsys.readouterr().out
    assert code == 1 and f"   FAIL: {expected}" in out and "Keycloak restore drill of prd FAILED" in out.splitlines()[-1]
    assert docker.calls[-1][0] == ["docker", "rm", "-f", "-v", d.KC_DRILL] and docker.containers == {}


def test_a_difference_from_the_running_database_is_a_note_not_a_failure():
    restored = {"realm": 2, "client": 14, "user_entity": 4, "credential": 4, "user_session": 1}
    failures, notes = d.compare_keycloak(restored, dict(restored, user_entity=5, user_session=0, event_entity=3), 1, 3, 2, {"users": 3, "clients": 2})
    assert failures == []
    assert notes == ["event_entity: in the running database, not in the restored copy (Keycloak's schema changed since the archive?)",
                     "user_entity: 4 rows restored, 5 in the running database", "user_session: 1 rows restored, 0 in the running database"]
    assert d.compare_keycloak(restored, restored, 1, 3, 2, {})[0] == ["manifest.json records no count of users", "manifest.json records no count of clients"]


def test_a_damaged_dump_is_a_fail_and_nothing_is_started(monkeypatch, tmp_path, capsys):
    docker = KcDocker()
    code, _, _ = kc_drill(monkeypatch, tmp_path, docker, None, b"PGDMP damaged")
    out = capsys.readouterr().out
    assert code == 1 and out.splitlines()[-1] == "FAIL: the sha256 of keycloak.dump does not match manifest.json: the backup is damaged"
    assert not [c for c, _ in docker.calls if c[:2] == ["docker", "run"]]


def test_the_keycloak_drill_restores_a_postgresql_store_only_and_does_not_rehearse(monkeypatch, capsys):
    monkeypatch.setattr(d.subprocess, "run", lambda *a, **k: pytest.fail("nothing should run"))
    assert d.main(["--keycloak", "lan"]) == 1                                       # lan keeps Keycloak in the embedded file store
    assert capsys.readouterr().out.startswith("FAIL: the stack lan keeps Keycloak in the embedded file store (KC_DB dev-file)")
    with pytest.raises(SystemExit) as e:
        d.main(["--keycloak", "prd", "--rehearse-pending"])
    assert e.value.code == 2


def test_the_newest_keycloak_archive_is_the_stacks_by_the_stamp_in_its_name(tmp_path):
    for name in ("prd-20261203T164500Z.7z", "prd-20261204T164500Z.7z", "lan-20261205T164500Z.7z", "prd-20261205T164500Z.7z.partial"):
        (tmp_path / name).write_bytes(b"")
    assert d.newest_archive(tmp_path, d.akc.archive_pattern("prd")).name == "prd-20261204T164500Z.7z"
    with pytest.raises(SystemExit, match="no archive matching"):
        d.newest_archive(tmp_path / "missing", d.akc.archive_pattern("prd"))


# ---- the warehouse of record's restore drill from pgBackRest (--pgbackrest, decision 0062) ------------------------------------------------------

WH_LIVE = "pgdt-db"
WH_STANZA = "pgdt-warehouse"
WH_IMAGE = "pgdt-postgis-h3:16-3.4-h3.4.2.2-pgbackrest2.59.1"
WH_REPO_VOLUME = "pgdt-db-pgbackrest"
WH_KEY = "the-repository-key"
GIB = 2 ** 30
WH_INFO = [{"name": WH_STANZA, "status": {"code": 0, "message": "ok"}, "cipher": "aes-256-cbc",
            "backup": [{"label": "20261205-200000F", "type": "full", "timestamp": {"start": 1, "stop": 2}, "info": {"size": 100 * GIB, "repository": {"size": 30 * GIB}}},
                       {"label": "20261206-003000F_20261206-003000D", "type": "diff", "timestamp": {"start": 3, "stop": 4}, "info": {"size": 100 * GIB, "repository": {"size": 3 * GIB}}}]}]
WH_COPY = {"policies": "14", "replay": "1000.0", "registers": "1", "register_rows": "6378"}
WH_RUNNING = {"policies": "14", "replay": "", "registers": "1", "register_rows": "6378"}
WH_SERVER_LOG = b"LOG:  redo done at 0/B1B6430\nFATAL:  recovery ended before configured recovery target was reached\n"
WH_COUNTS = {"canonical.substation_master": 6378, "public_data.flow_measured": 1000}


class WhDocker(Daemon):
    """subprocess.run for the warehouse drill: Docker, pgBackRest and psql in the running warehouse and in the drill copy, all faked, every command recorded."""

    def __init__(self, copy=None, counts_copy=None, counts_live=None, containers=None, copy_down=False):
        super().__init__(containers)
        self.copy, self.counts_copy, self.counts_live = copy or WH_COPY, counts_copy or WH_COUNTS, counts_live or WH_COUNTS
        self.copy_down = copy_down                        # the copy's server stopped after pg_ctl returned: every psql in it fails

    def psql(self, cmd, data):
        container, sql = container_of(cmd), (data or b"").decode("utf-8")
        if container != d.WH_DRILL:
            assert container == WH_LIVE and apply_pub.READ_ONLY_OPTIONS in cmd, f"a write-capable session in {container}"
        elif self.copy_down:
            return ok(stderr=b'psql: error: connection to server on socket "/var/run/postgresql/.s.PGSQL.5432" failed: No such file or directory', code=2)
        counts = self.counts_copy if container == d.WH_DRILL else self.counts_live
        if sql == d.WH_FACTS_SQL:
            facts = self.copy if container == d.WH_DRILL else WH_RUNNING
            return ok("".join(f"{k}|{v}\n" for k, v in facts.items()).encode())
        if sql == d.WH_TABLES_SQL:
            return ok("".join(f"{k}|{v}\n" for k, v in counts.items()).encode())
        if "pg_is_in_recovery" in sql:
            return ok(b"recovery|false\n")
        raise AssertionError(f"unexpected statement in {container}: {sql[:100]}")

    def __call__(self, cmd, input=None, env=None, **kw):
        cmd = list(cmd)
        self.calls.append((cmd, env))
        if cmd[:2] == ["docker", "exec"] and "psql" in cmd:
            return self.psql(cmd, input)
        if cmd[:2] == ["docker", "exec"] and "info" in cmd and "pgbackrest" in cmd:
            assert cmd[:5] == ["docker", "exec", "-u", "postgres", WH_LIVE] and "--output=json" in cmd
            return ok(json.dumps(WH_INFO).encode())
        if cmd[:2] == ["docker", "info"]:
            return ok(b"/docker-root\n")
        if cmd[:2] == ["docker", "inspect"] and "{{.Config.Image}}" in cmd:
            return ok((WH_IMAGE + "\n").encode())
        if cmd[:2] == ["docker", "inspect"] and any("{{range .Mounts}}" in c for c in cmd):
            return ok((WH_REPO_VOLUME + "\n").encode())
        if cmd[:2] == ["docker", "exec"] and "tail" in cmd:
            assert cmd[cmd.index("tail") - 1] == d.WH_DRILL and cmd[-1] == d.WH_SERVER_LOG, "only the copy's server log is read"
            return ok(WH_SERVER_LOG)
        return self.lifecycle(cmd) or ok()


def wh_drill(monkeypatch, tmp_path, docker, free=500 * GIB, *args):
    env = tmp_path / ".env"
    env.write_text(f"BACKUP_ENCRYPT_PASSWORD={WH_KEY}\n", encoding="utf-8")
    monkeypatch.setattr(d.subprocess, "run", docker)
    monkeypatch.setattr(d.shutil, "disk_usage", lambda p: type("U", (), {"free": free})())
    monkeypatch.setattr(d.time, "sleep", lambda s: None)
    return d.main(["--pgbackrest", WH_STANZA, "--container", WH_LIVE, "--env-file", str(env), *args])


def test_the_drill_container_is_throwaway_without_network_or_port_with_the_repository_read_only_and_the_key_by_name_only():
    argv = d.drill_run_argv(WH_IMAGE, WH_REPO_VOLUME)
    assert argv[:2] == ["docker", "run"] and argv[argv.index("--name") + 1] == "pgdt_wh_drill"
    assert argv[argv.index("--label") + 1] == "pgdt.throwaway=true" and argv[argv.index("--network") + 1] == "none"
    assert not {"-p", "--publish", "-P"} & set(argv) and not [a for a in argv if a.startswith("--publish")]
    volumes = [argv[i + 1] for i, a in enumerate(argv) if a in ("-v", "--volume")]
    assert volumes == [f"{WH_REPO_VOLUME}:/var/lib/pgbackrest:ro"], "the repository read-only, and no volume else: the data volume is the image's anonymous one"
    assert "PGBACKREST_REPO1_CIPHER_PASS" in argv and not any(WH_KEY in a for a in argv)
    assert argv[-2:] == [WH_IMAGE, "infinity"] and argv[argv.index("--entrypoint") + 1] == "sleep"


def test_the_restore_recovers_to_the_end_of_the_archive_promotes_and_keeps_archive_mode_off_in_the_copy():
    argv = d.restore_argv(d.WH_DRILL, WH_STANZA)
    assert argv[:5] == ["docker", "exec", "-u", "postgres", "pgdt_wh_drill"] and argv[-1] == "restore"
    assert {"--type=default", "--archive-mode=off", f"--stanza={WH_STANZA}"} <= set(argv)
    assert not any(a.startswith("--target-action") for a in argv)   # pgBackRest refuses it without a target type (exit 31)
    assert not [a for a in argv if a.startswith(("--target=", "--type=time"))], "no recovery target: a quiet archive never reaches one"
    assert "max_connections=200" in d.server_options() and "shared_buffers=2GB" in d.server_options() and "archive_mode=off" in d.server_options()


def test_a_clean_drill_runs_only_in_its_own_container_reads_the_running_one_read_only_and_prints_rto_and_rpo(monkeypatch, tmp_path, capsys):
    docker = WhDocker(copy=dict(WH_COPY, replay=str(time.time() - 900)))       # the copy's last transaction 15 minutes before the drill's start
    assert wh_drill(monkeypatch, tmp_path, docker) == 0
    out = capsys.readouterr().out
    assert re.search(r"RTO: restore \d+ s, recovery \d+ s, checks \d+ s, total \d+ s \(.* min\); RPO: 15\.0 min \(the drill's start minus", out), out
    assert "recovery to the end of the archive" in out and not [c for c, _ in docker.calls if "tail" in c], "no log is read on a clean run"
    assert "warehouse restore drill of pgdt-warehouse clean: 7,378 rows in 2 tables" in out and WH_KEY not in out
    calls = [c for c, _ in docker.calls]
    run = next(c for c in calls if c[:2] == ["docker", "run"])
    assert run == d.drill_run_argv(WH_IMAGE, WH_REPO_VOLUME), "the image and the repository volume are the live container's"
    assert calls.index(run) < next(i for i, c in enumerate(calls) if "restore" in c and "pgbackrest" in c) < next(i for i, c in enumerate(calls) if "pg_ctl" in c)
    live_calls = [c for c in calls if WH_LIVE in c and c[:2] == ["docker", "exec"]]
    assert all("info" in c or "psql" in c for c in live_calls), "the running warehouse is only read"
    assert [c for c in calls if c[:2] == ["docker", "rm"]] == [["docker", "rm", "-f", "-v", "pgdt_wh_drill"]] and docker.containers == {}
    assert not any(WH_KEY in " ".join(c) for c in calls)
    assert docker.calls[[c for c, _ in docker.calls].index(run)][1]["PGBACKREST_REPO1_CIPHER_PASS"] == WH_KEY, "by environment, as the key of the drill container"


def test_a_drill_with_less_free_space_than_one_point_two_times_the_database_refuses_and_starts_nothing(monkeypatch, tmp_path, capsys):
    docker = WhDocker()
    assert wh_drill(monkeypatch, tmp_path, docker, free=119 * GIB) == 1
    out = capsys.readouterr().out
    assert out.startswith("FAIL: the free space on Docker's data root, 119.0 GiB, is under 1.2 times the newest backup's database size (100.0 GiB)")
    assert not [c for c, _ in docker.calls if c[:2] in (["docker", "run"], ["docker", "rm"])] and docker.containers == {}
    assert d.space_problem(120 * GIB, 100 * GIB) is None and d.space_problem(None, 1)


def test_the_drill_stops_on_an_unlabelled_leftover_of_its_own_name(monkeypatch, tmp_path, capsys):
    docker = WhDocker(containers={d.WH_DRILL: ""})
    assert wh_drill(monkeypatch, tmp_path, docker) == 1
    assert "refusing to remove pgdt_wh_drill: it does not carry the label" in capsys.readouterr().out and docker.containers == {d.WH_DRILL: ""}
    assert not [c for c, _ in docker.calls if c[:2] in (["docker", "run"], ["docker", "rm"])]


def test_more_rows_in_the_copy_a_missing_table_or_a_wrong_policy_count_fail_and_fewer_rows_is_a_note(monkeypatch, tmp_path, capsys):
    more = dict(WH_COUNTS, **{"public_data.flow_measured": 1001})
    assert wh_drill(monkeypatch, tmp_path, WhDocker(counts_copy=more)) == 1
    assert "public_data.flow_measured: 1,001 rows restored but only 1,000" in capsys.readouterr().out
    assert wh_drill(monkeypatch, tmp_path, WhDocker(counts_copy={"canonical.substation_master": 6378})) == 1
    assert "public_data.flow_measured: not in the restored copy" in capsys.readouterr().out
    fewer = dict(WH_COUNTS, **{"public_data.flow_measured": 990})
    assert wh_drill(monkeypatch, tmp_path, WhDocker(counts_copy=fewer)) == 0
    assert "note: public_data.flow_measured: 10 more rows in the running database" in capsys.readouterr().out
    assert wh_drill(monkeypatch, tmp_path, WhDocker(copy=dict(WH_COPY, policies="13"))) == 1
    assert "13 row-security policies on substation_master and estimation_run in the copy, not 14" in capsys.readouterr().out


def test_the_judge_fails_on_a_register_that_differs_and_a_replay_later_than_the_drills_start():
    live = WH_RUNNING
    assert d.judge_warehouse(WH_COPY, live, 1000.0, 1100.0, WH_COUNTS, WH_COUNTS) == ([], [])
    failures, _ = d.judge_warehouse(dict(WH_COPY, register_rows="6377"), live, 1000.0, 1100.0, WH_COUNTS, WH_COUNTS)
    assert failures == ["the register has 6377 rows in the copy and 6378 in the running warehouse"]
    # recovery to the end of the archive may replay what the warehouse archived during the drill: a note, never a failure
    failures, notes = d.judge_warehouse(dict(WH_COPY, replay="1000.5"), live, 1000.0, 1100.0, WH_COUNTS, WH_COUNTS)
    assert failures == [] and notes == ["the copy replayed a transaction the warehouse archived during the drill"]
    failures, _ = d.judge_warehouse(dict(WH_COPY, replay="1100.5"), live, 1000.0, 1100.0, WH_COUNTS, WH_COUNTS)
    assert failures == ["the copy's last replayed transaction is later than its promotion"]
    failures, notes = d.judge_warehouse(dict(WH_COPY, replay=""), live, 1000.0, 1100.0, WH_COUNTS, WH_COUNTS)
    assert failures == [] and "no transaction was replayed" in notes[0]


def test_a_failed_psql_in_the_copy_prints_the_tail_of_its_server_log_then_fails_and_removes_the_copy(monkeypatch, tmp_path, capsys):
    docker = WhDocker(copy_down=True)                 # pg_ctl -w returned, then the server stopped (recovery ended early)
    assert wh_drill(monkeypatch, tmp_path, docker) == 1
    lines = capsys.readouterr().out.splitlines()
    calls = [c for c, _ in docker.calls]
    tails = [c for c in calls if "tail" in c]
    assert tails == [["docker", "exec", "-u", "postgres", d.WH_DRILL, "tail", "-n", "30", d.WH_SERVER_LOG]]
    assert calls.index(tails[0]) > next(i for i, c in enumerate(calls) if "pg_ctl" in c)
    log = lines.index(f"   the last 30 lines of {d.WH_SERVER_LOG} in {d.WH_DRILL}:")
    assert lines[log + 2] == "   | FATAL:  recovery ended before configured recovery target was reached"
    assert lines[-1].startswith(f"FAIL: psql failed in {d.WH_DRILL}: ") and "No such file or directory" in lines[-1] and log < len(lines) - 1
    assert [c for c in calls if c[:2] == ["docker", "rm"]] == [["docker", "rm", "-f", "-v", "pgdt_wh_drill"]] and docker.containers == {}
    assert not any(WH_KEY in line for line in lines)


def test_the_options_of_the_warehouse_drill_are_checked_before_anything_runs(capsys):
    for argv in (["--pgbackrest", WH_STANZA], ["--container", WH_LIVE], ["--pgbackrest", WH_STANZA, "--container", WH_LIVE, "--rehearse-pending"],
                 ["--pgbackrest", WH_STANZA, "--container", WH_LIVE, "--keycloak", "prd"]):
        with pytest.raises(SystemExit) as e:
            d.main(argv)
        assert e.value.code == 2
    assert d.WH_DRILL in d.DRILL_CONTAINERS and d.WH_DRILL == "pgdt_wh_drill"
    assert d.WH_CONNECTIONS in d.dd.SERVER
    capsys.readouterr()


# ---- the rehearsal of the Flyway handover on the warehouse drill copy (--rehearse-handover, #552) --------------------------------------------------

DIGEST = "a" * 64
NEW = [int(f.name.split("_")[1]) for f in d.flyway_migrate.files_above_baseline("warehouse")]
PASSWORD = "s3cret-throwaway-password"
HBA_PATH = "/var/lib/postgresql/data/pg_hba.conf"
HBA_BEFORE = ["local all all trust", "host all dbt_runner all scram-sha-256", "host all all all reject"]   # record_hba.sh's file before #552's line


class HandoverDocker(WhDocker):
    """WhDocker, and the rehearsal's writing sessions in the copy, Flyway's history table, the ledger and the Flyway containers. `applies` are the
    versions the faked first migrate records; `again` is what a second migrate records; `kind` is the ledger's relkind afterwards."""

    def __init__(self, applies=None, again=(), kind="v", **kw):
        super().__init__(**kw)
        self.applies, self.again, self.kind = NEW if applies is None else applies, list(again), kind
        self.history, self.ledger, self.order, self.flyway_env = [], {"000", "071", "072"}, [], []
        self.hba = "\n".join(HBA_BEFORE) + "\n"        # the record's pg_hba.conf as the restore brings it: no line for pgdt_migrator or pgdt_engine

    def psql(self, cmd, data):
        sql = (data or b"").decode("utf-8")
        if sql in ("SHOW hba_file;", "SELECT pg_reload_conf();", d.dd.hba_rule_sql()):           # dev_database.admit_tcp_roles, in the copy
            assert container_of(cmd) == d.WH_DRILL and apply_pub.READ_ONLY_OPTIONS in cmd and "postgres" in cmd
        if sql == "SHOW hba_file;":
            return ok((HBA_PATH + "\n").encode())
        if sql == "SELECT pg_reload_conf();":
            self.order.append("reload")
            return ok(b"t\n")
        if sql == d.dd.hba_rule_sql():
            lines = self.hba.splitlines()
            good = all(line in lines and lines.index(line) < lines.index(d.dd.HBA_REJECT) for line in d.dd.TCP_ROLE_LINES)
            return ok(b"\n" if good else b"pg_hba.conf has no scram-sha-256 line for pgdt_migrator before the reject\n")
        if container_of(cmd) == d.WH_DRILL and apply_pub.READ_ONLY_OPTIONS not in cmd:          # the one writing session, in the copy only
            assert "-1" in cmd and cmd[:3] == ["docker", "exec", "-i"]
            self.order.append("handover" if sql == d.HANDOVER.read_text(encoding="utf-8") else "password" if "PASSWORD" in sql else sql)
            return ok()
        if sql == d.HISTORY_SQL:
            return ok("".join(f"{k}|{v:03d}\n" for k, v in self.history).encode())
        if sql == d.LEDGER_SQL:
            return ok("".join(f"version|{v}\n" for v in sorted(self.ledger)).encode())
        if sql == d.LEDGER_KIND_SQL:
            return ok(f"kind|{self.kind}\n".encode())
        if sql == d.OWNED_SQL:
            return ok(b"canonical|40\nmetadata|9\n")
        return super().psql(cmd, data)

    def __call__(self, cmd, input=None, env=None, **kw):
        cmd = list(cmd)
        if cmd[:2] == ["docker", "run"] and d.FLYWAY_IMAGE in cmd:
            self.calls.append((cmd, env))
            command = cmd[-1]
            self.order.append(command)
            self.flyway_env.append(env)
            if command == "baseline":
                self.history.append(("BASELINE", 72))
            elif command == "validate" and self.history and "-ignoreMigrationPatterns=*:pending" not in cmd:
                pending = [v for v in NEW if ("SQL", v) not in self.history]          # Flyway's validate: a pending file is an error by default
                if pending:
                    return ok(stderr="".join(f"ERROR: Validate failed: Migrations have failed validation\nDetected resolved migration not "
                                             f"applied to database: {v:03d}.\n" for v in pending).encode(), code=1)
            elif command == "migrate":
                new = self.applies if not [k for k, _ in self.history if k == "SQL"] else self.again
                self.history += [("SQL", v) for v in new]
                self.ledger |= {f"{v:03d}" for v in new}
            return ok(b"Flyway Community Edition " + d.FLYWAY_VERSION.encode() + b"\n")
        if cmd[:5] == ["docker", "exec", "-u", "postgres", d.WH_DRILL] and cmd[5:] == ["cat", HBA_PATH]:
            self.calls.append((cmd, env))
            return ok(self.hba.encode())
        if cmd[:6] == ["docker", "exec", "-i", "-u", "postgres", d.WH_DRILL] and cmd[6:] == ["sh", "-c", d.dd.HBA_WRITE, "sh", HBA_PATH]:
            self.calls.append((cmd, env))
            self.order.append("hba")
            self.hba = input.decode("utf-8")
            return ok()
        return super().__call__(cmd, input, env, **kw)


def handover_drill(monkeypatch, tmp_path, docker):
    monkeypatch.setattr(d, "FLYWAY_DIGEST", DIGEST)
    monkeypatch.setattr(d, "FLYWAY_IMAGE", f"flyway/flyway:{d.FLYWAY_VERSION}@sha256:{DIGEST}")
    monkeypatch.setattr(d.secrets, "token_urlsafe", lambda n: PASSWORD)
    return wh_drill(monkeypatch, tmp_path, docker, 500 * GIB, "--rehearse-handover")


def test_the_handover_rehearsal_is_refused_without_pgbackrest(monkeypatch):
    monkeypatch.setattr(d.subprocess, "run", lambda *a, **k: pytest.fail("nothing should run"))
    for argv in (["--rehearse-handover"], ["--keycloak", "prd", "--rehearse-handover"]):
        with pytest.raises(SystemExit) as e:
            d.main(argv)
        assert e.value.code == 2


def test_the_repository_pins_the_flyway_image_by_digest():
    # 2026-12-11: the pin shipped empty and #552's first rehearsal on ESI stopped at it; CI now refuses an unpinned image instead.
    assert d.flyway_pinned(), "FLYWAY_DIGEST must be the sha256 of flyway/flyway:<FLYWAY_VERSION>'s image index"
    assert d.FLYWAY_IMAGE.endswith("@sha256:" + d.FLYWAY_DIGEST)


def test_the_handover_rehearsal_refuses_an_unpinned_flyway_image_before_anything_runs(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(d, "FLYWAY_DIGEST", "")
    docker = HandoverDocker()
    assert wh_drill(monkeypatch, tmp_path, docker, 500 * GIB, "--rehearse-handover") == 1
    assert "is not the sha256 digest of flyway/flyway:" in capsys.readouterr().out and docker.calls == []


def test_the_handover_rehearsal_runs_its_steps_in_order_and_reports_the_versions_applied(monkeypatch, tmp_path, capsys):
    docker = HandoverDocker()
    assert handover_drill(monkeypatch, tmp_path, docker) == 0
    out = capsys.readouterr().out
    assert docker.order == ["handover", "hba", "reload", "password", "info", "baseline", "validate", "migrate", "info", "migrate"]
    calls = [c for c, _ in docker.calls]
    assert next(i for i, c in enumerate(calls) if "pg_ctl" in c) < next(i for i, c in enumerate(calls) if d.FLYWAY_IMAGE in c)
    assert calls[-1] == ["docker", "rm", "-f", "-v", d.WH_DRILL] and docker.containers == {}
    pg_ctl = next(c for c in calls if "pg_ctl" in c)
    assert "listen_addresses=127.0.0.1" in pg_ctl[pg_ctl.index("-o") + 1]
    versions = ", ".join(f"{v:03d}" for v in NEW)
    assert f"handover rehearsal: {versions} applied by Flyway on pgdt_wh_drill" in out and f"Flyway migrate: applied {versions}" in out
    assert "pgdt_migrator owns canonical 40, metadata 9" in out and "Flyway migrate a second time: nothing applied" in out
    assert out.splitlines()[-1].startswith("warehouse restore drill and handover rehearsal of pgdt-warehouse clean")
    assert re.search(r"\d+\. Flyway baseline at 072: \d+ s", out)


def test_the_rehearsal_runs_the_releases_sequence_with_the_releases_flags_after_the_baseline(monkeypatch, tmp_path, capsys):
    # #552's production run of 2026-12-11 stopped at the release's validate, which the rehearsal never ran: it now runs the release's
    # MIGRATE_STEPS after the baseline, each with db/flyway/migrate.py's release_flags, the flags host_tasks.py's `--release` adds.
    spec = importlib.util.spec_from_file_location("host_tasks_for_rehearsal", REPO / "governance" / "host_tasks.py")
    ht = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ht)
    assert all("--release" in ht.migrate_argv(s) for s in ht.MIGRATE_STEPS), "the release passes the flags the rehearsal uses"
    docker = HandoverDocker()
    assert handover_drill(monkeypatch, tmp_path, docker) == 0
    runs = [c for c, _ in docker.calls if c[:2] == ["docker", "run"] and d.FLYWAY_IMAGE in c]
    commands = [c[-1] for c in runs]
    after = commands[commands.index("baseline") + 1:]
    assert after[:len(ht.MIGRATE_STEPS)] == list(ht.MIGRATE_STEPS) == ["validate", "migrate", "info"]
    for argv in runs:
        assert argv[-1 - len(d.flyway_migrate.release_flags(argv[-1])):-1] == list(d.flyway_migrate.release_flags(argv[-1]))
    validate = runs[commands.index("validate")]
    assert [a for a in validate if a.startswith("-ignoreMigrationPatterns")] == ["-ignoreMigrationPatterns=*:pending"]
    assert not [a for c in runs if c[-1] != "validate" for a in c if "ignoreMigrationPatterns" in a]
    assert re.search(r"\d+\. Flyway validate with the release's flags \(-ignoreMigrationPatterns=\*:pending\): \d+ s", capsys.readouterr().out)


def test_the_rehearsal_fails_where_the_release_would_when_its_validate_does_not_admit_pending(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(d.flyway_migrate, "RELEASE_FLAGS", {})
    docker = HandoverDocker()
    assert handover_drill(monkeypatch, tmp_path, docker) == 1
    out = capsys.readouterr().out
    assert "Flyway validate (the release's, pending admitted) failed (exit 1)" in out and "Detected resolved migration not applied to database" in out
    assert "migrate" not in docker.order and docker.containers == {}


def test_the_rehearsal_admits_the_tcp_roles_in_pg_hba_with_productions_step_after_the_handover_and_before_flyway(monkeypatch, tmp_path, capsys):
    # #552's rehearsal of 2026-12-11: Flyway stopped at `pg_hba.conf rejects connection for host "127.0.0.1", user "pgdt_migrator"`, since the
    # restored data folder carries the record's pg_hba.conf. The drill runs production's own step (`archive_warehouse.py record admit-tcp-roles`).
    ran = []
    real = d.dd.admit_tcp_roles
    monkeypatch.setattr(d.dd, "admit_tcp_roles", lambda docker, container, log, sql: ran.append(container) or real(docker, container, log, sql))
    docker = HandoverDocker()
    assert handover_drill(monkeypatch, tmp_path, docker) == 0
    assert ran == [d.WH_DRILL]
    assert docker.order.index("handover") < docker.order.index("hba") < docker.order.index("reload") < docker.order.index("password")
    assert docker.order.index("reload") < docker.order.index("info"), "before Flyway's first command"
    assert docker.hba == "\n".join([*HBA_BEFORE[:2], *d.dd.TCP_ROLE_LINES[1:], HBA_BEFORE[2]]) + "\n"
    out = capsys.readouterr().out
    assert "pg_hba.conf admits pgdt_migrator and pgdt_engine over TCP" in out and "read back through pg_hba_file_rules in pgdt_wh_drill" in out
    assert d.dd.TCP_ROLE_LINES[1].split()[2] == d.flyway_migrate.MIGRATOR_ROLE, "the line names the role Flyway runs as"
    hba_calls = [c for c, _ in docker.calls if "cat" in c or d.dd.HBA_WRITE in c]
    assert len(hba_calls) == 2 and all(d.WH_DRILL in c and WH_LIVE not in c for c in hba_calls), "only the copy's pg_hba.conf is read or written"


def test_a_pg_hba_that_does_not_read_back_stops_the_rehearsal_before_flyway(monkeypatch, tmp_path, capsys):
    docker = HandoverDocker()
    docker.hba = "local all all trust\nhost all dbt_runner all scram-sha-256\n"        # no reject line: not the file record_hba.sh wrote
    assert handover_drill(monkeypatch, tmp_path, docker) == 1
    out = capsys.readouterr().out
    assert f"the TCP roles' pg_hba.conf lines failed on {d.WH_DRILL}" in out and "no line `host all all all reject`" in out
    assert "password" not in docker.order and "info" not in docker.order and docker.containers == {}


def test_flyway_joins_the_copys_network_namespace_and_publishes_no_port(monkeypatch, tmp_path):
    docker = HandoverDocker()
    assert handover_drill(monkeypatch, tmp_path, docker) == 0
    runs = [c for c, _ in docker.calls if c[:2] == ["docker", "run"] and d.FLYWAY_IMAGE in c]
    assert len(runs) == 6
    for argv in runs:
        assert argv[argv.index("--network") + 1] == "container:pgdt_wh_drill" and argv.count("--network") == 1
        assert not {"-p", "--publish", "-P", "--publish-all"} & set(argv) and not [a for a in argv if a.startswith("--publish")]
        assert f"-url=jdbc:postgresql://127.0.0.1:5432/{d.dd.DEFAULT_DB}" in argv and "-user=pgdt_migrator" in argv
        assert all(argv[i + 1].endswith(":ro") for i, a in enumerate(argv) if a == "--volume")
    live_writes = [c for c, _ in docker.calls if c[:2] == ["docker", "exec"] and WH_LIVE in c and "psql" in c and apply_pub.READ_ONLY_OPTIONS not in c]
    assert live_writes == [], "the running warehouse is only read"


def test_the_throwaway_password_is_in_no_argv_and_no_output(monkeypatch, tmp_path, capsys):
    docker = HandoverDocker()
    assert handover_drill(monkeypatch, tmp_path, docker) == 0
    assert PASSWORD not in capsys.readouterr().out
    assert not any(PASSWORD in " ".join(c) for c, _ in docker.calls)
    assert docker.flyway_env and all(env[d.FLYWAY_PASSWORD_ENV] == PASSWORD for env in docker.flyway_env)
    assert all(c[c.index(d.FLYWAY_PASSWORD_ENV) - 1] == "-e" for c, _ in docker.calls if d.FLYWAY_IMAGE in c)
    psql_env = [(c, env) for c, env in docker.calls if "psql" in c and d.FLYWAY_PASSWORD_ENV in c]   # the session that sets it reads it by name too
    assert len(psql_env) == 1 and container_of(psql_env[0][0]) == d.WH_DRILL and psql_env[0][1][d.FLYWAY_PASSWORD_ENV] == PASSWORD
    assert PASSWORD not in d.PASSWORD_SQL and f"\\getenv migrator_password {d.FLYWAY_PASSWORD_ENV}\n" in d.PASSWORD_SQL
    monkeypatch.setattr(d.subprocess, "run", lambda *a, **k: ok(stderr=b"ERROR: x\nLINE 1: ALTER ROLE pgdt_migrator PASSWORD 'pw-123'", code=3))
    with pytest.raises(SystemExit) as e:                      # a refused ALTER ROLE echoes its line: the password is blanked
        d.wh_write("ALTER ROLE pgdt_migrator PASSWORD 'pw-123';", "the password", secret="pw-123")
    assert "pw-123" not in e.value.code and "***" in e.value.code


@pytest.mark.parametrize("docker, expected", [
    (dict(applies=NEW[:-1]), "FAIL: Flyway migrate: applied"),
    (dict(again=[999]), "FAIL: Flyway migrate run a second time applied something"),
    (dict(kind="r"), "FAIL: metadata.schema_migrations after the rehearsal: relkind 'r'"),
])
def test_a_rehearsal_that_goes_wrong_fails_naming_its_step_and_removes_the_copy(monkeypatch, tmp_path, capsys, docker, expected):
    docker = HandoverDocker(**docker)
    assert handover_drill(monkeypatch, tmp_path, docker) == 1
    assert expected in capsys.readouterr().out
    assert docker.containers == {} and [c for c, _ in docker.calls][-1] == ["docker", "rm", "-f", "-v", d.WH_DRILL]


def test_a_copy_that_is_not_whole_is_not_rehearsed(monkeypatch, tmp_path, capsys):
    docker = HandoverDocker(copy=dict(WH_COPY, policies="13"))
    assert handover_drill(monkeypatch, tmp_path, docker) == 1
    assert "handover rehearsal: not run, the restore did not come back whole" in capsys.readouterr().out and docker.order == []


def test_the_flyway_image_is_the_version_the_hosts_install():
    text = (REPO / "orchestration" / "host" / "install_user_env.sh").read_text(encoding="utf-8")
    assert re.search(r"^FLYWAY_VERSION=(\S+)", text, re.M).group(1) == d.FLYWAY_VERSION
    assert d.FLYWAY_IMAGE.startswith(f"flyway/flyway:{d.FLYWAY_VERSION}@sha256:")


# ---- a small store's restic drill (--restic KIND, decision 0071) --------------------------------------------------------------------------------

RESTIC_IMAGE = "pgdt-postgis-h3:16-3.4-h3.4.2.2"
RESTIC_KEY = "the-backups-key-0123"


class FakeResticStore:
    """A db/restic_store.py Store: one recorded snapshot, and dump_into recording the consumer it was given."""

    repository = pathlib.Path("/home/pgdt-svc/pgdt/backups/restic")
    key = RESTIC_KEY

    def __init__(self, snaps, codes=(0, 0)):
        self.snaps, self.codes, self.consumers = snaps, codes, []

    def snapshots(self, kind):
        return self.snaps

    def dump_into(self, kind, consumer):
        self.consumers.append((kind, consumer))
        return self.codes[0], self.codes[1], "restic says no" if self.codes[0] else "", "pg_restore: error: bad" if self.codes[1] else ""


def _restic_drill(monkeypatch, rstore, restored, live):
    """restic_drill with Docker faked: the image of the running container, the drill copy started and removed by name, and the table counts given."""
    calls = []
    monkeypatch.setattr(d, "docker_answers", lambda: calls.append("docker version"))
    monkeypatch.setattr(d, "wh_run", lambda argv, timeout, what, env=None: calls.append(argv) or RESTIC_IMAGE + "\n")
    monkeypatch.setattr(d, "remove_drill", lambda name: calls.append(("remove", name)))
    monkeypatch.setattr(d, "start_drill", lambda name, image, settings: calls.append(("start", name, image, sorted(settings))))
    monkeypatch.setattr(d, "restic_tables", lambda container, spec: calls.append(("count", container)) or (restored if container == "pgdt_airflow_drill" else live))
    a = d.argparse.Namespace(restic="airflow", env_file=None)
    marks = []

    def step(label, since):
        marks.append(label)
        return time.monotonic()

    return d.restic_drill(a, step, store=rstore), calls, marks


def _snapshot(hours_ago):
    import restic_store
    return restic_store.Snapshot("b2b2b2b2", d.datetime.datetime.now(d.datetime.UTC) - d.datetime.timedelta(hours=hours_ago), 5_300_000)


def test_the_restic_drills_argv_restores_from_standard_input_in_its_own_copy_only():
    assert d.restic_restore_argv("airflow") == ["docker", "exec", "-i", "pgdt_airflow_drill", "pg_restore", "-U", "airflow", "-d", "airflow", "--exit-on-error"]
    assert "pgdt_airflow_drill" in d.DRILL_CONTAINERS and "pgdt_airflow_db" not in d.DRILL_CONTAINERS
    assert d.RESTIC_DRILLS["airflow"]["live"] == "pgdt_airflow_db"
    rstore = d.restic_store.Store(RESTIC_KEY, repository="/r", restic="/bin/restic")
    assert rstore.dump_argv("airflow") == ["/bin/restic", "--repo", "/r", "dump", "latest", "airflow.dump", "--tag", "airflow"]
    assert RESTIC_KEY not in " ".join(rstore.dump_argv("airflow"))


def test_a_clean_restic_drill_starts_its_copy_from_the_live_image_streams_the_dump_counts_both_sides_and_removes_only_its_copy(monkeypatch, capsys):
    rstore = FakeResticStore([_snapshot(3)])
    restored = {"public.dag": 12, "public.task_instance": 900}
    live = {"public.dag": 12, "public.task_instance": 950}
    rc, calls, marks = _restic_drill(monkeypatch, rstore, restored, live)
    out = capsys.readouterr().out
    assert rc == 0, out
    assert ["docker", "inspect", "--format", "{{.Config.Image}}", "pgdt_airflow_db"] in calls
    assert ("start", "pgdt_airflow_drill", RESTIC_IMAGE, ["POSTGRES_DB", "POSTGRES_PASSWORD", "POSTGRES_USER"]) in calls
    assert rstore.consumers == [("airflow", d.restic_restore_argv("airflow"))]
    assert calls.count(("remove", "pgdt_airflow_drill")) == 2 and not [c for c in calls if c[0] == "remove" and c[1] != "pgdt_airflow_drill"]
    assert ("count", "pgdt_airflow_drill") in calls and ("count", "pgdt_airflow_db") in calls
    assert "note: public.task_instance: 50 more rows in the running database" in out
    assert re.search(r"RTO: restore \d+ s, checks \d+ s, total \d+ s .*; RPO: 1\d\d\.\d min", out)
    assert out.rstrip().endswith("restic restore drill of airflow clean: 912 rows in 2 tables") and RESTIC_KEY not in out


@pytest.mark.parametrize("snaps, codes, restored, message", [
    ([], (0, 0), {"public.dag": 1}, "holds no snapshot of airflow"),
    ([None], (1, 0), {"public.dag": 1}, "restic dump of airflow failed (exit 1): restic says no"),
    ([None], (0, 1), {"public.dag": 1}, "pg_restore failed: pg_restore: error: bad"),
    ([None], (0, 0), {"public.dag": 2}, "public.dag: 2 rows restored but only 1 in the running database"),
    ([None], (0, 0), {}, "public.dag: not in the restored copy"),
])
def test_a_failed_restic_drill_says_why_and_still_removes_its_copy(monkeypatch, capsys, snaps, codes, restored, message):
    rstore = FakeResticStore([_snapshot(3) for _ in snaps], codes)
    try:
        rc, calls, _ = _restic_drill(monkeypatch, rstore, restored, {"public.dag": 1})
    except SystemExit as e:                                   # main() prints it as a FAIL line
        assert message in str(e.code)
        return
    out = capsys.readouterr().out
    assert rc == 1 and message in out and calls[-1] == ("remove", "pgdt_airflow_drill")


@pytest.mark.parametrize("argv", [["--restic", "airflow", "--pgbackrest", "s", "--container", "c"], ["--restic", "airflow", "--keycloak", "prd"],
                                  ["--restic", "airflow", "--archive", "x.7z"], ["--restic", "airflow", "--rehearse-pending"], ["--restic", "pub"]])
def test_the_restic_drill_goes_with_env_file_only(argv, capsys):
    with pytest.raises(SystemExit) as e:
        d.main(argv)
    assert e.value.code == 2


def test_the_rehearsals_statements_name_the_migrator_role_of_migrate_py():
    role = d.flyway_migrate.MIGRATOR_ROLE
    assert d.OWNED_SQL.count(f"'{role}'::regrole") == 3 and f"ALTER ROLE {role} PASSWORD " in d.PASSWORD_SQL


def test_error_first_keeps_the_error_line_when_the_echoed_statement_is_long():
    err = "psql:<stdin>:399: ERROR:  operator is not unique: text || \"char\"\nHINT:  add casts\nQUERY: " + "x" * 5000
    out = d.error_first(err)
    assert out.startswith("psql:<stdin>:399: ERROR:  operator is not unique") and "HINT:" in out and out.endswith("x" * 600)
    assert d.error_first("plain failure") == "plain failure"


FLYWAY_FAILURE = ("ERROR: Migration migrate_073_dbt_c36_inputs.sql failed\n" + "-" * 49 + "\nSQL State  : 3F000\nError Code : 0\n"
                  "Message    : ERROR: schema \"proprietary\" does not exist\n  Where: PL/pgSQL function inline_code_block line 72 at SQL statement\n"
                  "Location   : /flyway/sql/migrate_073_dbt_c36_inputs.sql (/flyway/sql/migrate_073_dbt_c36_inputs.sql)\nLine       : 84\n"
                  "Statement  : DO $$\n" + "  x\n" * 2000 + "END $$\n")


def test_error_first_keeps_flyways_message_sql_state_and_cause_when_the_statement_is_long():
    # 2026-12-11, #552: Flyway's migrate of 073 failed and the drill's tail showed only the end of the echoed DO block.
    out = d.error_first(FLYWAY_FAILURE + "Caused by: Migration migrate_073_dbt_c36_inputs.sql failed")
    head = out.split("\n...\n")[0].splitlines()
    assert "Message    : ERROR: schema \"proprietary\" does not exist" in head and "SQL State  : 3F000" in head
    assert "Caused by: Migration migrate_073_dbt_c36_inputs.sql failed" in head and "Line       : 84" in head
    assert head[0] == "ERROR: Migration migrate_073_dbt_c36_inputs.sql failed"


class FailingMigrateDocker(HandoverDocker):
    """HandoverDocker whose Flyway migrate fails as 073's did in #552's rehearsal: a progress line on stdout, the report on stderr."""

    def __call__(self, cmd, input=None, env=None, **kw):
        cmd = list(cmd)
        if cmd[:2] == ["docker", "run"] and d.FLYWAY_IMAGE in cmd and cmd[-1] == "migrate":
            self.calls.append((cmd, env))
            return ok(stdout=b"Flyway Community Edition " + d.FLYWAY_VERSION.encode() + b"\n", stderr=FLYWAY_FAILURE.encode(), code=1)
        return super().__call__(cmd, input, env, **kw)


def test_a_failed_flyway_command_stops_the_rehearsal_with_flyways_error_lines_first(monkeypatch, tmp_path, capsys):
    docker = FailingMigrateDocker()
    assert handover_drill(monkeypatch, tmp_path, docker) == 1
    out = capsys.readouterr().out
    assert "Flyway migrate failed (exit 1)" in out
    message = out.index("Message    : ERROR: schema \"proprietary\" does not exist")
    assert message < out.index("END $$") and out.index("SQL State  : 3F000") < out.index("END $$")   # before the tail of the echoed DO block
    assert docker.containers == {} and [c for c, _ in docker.calls][-1] == ["docker", "rm", "-f", "-v", d.WH_DRILL]


def test_the_handover_never_concatenates_a_char_column_uncast():
    # 2026-12-11: `text || d.defaclobjtype` (type \"char\") is ambiguous on PostgreSQL 16 and stopped #552's rehearsal.
    sql = (d.HANDOVER).read_text(encoding="utf-8")
    import re as _re
    assert not _re.search(r"\|\|\s*\w+\.defaclobjtype(?!::text)", sql)
    assert not _re.search(r"\w+\.defaclobjtype\s*\|\|", sql)
