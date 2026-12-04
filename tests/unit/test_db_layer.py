"""Contract C20's rule (governance/db_layer.py): planted files, and the repository as it is."""
import pathlib
import re
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "governance"))
import db_layer as d  # noqa: E402

RAW = ('import subprocess\n'
       'subprocess.run(["docker","exec","-i","pgdt-db","psql","-U","postgres","-c","SELECT 1"])\n')
VIA_DT_DB = ('from dt import db as _db\n'
             '# moved off a hand-built docker exec onto dt.db: a comment is not code\n'
             '_db.psql(["-c", "SELECT 1"])\n')


def plant(root, rel, src):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(src, encoding="utf-8")


def test_pipelines_is_scanned_as_well_as_dt():
    assert set(d.SCANNED) >= {"dt", "pipelines"}


def test_a_new_raw_call_in_pipelines_fails_the_ratchet(tmp_path):
    plant(tmp_path, "pipelines/new_job.py", RAW)
    callers, bad = d.scan(tmp_path)
    assert callers == ["pipelines/new_job.py"] and bad == []
    assert d.ratchet(callers, set()) == (["pipelines/new_job.py"], [])


def test_dt_is_still_scanned_and_only_dt_db_is_exempt(tmp_path):
    plant(tmp_path, "dt/ingest/x.py", RAW)
    plant(tmp_path, "dt/db/client.py", RAW)
    plant(tmp_path, "pipelines/db/y.py", RAW)          # a directory named db elsewhere is not the layer
    assert d.scan(tmp_path)[0] == ["dt/ingest/x.py", "pipelines/db/y.py"]


def test_a_comment_and_a_dt_db_call_are_not_raw_calls(tmp_path):
    plant(tmp_path, "pipelines/ok.py", VIA_DT_DB)
    assert d.scan(tmp_path) == ([], [])


def test_a_converted_file_must_leave_the_ledger(tmp_path):
    plant(tmp_path, "pipelines/ok.py", VIA_DT_DB)
    assert d.ratchet(d.scan(tmp_path)[0], {"pipelines/ok.py"}) == ([], ["pipelines/ok.py"])


def test_a_file_that_does_not_parse_is_reported_not_skipped(tmp_path):
    plant(tmp_path, "pipelines/broken.py", "def (:\n")
    assert d.scan(tmp_path) == ([], ["pipelines/broken.py"])


def test_an_absent_ledger_lists_nothing(tmp_path):
    assert d.read_ledger(tmp_path / "missing.txt") == set()


def test_the_repository_matches_its_ledger():
    # C20's state on this commit: every raw caller is listed, and every listed file is one.
    callers, bad = d.scan()
    assert bad == []
    assert d.ratchet(callers, d.read_ledger()) == ([], [])


# ---- the second rule: nobody spells the superuser by hand (decision 0023) ---------------------------------

SU_LIST = 'import subprocess\nsubprocess.run(["docker", "exec", "-i", "c", "psql", "-U", "postgres", "-d", "x"])\n'
SU_ONE_STRING = 'CMD = "docker exec -i c psql -U postgres -d x"\n'
SU_VIA_RESOLVER = ('from dt.db import client\n'
                   'import subprocess\n'
                   'subprocess.run(["docker", "exec", "-i", "c", "psql", "-U", client.user(), "-d", "x"])\n')
SU_ONLY_TALKED_ABOUT = ('"""Runs as the default role, not `-U postgres`."""\n'
                        'def f():\n'
                        '    """Never psql -U postgres here."""\n'
                        '    # psql -U postgres is what this used to say\n'
                        '    return 1\n')


def test_a_literal_superuser_in_a_list_or_one_string_is_flagged_anywhere_scanned(tmp_path):
    plant(tmp_path, "governance/new_check.py", SU_LIST)
    plant(tmp_path, "pipelines/e.py", SU_ONE_STRING)
    plant(tmp_path, "orchestration/o.py", SU_LIST)
    assert d.scan_superuser(tmp_path) == (["governance/new_check.py", "orchestration/o.py", "pipelines/e.py"], [])


def test_the_resolver_a_docstring_and_a_comment_are_not_a_literal_superuser(tmp_path):
    plant(tmp_path, "governance/ok.py", SU_VIA_RESOLVER)
    plant(tmp_path, "governance/talk.py", SU_ONLY_TALKED_ABOUT)
    assert d.scan_superuser(tmp_path) == ([], [])


def test_shell_powershell_and_yaml_are_read_as_text(tmp_path):
    plant(tmp_path, "db/run.ps1", "docker exec -i c psql -U postgres -d x\n")
    plant(tmp_path, ".github/workflows/w.yml", "run: docker exec c psql -U postgres -c 'select 1'\n")
    plant(tmp_path, "docker-compose.yml", "test: [CMD-SHELL, pg_isready -U postgres]\n")
    plant(tmp_path, "db/clean.sh", "docker exec -i c psql -U pgdt_platform\n")
    assert d.scan_superuser(tmp_path)[0] == [".github/workflows/w.yml", "db/run.ps1", "docker-compose.yml"]


def test_the_layer_tests_and_docs_are_not_scanned(tmp_path):
    plant(tmp_path, "dt/db/client.py", SU_LIST)
    plant(tmp_path, "tests/unit/t.py", SU_LIST)
    plant(tmp_path, "docs/x.md", "psql -U postgres\n")
    assert d.scan_superuser(tmp_path) == ([], [])


def test_a_file_that_does_not_parse_is_reported_by_the_superuser_scan_too(tmp_path):
    plant(tmp_path, "governance/broken.py", "def (:\n")
    assert d.scan_superuser(tmp_path) == ([], ["governance/broken.py"])


def test_a_new_superuser_literal_fails_the_ratchet_and_a_converted_one_must_leave_it(tmp_path):
    plant(tmp_path, "governance/new_check.py", SU_LIST)
    assert d.ratchet(d.scan_superuser(tmp_path)[0], set()) == (["governance/new_check.py"], [])
    plant(tmp_path, "governance/ok.py", SU_VIA_RESOLVER)
    assert d.ratchet(d.scan_superuser(tmp_path)[0], {"governance/new_check.py", "governance/ok.py"}) == \
        ([], ["governance/ok.py"])


# One planted file per spelling the Reviewer found slipping past the first version of the rule (Zetrach-Solution/power-grid-dt-history#187, 2026-10-08). Each is
# flagged, and each goes unseen when its own pattern is taken away: the test depends on the pattern, not on luck.
SPELLINGS = {
    "short flag glued":   ("governance/p.py", 'CMD = "docker exec c psql -Upostgres -d x"\n', "short flag"),
    "long flag":          ("governance/p.py", 'CMD = "docker exec c psql --username postgres -d x"\n', "long flag"),
    "environment string": ("governance/p.py", 'CMD = "PGUSER=postgres psql -d x"\n', "environment"),
    "environment shell":  ("db/p.sh", "export PGUSER=postgres\npsql -d x\n", "environment"),
    "environment yaml":   (".github/workflows/p.yml", "env:\n  PGUSER: postgres\n", "environment"),
    "uri":                ("governance/p.py", 'DSN = "postgresql://postgres@localhost:5432/lab_database"\n', "uri"),
    "uri with password":  ("governance/p.py", 'DSN = "postgres://postgres:secret@h/db"\n', "uri"),
    "conninfo string":    ("governance/p.py", 'DSN = "host=h port=5432 user=postgres dbname=x"\n', "key/value"),
}
SPELLINGS_AST = {
    "keyword argument":   'import psycopg\nc = psycopg.connect(host="h", user="postgres")\n',
    "username keyword":   'import x\nc = x.connect(username="postgres")\n',
    "dict entry":         'CFG = {"user": "postgres", "host": "h"}\n',
    "environment dict":   'import subprocess\nsubprocess.run(["psql"], env={"PGUSER": "postgres"})\n',
    "environ assignment": 'import os\nos.environ["PGUSER"] = "postgres"\n',
    "long flag as list":  'import subprocess\nsubprocess.run(["psql", "--username", "postgres"])\n',
}
NOT_THE_SUPERUSER = [
    "psql -U pgdt_platform -d x", "psql -U postgres_ro", "PGUSER=pgdt_platform", "POSTGRES_USER: postgres",
    "postgresql://pgdt_platform@h/db", "user=pgdt_platform", "the postgres user is not named here",
]


@pytest.mark.parametrize("name", sorted(SPELLINGS))
def test_each_other_spelling_of_the_superuser_is_flagged_and_needs_its_own_pattern(tmp_path, monkeypatch, name):
    rel, content, form = SPELLINGS[name]
    plant(tmp_path, rel, content)
    assert d.scan_superuser(tmp_path) == ([rel], []), name
    rest = "|".join(v for k, v in d._SU_FORMS.items() if k != form)
    monkeypatch.setattr(d, "_SU_TEXT", re.compile(rest))
    monkeypatch.setattr(d, "_SU_STR", re.compile(rest))
    assert d.scan_superuser(tmp_path) == ([], []), f"{name} was still seen without the '{form}' pattern"


@pytest.mark.parametrize("name", sorted(SPELLINGS_AST))
def test_a_keyword_dict_or_environ_that_sets_the_user_to_postgres_is_flagged_and_needs_the_tree_rule(tmp_path, monkeypatch, name):
    plant(tmp_path, "governance/p.py", SPELLINGS_AST[name])
    assert d.scan_superuser(tmp_path) == (["governance/p.py"], []), name
    if name == "long flag as list":                   # found by the list rule, not the keyword rule
        return
    monkeypatch.setattr(d, "_py_names_superuser_by_keyword", lambda n: False)
    assert d.scan_superuser(tmp_path) == ([], []), f"{name} was still seen without the keyword rule"


def test_the_long_flag_with_an_equals_sign_is_flagged_by_two_patterns(tmp_path):
    plant(tmp_path, "governance/p.py", 'CMD = "docker exec c psql --username=postgres -d x"\n')
    assert d.scan_superuser(tmp_path) == (["governance/p.py"], [])


def test_names_that_are_not_the_superuser_are_not_flagged(tmp_path):
    for i, text in enumerate(NOT_THE_SUPERUSER):
        plant(tmp_path, f"db/n{i}.sh", text + "\n")
        plant(tmp_path, f"governance/n{i}.py", f"X = {text!r}\n")
    plant(tmp_path, "governance/kw.py", 'import x\nx.connect(user="pgdt_platform", password="postgres")\n')
    assert d.scan_superuser(tmp_path) == ([], [])


@pytest.mark.parametrize("directory", d.SU_SCANNED)
@pytest.mark.parametrize("name,content", [("scratch.py", 'import os\nos.environ["PGUSER"] = "postgres"\n'),
                                          ("scratch.sh", "export PGUSER=postgres\n"),
                                          ("scratch.yml", "env:\n  PGUSER: postgres\n")])
def test_a_planted_pguser_is_flagged_under_every_scanned_directory(tmp_path, directory, name, content):
    """The net reaches the directories it claims to: a planted spelling in each one is found, in a nested folder too."""
    plant(tmp_path, f"{directory}/{name}", content)
    plant(tmp_path, f"{directory}/deep/er/{name}", content)
    got, bad = d.scan_superuser(tmp_path)
    assert bad == [] and got == sorted([f"{directory}/{name}", f"{directory}/deep/er/{name}"]), (directory, name, got)


def test_the_top_level_compose_file_is_in_the_net(tmp_path):
    plant(tmp_path, "docker-compose.yml", "environment:\n  PGUSER: postgres\n")
    assert d.scan_superuser(tmp_path) == (["docker-compose.yml"], [])


def test_the_real_repository_net_is_not_empty_in_any_scanned_directory():
    """0 new hits means something only if the rule looked: every scanned directory contributes files, and the
    repository's own known spellers (the ledger) are all found by the same net."""
    assert set(d.SU_SCANNED) == {"dt", "pipelines", "governance", "db", "orchestration", ".github"}   # the claim, written out
    root = d.ROOT
    files = d.su_files(root)
    assert len(files) > 100, len(files)
    for directory in d.SU_SCANNED:
        n = sum(1 for f in files if f.relative_to(root).parts[0] == directory)
        assert n > 0, f"{directory}/ contributes no file to the net"
    assert (root / "docker-compose.yml") in files
    found, _bad = d.scan_superuser()
    ledger = d.read_ledger(d.SU_LEDGER)
    assert len(found) >= 7 and set(found) == set(ledger), (len(found), len(ledger))        # a floor, not a count: it falls as files are converted


def test_the_repository_matches_its_superuser_baseline():
    spellers, bad = d.scan_superuser()
    assert bad == []
    assert d.ratchet(spellers, d.read_ledger(d.SU_LEDGER)) == ([], [])
    # the scripts of Zetrach-Solution/power-grid-dt-history#186 still in the tree (handover_check.py is now verify.py --handover) and the layer's own callers are off the list
    for gone in ("governance/check_contracts.py", "governance/golden.py", "governance/verify.py",
                 "governance/check_role_grants.py"):
        assert gone not in spellers
