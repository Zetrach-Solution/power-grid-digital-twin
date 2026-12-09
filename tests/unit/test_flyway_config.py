"""Flyway's configuration for the warehouse and pgdt_pub (decision 0064, slice 2), the entry point db/flyway/migrate.py, and the rule every
migration above the baseline must keep so that Flyway can run it. Flyway is never run here and no database is touched."""

import importlib.util
import os
import pathlib
import re
import sys
import tomllib

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from dt.db import client  # noqa: E402

FLYWAY = REPO / "db" / "flyway"
_spec = importlib.util.spec_from_file_location("flyway_migrate", FLYWAY / "migrate.py")
migrate = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(migrate)


def _config(name):
    return tomllib.loads((FLYWAY / f"{name}.toml").read_text(encoding="utf-8"))["flyway"]


# ---- the configuration ----------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("name, prefix, baseline", [("warehouse", "migrate_", "073"), ("pub", "migrate_pub_", "011")])
def test_the_configuration_states_the_facts_of_the_tree(name, prefix, baseline):
    c = _config(name)
    assert c["sqlMigrationPrefix"] == prefix and c["sqlMigrationSeparator"] == "_" and c["sqlMigrationSuffixes"] == [".sql"]
    assert c["baselineVersion"] == baseline and c["baselineOnMigrate"] is False and c["outOfOrder"] is False
    assert c["cleanDisabled"] is True and c["createSchemas"] is False and c["validateMigrationNaming"] is True
    assert c["defaultSchema"] == "metadata" and c["table"] == "flyway_schema_history"


@pytest.mark.parametrize("name", ["warehouse", "pub"])
def test_the_configuration_holds_no_url_user_or_secret_and_no_location(name):
    text = (FLYWAY / f"{name}.toml").read_text(encoding="utf-8")
    keys = set(re.findall(r"^\s*(\w+)\s*=", text, re.M))
    assert not keys & {"url", "user", "password", "locations", "environments"}
    assert "jdbc:" not in text and "[environments" not in text


def test_the_baselines_are_the_ledgers_last_applied_versions():
    pub = sorted((REPO / "db" / "pub").glob("migrate_pub_*.sql"))
    assert migrate.baseline_of(FLYWAY / "pub.toml") == int(pub[-1].stem.split("_")[2])
    assert migrate.baseline_of(FLYWAY / "warehouse.toml") == 73


def test_the_location_holds_only_files_above_the_baseline_and_no_other_folder():
    warehouse = migrate.files_above_baseline("warehouse")
    pub = migrate.files_above_baseline("pub")
    assert warehouse and all(p.parent == REPO / "db" and p.name.startswith("migrate_0") and not p.name.startswith("migrate_pub_") for p in warehouse)
    assert all(int(p.name.split("_")[1]) > 73 for p in warehouse)
    assert all(p.parent == REPO / "db" / "pub" for p in pub) and all(int(p.name.split("_")[2]) > 11 for p in pub)


def test_staging_copies_the_files_and_the_script_configuration_beside_them(tmp_path, monkeypatch):
    src = tmp_path / "db"
    src.mkdir()
    (src / "migrate_073_old.sql").write_text("SELECT 1;", encoding="utf-8")
    (src / "migrate_074_new.sql").write_text("SELECT 2;", encoding="utf-8")
    (src / "migrate_075_idx.sql").write_text("SELECT 3;", encoding="utf-8")
    (src / "migrate_075_idx.sql.conf").write_text("executeInTransaction=false\n", encoding="utf-8")
    (src / "migrate_pub_099_x.sql").write_text("SELECT 4;", encoding="utf-8")
    (src / "rollback").mkdir()
    (src / "rollback" / "migrate_099_x.sql").write_text("SELECT 5;", encoding="utf-8")
    monkeypatch.setitem(migrate.TARGETS["warehouse"], "folder", src)
    out = tmp_path / "out"
    out.mkdir()
    migrate.stage("warehouse", out)
    assert sorted(p.name for p in out.iterdir()) == ["migrate_074_new.sql", "migrate_075_idx.sql", "migrate_075_idx.sql.conf"]


def test_the_entry_point_names_the_settings_and_the_frozen_refusal_is_dt_dbs(monkeypatch):
    assert migrate.TARGETS["warehouse"]["setting"] == "PGDT_MIGRATOR_DSN_FILE"
    assert migrate.TARGETS["pub"]["setting"] == "PGDT_PUB_MIGRATOR_DSN_FILE"
    src = (FLYWAY / "migrate.py").read_text(encoding="utf-8")
    assert "client.refuse_frozen_target(" in src and "FROZEN_SYSTEM_IDENTIFIERS" not in src and "7667772793168588838" not in src
    assert migrate.WAREHOUSE_SYSTEM_IDENTIFIER == "7715257019992313899" not in client.FROZEN_SYSTEM_IDENTIFIERS
    template = (REPO / "conf" / "deploy" / "host.env.template").read_text(encoding="utf-8")
    assert re.search(r"^PGDT_MIGRATOR_DSN_FILE=", template, re.M) and re.search(r"^PGDT_PUB_MIGRATOR_DSN_FILE=", template, re.M)


@pytest.mark.parametrize("target", ["warehouse", "pub"])
def test_without_the_dsn_file_setting_it_stops_before_flyway_and_names_it(target, monkeypatch):
    setting = migrate.TARGETS[target]["setting"]
    monkeypatch.delenv(setting, raising=False)
    monkeypatch.setattr(migrate.subprocess, "run", lambda *a, **k: pytest.fail("Flyway was started"))
    with pytest.raises(SystemExit) as e:
        migrate.main(["--target", target, "info"])
    assert f"{setting} is not set" in str(e.value)


def test_flyway_runs_without_a_shell_and_with_no_secret():
    argv = migrate.flyway_argv("pub", "info", pathlib.Path("/tmp/x"), "jdbc:postgresql://h:5432/pgdt_pub", "pgdt_migrator")
    assert argv[0] == "flyway" and argv[-1] == "info" and not any("password" in a.lower() for a in argv)
    assert any(a.startswith("-configFiles=") and a.endswith("pub.toml") for a in argv) and "-locations=filesystem:/tmp/x" in argv


def test_a_pub_dsn_for_another_database_is_refused(monkeypatch, tmp_path):
    f = tmp_path / "dsn"
    f.write_text("host=h port=5432 dbname=some_database user=pgdt_migrator\n", encoding="utf-8")
    monkeypatch.setenv("PGDT_PUB_MIGRATOR_DSN_FILE", str(f))
    with pytest.raises(SystemExit) as e:
        migrate.connection("pub")
    assert "pgdt_pub" in str(e.value)


@pytest.mark.parametrize(
    "dsn, word",
    [
        ("dbname=x user=pgdt_migrator", "explicit host and port"),
        ("host=h dbname=x user=pgdt_migrator", "explicit host and port"),
        ("port=5432 dbname=x user=pgdt_migrator", "explicit host and port"),
        ("host=/var/run/postgresql port=5432 dbname=x user=pgdt_migrator", "one TCP host"),
        ("host=a,b port=5432 dbname=x user=pgdt_migrator", "one TCP host"),
        ("host=h port=5432 user=pgdt_migrator", "no dbname"),
    ],
)
def test_a_dsn_that_leaves_the_server_to_a_fallback_is_refused_before_any_connection(monkeypatch, tmp_path, dsn, word):
    f = tmp_path / "dsn"
    f.write_text(dsn + "\n", encoding="utf-8")
    monkeypatch.setenv("PGDT_MIGRATOR_DSN_FILE", str(f))
    monkeypatch.setattr(client, "_server_identity", lambda *a, **k: pytest.fail("a server was contacted"))
    monkeypatch.setattr(client, "refuse_frozen_target", lambda **k: pytest.fail("a server was contacted"))
    with pytest.raises(SystemExit) as e:
        migrate.connection("warehouse")
    assert word in str(e.value)


def test_the_wrong_server_and_the_frozen_baseline_are_refused(monkeypatch, tmp_path):
    f = tmp_path / "dsn"
    f.write_text("host=h port=5432 dbname=some_database user=pgdt_migrator\n", encoding="utf-8")
    monkeypatch.setenv("PGDT_MIGRATOR_DSN_FILE", str(f))
    monkeypatch.setattr(client, "_identity_cache", {})
    monkeypatch.setattr(client, "_server_identity", lambda target=None, role=None: "1")
    with pytest.raises(SystemExit) as e:
        migrate.connection("warehouse")
    assert "not the warehouse of record" in str(e.value)
    monkeypatch.setattr(client, "_identity_cache", {})
    monkeypatch.setattr(client, "_server_identity", lambda target=None, role=None: next(iter(client.FROZEN_SYSTEM_IDENTIFIERS)))
    with pytest.raises(SystemExit) as e:
        migrate.connection("warehouse")
    assert "frozen" in str(e.value)
    monkeypatch.setattr(client, "_identity_cache", {})
    monkeypatch.setattr(client, "_server_identity", lambda target=None, role=None: migrate.WAREHOUSE_SYSTEM_IDENTIFIER)
    url, user = migrate.connection("warehouse")
    assert url == "jdbc:postgresql://h:5432/some_database" and user == "pgdt_migrator"


def test_the_identity_is_read_from_the_dsn_even_when_a_container_is_named(monkeypatch, tmp_path):
    f = tmp_path / "dsn"
    f.write_text("host=h port=5432 dbname=some_database user=pgdt_migrator\n", encoding="utf-8")
    monkeypatch.setenv("PGDT_MIGRATOR_DSN_FILE", str(f))
    monkeypatch.setenv("DT_DB_CONTAINER", "some-other-container")
    monkeypatch.setenv("DT_DB_ROLE", "pgdt_platform")
    monkeypatch.setattr(client, "_identity_cache", {})
    seen = []

    def driver(sql, **kw):
        seen.append((client.dsn(), os.environ.get("DT_DB_CONTAINER")))
        return 0, migrate.WAREHOUSE_SYSTEM_IDENTIFIER.encode(), b""

    def no_docker(*a, **kw):
        raise AssertionError("the identity was read through docker exec, from a container, not from the DSN")

    monkeypatch.setattr(client, "_driver_run", driver)
    monkeypatch.setattr(client.subprocess, "run", no_docker)
    migrate.connection("warehouse")
    assert seen and all(d == "host=h port=5432 dbname=some_database user=pgdt_migrator" and c is None for d, c in seen)
    # the process's own environment is restored afterwards
    assert os.environ["DT_DB_CONTAINER"] == "some-other-container" and os.environ["DT_DB_ROLE"] == "pgdt_platform"
    assert "DT_DSN" not in os.environ or os.environ["DT_DSN"] != seen[0][0]


# ---- the rule for every migration above the baseline ---------------------------------------------------------------------------------

_DOLLAR = re.compile(r"(\$\w*\$).*?\1", re.S)
_BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.S)
_LINE_COMMENT = re.compile(r"--[^\n]*")
_STRING = re.compile(r"'(?:[^']|'')*'")
_META = re.compile(r"^[ \t]*\\", re.M)
_SUPERUSER = re.compile(r"\bFOR\s+ROLE\s+postgres\b|\bALTER\s+SYSTEM\b|\bCREATE\s+ROLE\b[^;]*\bSUPERUSER\b|\bBYPASSRLS\b", re.I)
_TXN = re.compile(r"^[ \t]*(BEGIN|START\s+TRANSACTION|COMMIT|ROLLBACK|END)[ \t]*(;|TRANSACTION\b|WORK\b|ISOLATION\b|READ\b|AND\b|$)", re.I | re.M)
_CONCURRENTLY = re.compile(r"\bCONCURRENTLY\b", re.I)


def code_of(sql: str) -> str:
    """The SQL with its comments, string literals and dollar-quoted bodies (a DO block's BEGIN ... END is not transaction control) blanked."""
    sql = _BLOCK_COMMENT.sub(" ", sql)
    sql = _LINE_COMMENT.sub("", sql)
    sql = _DOLLAR.sub("$$ $$", sql)
    return _STRING.sub("''", sql)


def problems(path: pathlib.Path) -> list[str]:
    raw = path.read_text(encoding="utf-8")
    code = code_of(raw)
    out = []
    if _META.search(code_of_lines(raw)):
        out.append("a psql meta-command")
    if _SUPERUSER.search(code):
        out.append("a statement that needs a superuser")
    if _TXN.search(code):
        out.append("transaction control")
    if _CONCURRENTLY.search(code) and not path.with_name(path.name + ".conf").is_file():
        out.append("CONCURRENTLY without a script configuration file beside it")
    return out


def code_of_lines(sql: str) -> str:
    """The SQL with its block comments and dollar-quoted bodies blanked, line structure kept (a meta-command is a line that starts with a backslash)."""
    sql = _BLOCK_COMMENT.sub(lambda m: "\n" * m.group(0).count("\n"), sql)
    return _DOLLAR.sub(lambda m: "\n" * m.group(0).count("\n"), sql)


def test_every_migration_above_a_baseline_can_run_under_flyway():
    files = migrate.files_above_baseline("warehouse") + migrate.files_above_baseline("pub")
    bad = {p.name: problems(p) for p in files if problems(p)}
    assert not bad, bad


@pytest.mark.parametrize("sql, expected", [
    ("SELECT 1;\n", []),
    ("\\set ON_ERROR_STOP on\nSELECT 1;\n", ["a psql meta-command"]),
    ("-- \\set in a comment\nSELECT 1;\n", []),
    ("ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA a GRANT SELECT ON TABLES TO b;\n", ["a statement that needs a superuser"]),
    ("ALTER SYSTEM SET work_mem = '1MB';\n", ["a statement that needs a superuser"]),
    ("CREATE ROLE x LOGIN SUPERUSER;\n", ["a statement that needs a superuser"]),
    ("ALTER ROLE x BYPASSRLS;\n", ["a statement that needs a superuser"]),
    ("-- no BYPASSRLS here\nSELECT 1;\n", []),
    ("BEGIN;\nSELECT 1;\nCOMMIT;\n", ["transaction control"]),
    ("DO $$\nBEGIN\n  PERFORM 1;\nEND $$;\n", []),
    ("CREATE INDEX CONCURRENTLY i ON t (a);\n", ["CONCURRENTLY without a script configuration file beside it"]),
])
def test_the_rule_sees_what_flyway_cannot_run(tmp_path, sql, expected):
    f = tmp_path / "migrate_900_x.sql"
    f.write_text(sql, encoding="utf-8")
    assert problems(f) == expected


def test_a_concurrent_statement_with_its_script_configuration_file_passes(tmp_path):
    f = tmp_path / "migrate_900_x.sql"
    f.write_text("CREATE INDEX CONCURRENTLY i ON t (a);\n", encoding="utf-8")
    (tmp_path / "migrate_900_x.sql.conf").write_text("executeInTransaction=false\n", encoding="utf-8")
    assert problems(f) == []
