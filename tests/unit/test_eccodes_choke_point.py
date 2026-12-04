"""`eccodes` is imported only through dt/core/eccodes_import.py (psycopg first), because the other order segfaulted at exit on Linux (rc 139;
PGDT_state/control_plane/linux_verify_segfault_20261027.md) and stays the rule until repeated Linux runs confirm the locked findlibs avoids it. The
subprocess tests of the two import orders are in test_eccodes_import_order.py."""
import ast
import pathlib

REPO = pathlib.Path(__file__).resolve().parents[2]
CHOKE = REPO / "dt" / "core" / "eccodes_import.py"
SKIP_DIRS = {".git", ".claude", ".pgdt", ".venv", "archive", "output", "__pycache__", "node_modules"}  # .claude and .pgdt hold nested worktrees


def direct_eccodes_imports(root=REPO):
    found = []
    for path in root.rglob("*.py"):
        rel = path.relative_to(root)
        if SKIP_DIRS & set(rel.parts) or path == CHOKE or rel.parts[0] == "tests":
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import) and any(a.name.split(".")[0] == "eccodes" for a in node.names):
                found.append(f"{rel.as_posix()}:{node.lineno}")
            if isinstance(node, ast.ImportFrom) and node.level == 0 and (node.module or "").split(".")[0] == "eccodes":
                found.append(f"{rel.as_posix()}:{node.lineno}")
    return sorted(found)


def test_no_module_imports_eccodes_directly_outside_the_choke_point():
    assert direct_eccodes_imports() == []


def test_the_scan_sees_a_direct_import_when_there_is_one(tmp_path):
    (tmp_path / "dt").mkdir()
    (tmp_path / "dt" / "a.py").write_text("def f():\n    import eccodes as ec\n    return ec\n", encoding="utf-8")
    (tmp_path / "dt" / "b.py").write_text("from eccodes import codes_get\n", encoding="utf-8")
    (tmp_path / "dt" / "c.py").write_text("from dt.core import eccodes_import as ec\n", encoding="utf-8")
    assert direct_eccodes_imports(tmp_path) == ["dt/a.py:2", "dt/b.py:1"]


def test_the_scan_skips_the_choke_point_copy_in_a_nested_worktree(tmp_path):
    nested = tmp_path / ".claude" / "worktrees" / "w" / "dt" / "core"
    nested.mkdir(parents=True)
    (nested / "eccodes_import.py").write_text("import psycopg\nimport eccodes\n", encoding="utf-8")
    assert direct_eccodes_imports(tmp_path) == []


def test_the_choke_point_imports_psycopg_before_eccodes():
    tree = ast.parse(CHOKE.read_text(encoding="utf-8"))
    names = [a.name for n in tree.body if isinstance(n, ast.Import) for a in n.names]
    assert names.index("psycopg") < names.index("eccodes")
