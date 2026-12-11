"""The database layer's pygrep hooks in .pre-commit-config.yaml (#869; they replaced contract C20 and governance/db_layer.py).

Each hook is judged the way pre-commit's pygrep runs it: `files` and `exclude` searched in the repository-relative path, `types: [python]`
as the .py suffix, and the entry compiled as bytes (with re.MULTILINE | re.DOTALL under --multiline) and searched in the file's bytes. Planted
lines, no subprocess.
"""
import pathlib
import re

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
HOOKS = {h["id"]: h for r in yaml.safe_load((ROOT / ".pre-commit-config.yaml").read_text(encoding="utf-8"))["repos"] for h in r["hooks"]}
DOCKER, SUPERUSER = HOOKS["db-layer-docker"], HOOKS["no-superuser-literal"]


def pattern(hook, entry=None):
    flags = re.MULTILINE | re.DOTALL if "--multiline" in hook.get("args", []) else 0
    return re.compile((hook["entry"] if entry is None else entry).encode(), flags)


def reads(hook, path):
    if "python" in hook.get("types", []) and not path.endswith(".py"):
        return False
    return bool(re.search(hook.get("files", ""), path)) and not re.search(hook.get("exclude", "^$"), path)


def flags(hook, path, text, entry=None):
    return reads(hook, path) and pattern(hook, entry).search(text.encode()) is not None


def test_both_hooks_are_pygrep_on_files_in_every_stage():
    """No `stages`: every stage, the gate's manual one included. No always_run and no pass_filenames: on a pull request the gate's
    --from-ref/--to-ref hands them the changed files only (pre-commit's standard behaviour), and --all-files every file."""
    for h in (DOCKER, SUPERUSER):
        assert h["language"] == "pygrep" and "stages" not in h and "always_run" not in h and "pass_filenames" not in h, h["id"]


# ---- the docker rule: in dt/ and pipelines/, only dt/db builds a docker command line ------------------------------------------------

RAW = 'import subprocess\nsubprocess.run(["docker", "exec", "-i", "pgdt-db", "psql", "-c", "SELECT 1"])\n'
VIA_DT_DB = 'from dt import db as _db\n_db.psql(["-c", "SELECT 1"])\n'


@pytest.mark.parametrize("path", ["dt/ingest/x.py", "pipelines/new_job.py", "pipelines/db/y.py", "dt/validate/coverage_reconcile.py"])
def test_a_docker_command_line_in_dt_or_pipelines_is_flagged(path):
    assert flags(DOCKER, path, RAW), path                       # pipelines/db is not the layer: only dt/db is exempt


@pytest.mark.parametrize("path", ["dt/db/client.py", "dt/db/psql.py", "governance/x.py", "tests/unit/t.py", "dt/ingest/run.sh"])
def test_the_layer_and_files_outside_the_rule_are_not_read(path):
    assert not reads(DOCKER, path), path


def test_a_dt_db_call_is_clean_and_a_comment_is_read_too():
    assert not flags(DOCKER, "dt/ingest/x.py", VIA_DT_DB)
    assert flags(DOCKER, "dt/ingest/x.py", VIA_DT_DB + "# moved off docker exec\n")     # pygrep reads prose: reword it, never the pattern
    assert flags(DOCKER, "dt/ingest/x.py", 'BIN = shutil.which("docker_cli")\n')            # a substring, as the syntax-tree rule read it


# ---- the superuser rule: nobody spells the postgres superuser as the connecting user (decision 0023) --------------------------------

ALTERNATIVES = [a.strip() for a in SUPERUSER["entry"].removeprefix("(?x)").split(" | ")]
SHORT, LONG, PGUSER, URI, KEY, ENVIRON = range(6)
# One planted spelling per form: each is flagged, and each goes unseen when its own alternative is taken away (the test depends on the pattern).
SPELLINGS = {
    "short flag spaced":    ("governance/p.py", 'CMD = "docker exec -i c psql -U postgres -d x"\n', SHORT),
    "short flag glued":     ("governance/p.py", 'CMD = "docker exec c psql -Upostgres -d x"\n', SHORT),
    "short flag as list":   ("dt/ingest/p.py", 'subprocess.run(["docker", "exec", "-i", c, "psql", "-U", "postgres", "-d", "x"])\n', SHORT),
    "list over lines":      ("pipelines/p.py", 'subprocess.run([\n    "psql",\n    "-U",\n    "postgres",\n])\n', SHORT),
    "short flag in shell":  ("db/run.ps1", "docker exec -i c psql -U postgres -d x\n", SHORT),
    "short flag in a job":  (".github/workflows/w.yml", "run: docker exec c psql -U postgres -c 'select 1'\n", SHORT),
    "long flag":            ("governance/p.py", 'CMD = "docker exec c psql --username postgres -d x"\n', LONG),
    "long flag as list":    ("governance/p.py", 'subprocess.run(["psql", "--username", "postgres"])\n', LONG),
    "environment string":   ("governance/p.py", 'CMD = "PGUSER=postgres psql -d x"\n', PGUSER),
    "environment shell":    ("db/p.sh", "export PGUSER=postgres\npsql -d x\n", PGUSER),
    "environment yaml":     ("orchestration/p.yml", "env:\n  PGUSER: postgres\n", PGUSER),
    "environment dict":     ("governance/p.py", 'subprocess.run(["psql"], env={"PGUSER": "postgres"})\n', PGUSER),
    "uri":                  ("governance/p.py", 'DSN = "postgresql://postgres@localhost:5432/lab_database"\n', URI),
    "uri with password":    ("governance/p.py", 'DSN = "postgres://postgres:secret@h/db"\n', URI),
    "conninfo string":      ("governance/p.py", 'DSN = "host=h port=5432 user=postgres dbname=x"\n', KEY),
    "keyword argument":     ("governance/p.py", 'c = psycopg.connect(host="h", user="postgres")\n', KEY),
    "username keyword":     ("governance/p.py", 'c = x.connect(username="postgres")\n', KEY),
    "dict entry":           ("governance/p.py", 'CFG = {"user": "postgres", "host": "h"}\n', KEY),
    "environ assignment":   ("governance/p.py", 'os.environ["PGUSER"] = "postgres"\n', ENVIRON),
}
NOT_THE_SUPERUSER = [
    "psql -U pgdt_platform -d x", "psql -U postgres_ro", "PGUSER=pgdt_platform", "POSTGRES_USER: postgres",
    "postgresql://pgdt_platform@h/db", "user=pgdt_platform", "the postgres user is not named here",
    'x.connect(user="pgdt_platform", password="postgres")', 'db_user = "postgres"', 'psql -U "$(client_user)" -d x',
]


def test_the_entry_has_one_alternative_per_form():
    assert len(ALTERNATIVES) == 6 and all(ALTERNATIVES), ALTERNATIVES


@pytest.mark.parametrize("name", sorted(SPELLINGS))
def test_each_spelling_of_the_superuser_is_flagged_and_needs_its_own_alternative(name):
    path, text, own = SPELLINGS[name]
    assert flags(SUPERUSER, path, text), name
    rest = "(?x)" + " | ".join(a for i, a in enumerate(ALTERNATIVES) if i != own)
    assert not flags(SUPERUSER, path, text, entry=rest), f"{name} was still seen without its own alternative"


@pytest.mark.parametrize("text", NOT_THE_SUPERUSER)
def test_names_that_are_not_the_superuser_are_not_flagged(text):
    assert not flags(SUPERUSER, "db/n.sh", text + "\n") and not flags(SUPERUSER, "governance/n.py", f"X = {text!r}\n"), text


@pytest.mark.parametrize("directory", ["dt", "pipelines", "governance", "db", "orchestration", ".github"])
@pytest.mark.parametrize("name", ["scratch.py", "scratch.sh", "scratch.yml", "scratch.ps1", "scratch.json"])
def test_every_scanned_directory_is_read_nested_too(directory, name):
    assert reads(SUPERUSER, f"{directory}/{name}") and reads(SUPERUSER, f"{directory}/deep/er/{name}"), (directory, name)


@pytest.mark.parametrize("path", ["dt/db/client.py", "tests/unit/t.py", "docs/x.md", "governance/notes.md", "web/src/a.ts"])
def test_the_layer_tests_docs_and_other_types_are_not_read(path):
    assert not reads(SUPERUSER, path), path


SUPERUSER_BY_NATURE = {"db/tuning.py", "docker-compose.yml", "governance/safe_start_docker.ps1", "db/rehearsal/lib.sh",
                       "db/rehearsal/restore_rehearsal.sh"}


def test_the_exclude_list_holds_only_the_files_that_are_superuser_by_nature():
    """The exclude list only shrinks: a file may leave it, never join it (an added path would let code through unread)."""
    listed = {a.removesuffix("$").replace("\\.", ".") for a in SUPERUSER["exclude"].removeprefix("^(").removesuffix(")").split("|")}
    assert listed - {"dt/db/"} <= SUPERUSER_BY_NATURE, listed
    for path in listed - {"dt/db/"}:
        assert (ROOT / path).is_file() and not reads(SUPERUSER, path), path
    assert reads(SUPERUSER, "db/rehearsal/new.sh") and reads(SUPERUSER, "db/tuning_extra.py")                # each entry is one file


@pytest.mark.parametrize("path", ["dt/validate/coverage_reconcile.py", ".github/workflows/gates.yml", "governance/check_contracts.py",
                                  "governance/verify.py", "governance/check_role_grants.py"])
def test_files_that_left_the_old_ledgers_are_read(path):
    assert (ROOT / path).is_file() and reads(SUPERUSER, path), path


def test_the_hooks_read_files_that_exist_in_every_scanned_directory():
    """The net is not empty: every directory the superuser hook claims contributes a tracked-looking file, as does dt/ for the docker hook."""
    for directory in ("dt", "pipelines", "governance", "db", "orchestration", ".github"):
        here = [p for p in (ROOT / directory).rglob("*") if p.is_file() and reads(SUPERUSER, p.relative_to(ROOT).as_posix())]
        assert here, f"{directory}/ gives the superuser hook no file"
    assert any(reads(DOCKER, p.relative_to(ROOT).as_posix()) for p in (ROOT / "pipelines").rglob("*.py"))
