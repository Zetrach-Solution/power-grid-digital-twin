"""No file under dt/ or pipelines/ writes the container's name as a literal without reading DT_DB_CONTAINER.

CLAUDE.md says never to write to the frozen baseline, and that protection rests on the environment variable. A file that names the
development container and ignores the variable reaches the development database even when pointed at the freeze bundle. The
code reaches a database through `dt/db` (which is exempt: a file whose parent folder is named `db`).
"""
import pathlib

REPO = pathlib.Path(__file__).resolve().parents[2]
FOLDERS = ("dt", "pipelines")
LITERAL = '"pgdt-db"'     # the container by its pgdt name; the name it carries on a host is never in the tree


def hardcoded_targets(root, folders=FOLDERS):
    """Return the posix paths (relative to `root`) that hold the literal and never read DT_DB_CONTAINER."""
    root = pathlib.Path(root)
    found = []
    for py in sorted(p for d in folders for p in (root / d).rglob("*.py")):
        if py.parent.name == "db":
            continue
        text = py.read_text(encoding="utf-8", errors="replace")
        if LITERAL in text and "DT_DB_CONTAINER" not in text:
            found.append(py.relative_to(root).as_posix())
    return found


def _plant(tmp_path, rel, text):
    f = tmp_path / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text, encoding="utf-8")


def test_the_literal_without_the_variable_is_found(tmp_path):
    _plant(tmp_path, "dt/a.py", 'C = "pgdt-db"\n')
    _plant(tmp_path, "pipelines/b.py", 'C = "pgdt-db"\n')
    assert hardcoded_targets(tmp_path) == ["dt/a.py", "pipelines/b.py"]


def test_the_literal_with_the_variable_is_not_found(tmp_path):
    _plant(tmp_path, "dt/a.py", 'import os\nC = os.environ.get("DT_DB_CONTAINER", "pgdt-db")\n')
    assert hardcoded_targets(tmp_path) == []


def test_a_file_in_a_db_folder_is_skipped(tmp_path):
    _plant(tmp_path, "dt/db/conn.py", 'C = "pgdt-db"\n')
    assert hardcoded_targets(tmp_path) == []


def test_a_file_outside_dt_and_pipelines_is_not_looked_at(tmp_path):
    _plant(tmp_path, "governance/a.py", 'C = "pgdt-db"\n')
    assert hardcoded_targets(tmp_path) == []


def test_the_repository_hardcodes_no_database_target():
    found = hardcoded_targets(REPO)
    assert not found, f"{len(found)} files name the container and ignore DT_DB_CONTAINER:\n" + "\n".join(found)
