"""The freeze of the Windows warehouse at T0 (db/e13_freeze.py, to-do E13), against a fake server: no Docker, no database.

The fake stands in for dt.db's client.text. It answers the state query from its own state and carries out the one transaction --apply
or --undo sends, which must begin READ WRITE (while frozen, a new session's default is read-only, and Postgres refuses ALTER DATABASE in
a read-only transaction). The frozen-baseline refusal and the lock are recorded, so the order of the guards is checked too."""
import datetime as dt
import json
import pathlib
import re
import sys

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "db"))
import archive_warehouse  # noqa: E402
import e13_freeze as f  # noqa: E402

from dt.db import client  # noqa: E402

DB = client.DEFAULT_DB
T0 = dt.datetime(2026, 12, 3, 9, 30, 0, tzinfo=dt.UTC)
FRESH = {"read_only": None, "login": True, "comment": None}


class Server:
    """The warehouse as far as the freeze sees it. `log` records ('guard', force), ('lock', tool), ('read',) and ('write', sql)."""

    def __init__(self, read_only=None, login=True, comment=None, overrides=(), others=2, database=DB):
        self.read_only, self.login, self.comment, self.overrides = read_only, login, comment, list(overrides)
        self.others, self.database, self.log = others, database, []

    def snapshot(self):
        return {"read_only": self.read_only, "login": self.login, "comment": self.comment}

    def text(self, sql, options=None, *, params=None):
        s = sql if isinstance(sql, str) else sql.as_string()
        if "json_build_object" in s:
            self.log.append(("read",))
            return json.dumps({"database": self.database, "read_only": self.read_only, "overrides": self.overrides,
                               "login": self.login, "comment": self.comment, "session": self.read_only or "off",
                               "others": self.others})
        self.log.append(("write", s))
        assert s.startswith("BEGIN READ WRITE; ") and s.endswith("; COMMIT;"), "one transaction that begins READ WRITE"
        ident = re.escape(f'"{DB}"')
        m = re.search(rf"ALTER DATABASE {ident} (RESET default_transaction_read_only|SET default_transaction_read_only = '(\w+)')", s)
        assert m, s
        self.read_only = None if m.group(1).startswith("RESET") else m.group(2)
        m = re.search(r'ALTER ROLE "dbt_runner" (NOLOGIN|LOGIN)', s)
        if m:
            self.login = m.group(1) == "LOGIN"
        m = re.search(rf"COMMENT ON DATABASE {ident} IS (NULL| ?(E?)'((?:[^']|'')*)');$", s[:-len(" COMMIT;")])   # psycopg writes ' E'...'' when there is a backslash
        assert m, s
        if m.group(1) == "NULL":
            self.comment = None
        else:
            text = m.group(3).replace("''", "'")
            self.comment = text.replace("\\\\", "\\") if m.group(2) else text
        return "BEGIN\nALTER DATABASE\nCOMMENT\nCOMMIT"

    def writes(self):
        return [e[1] for e in self.log if e[0] == "write"]


@pytest.fixture
def server(monkeypatch):
    def make(**kw):
        srv = Server(**kw)
        monkeypatch.setattr(client, "text", srv.text)

        def guard(target=None, force=False):
            srv.log.append(("guard", force))
            return False
        monkeypatch.setattr(client, "refuse_frozen_target", guard)
        monkeypatch.setattr(f._dblock, "acquire_for_process", lambda tool, **k: srv.log.append(("lock", tool)) or "token")
        monkeypatch.setenv(client.SUPERUSER_ENV, "1")
        return srv
    return make


def test_check_reports_and_writes_nothing_and_takes_no_lock(server, monkeypatch, capsys):
    srv = server()
    monkeypatch.delenv(client.SUPERUSER_ENV)
    assert f.main(["--check"]) == 0
    out = capsys.readouterr().out
    assert "not frozen" in out and "role dbt_runner: LOGIN" in out and "other client sessions on the database: 2" in out
    assert srv.log == [("guard", False), ("read",)], "a read: no write, no lock, the guard without force"


def test_apply_and_undo_refuse_without_the_superuser_opt_in_before_anything(server, monkeypatch):
    srv = server()
    monkeypatch.delenv(client.SUPERUSER_ENV)
    for mode in ("--apply", "--undo"):
        with pytest.raises(SystemExit, match=f"set {client.SUPERUSER_ENV}=1"):
            f.main([mode])
    assert srv.log == []


def test_apply_freezes_in_one_read_write_transaction_after_the_guard_and_the_lock(server, capsys):
    srv = server()
    assert f.main(["--apply"], now=T0) == 0
    assert srv.log[:3] == [("guard", True), ("lock", "e13_freeze"), ("read",)], "the frozen-baseline refusal with force, then the lock"
    assert len(srv.writes()) == 1 and srv.log[-1] == ("read",), "one transaction, then a new session reads it back"
    assert srv.read_only == "on" and srv.login is False
    assert srv.comment.startswith(f"E13 freeze: T0 2026-12-03T09:30:00+00:00; {f.REASON} before=")
    assert json.loads(srv.comment.split(" before=", 1)[1]) == FRESH
    out = capsys.readouterr().out
    assert "frozen at T0 2026-12-03T09:30:00+00:00" in out and "2 other session(s) still connected" in out
    assert f.main(["--check"]) == 0 and "frozen: T0 2026-12-03T09:30:00+00:00" in capsys.readouterr().out


def test_apply_is_idempotent(server, capsys):
    srv = server()
    assert f.main(["--apply"], now=T0) == 0
    frozen = srv.snapshot()
    assert f.main(["--apply"], now=T0 + dt.timedelta(hours=1)) == 0
    assert "already frozen (T0 2026-12-03T09:30:00+00:00); nothing was written" in capsys.readouterr().out
    assert len(srv.writes()) == 1 and srv.snapshot() == frozen


@pytest.mark.parametrize("before", [
    FRESH,
    {"read_only": "off", "login": False, "comment": "it's the \"warehouse\" before=x; \\ and a quote"},
    {"read_only": None, "login": None, "comment": "dbt_runner absent"},
])
def test_undo_puts_back_exactly_what_was_there(server, before, capsys):
    srv = server(**before)
    assert f.main(["--apply"], now=T0) == 0
    assert srv.read_only == "on" and srv.login is (None if before["login"] is None else False)
    assert f.main(["--undo"]) == 0
    assert srv.snapshot() == before
    assert len(srv.writes()) == 2 and "undone: the freeze of T0 2026-12-03T09:30:00+00:00 is reversed" in capsys.readouterr().out
    if before["login"] is None:
        assert not [w for w in srv.writes() if "ALTER ROLE" in w], "an absent role is left alone"
    assert f.main(["--undo"]) == 0 and "not frozen; nothing was written" in capsys.readouterr().out
    assert len(srv.writes()) == 2


def test_the_undo_transaction_begins_read_write_because_the_default_is_read_only(server):
    srv = server()
    f.main(["--apply"], now=T0)
    f.main(["--undo"])
    undo = srv.writes()[1]
    assert undo.startswith("BEGIN READ WRITE; ") and f'ALTER DATABASE "{DB}" RESET default_transaction_read_only' in undo
    assert 'ALTER ROLE "dbt_runner" LOGIN' in undo and undo.endswith(f'COMMENT ON DATABASE "{DB}" IS NULL; COMMIT;')


def test_a_freeze_this_program_did_not_make_is_not_undone_by_guess(server):
    srv = server(read_only="on", login=False)
    with pytest.raises(SystemExit, match="no freeze comment of this program"):
        f.main(["--undo"])
    assert srv.writes() == []
    assert f.main(["--check"]) == 1, "partly frozen"


def test_a_freeze_comment_whose_parts_no_longer_hold_is_refused_by_apply_and_undone_by_undo(server):
    srv = server()
    f.main(["--apply"], now=T0)
    srv.login = True                                                    # someone let dbt_runner in again by hand
    with pytest.raises(SystemExit, match="the role dbt_runner can log in: run --undo first"):
        f.main(["--apply"], now=T0)
    assert f.main(["--check"]) == 1
    assert f.main(["--undo"]) == 0 and srv.snapshot() == FRESH


def test_a_role_with_its_own_setting_of_off_is_named_and_nothing_is_written(server):
    srv = server(overrides=[{"role": "pgdt_platform", "value": "off", "all_databases": False}])
    with pytest.raises(SystemExit, match=r"would not bind role pgdt_platform \(default_transaction_read_only = off"):
        f.main(["--apply"], now=T0)
    assert srv.writes() == []


def test_another_database_is_refused(server):
    srv = server(database="postgres")
    with pytest.raises(SystemExit, match="not the warehouse's"):
        f.main(["--apply"], now=T0)
    assert srv.writes() == []


def test_the_frozen_baseline_is_refused_before_the_lock(server, monkeypatch):
    srv = server()

    def refuse(target=None, force=False):
        srv.log.append(("guard", force))
        sys.exit("[FATAL] It is the frozen Paper A baseline")
    monkeypatch.setattr(client, "refuse_frozen_target", refuse)
    for mode in ("--apply", "--undo", "--check"):
        with pytest.raises(SystemExit, match="frozen Paper A baseline"):
            f.main([mode])
    assert srv.log == [("guard", True), ("guard", True), ("guard", False)]
    monkeypatch.setattr(client, "refuse_frozen_target", lambda target=None, force=False: True)   # an allowed frozen read
    with pytest.raises(SystemExit, match="not the warehouse"):
        f.main(["--check"])


def test_a_freeze_that_does_not_take_is_a_failure(server, monkeypatch):
    srv = server()
    real = srv.text

    def ignoring(sql, options=None, *, params=None):                    # the transaction "commits" but nothing changes
        before = srv.snapshot()
        out = real(sql, options, params=params)
        if "BEGIN" in (sql if isinstance(sql, str) else sql.as_string()):
            srv.read_only, srv.login, srv.comment = before["read_only"], before["login"], before["comment"]
        return out
    monkeypatch.setattr(client, "text", ignoring)
    with pytest.raises(SystemExit, match="the freeze did not take"):
        f.main(["--apply"], now=T0)


def test_the_backups_entry_point_hands_freeze_to_it(monkeypatch):
    seen = []
    monkeypatch.setattr(f, "main", lambda argv: seen.append(argv) or 0)
    assert archive_warehouse.main(["freeze", "--check"]) == 0 and seen == [["--check"]]


def test_the_rollback_file_reverses_the_freeze_of_the_state_before_t0():
    text = (REPO / "db" / "rollback" / "e13_freeze_before.sql").read_text(encoding="utf-8")
    body = "\n".join(line for line in text.splitlines() if not line.startswith("--"))
    assert body.strip().startswith("BEGIN READ WRITE;") and body.strip().endswith("COMMIT;")
    assert "ALTER DATABASE %I RESET default_transaction_read_only" in body and "COMMENT ON DATABASE %I IS NULL" in body
    assert "ALTER ROLE dbt_runner LOGIN;" in body and DB not in body, "the database by current_database(), never by name"
