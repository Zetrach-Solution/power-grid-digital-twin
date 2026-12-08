"""A repository root written as a fixed depth (`.parents[N]`) really points at the root.

A fixed depth is right only at the folder depth the file sits at today. It broke three times during the rebuild (the engine, the
three scripts moved to pipelines/, gen_key_numbers); each parsed and imported, and only said "no input" when it ran.

Judged on the syntax tree: a plain text match trips on the comments that explain this rule. Only the form `.parents[N]` with an
integer literal N can be judged.
"""
import ast
import pathlib

REPO = pathlib.Path(__file__).resolve().parents[2]
FOLDERS = ("dt", "pipelines", "governance")


def fixed_depth_findings(root, folders=FOLDERS):
    """Return `path:line parents[N] -> target` for every `.parents[N]` that does not resolve to `root`."""
    root = pathlib.Path(root)
    found = []
    for py in sorted(p for d in folders for p in (root / d).rglob("*.py")):
        try:
            tree = ast.parse(py.read_text(encoding="utf-8", errors="replace"))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Subscript)
                    and isinstance(node.value, ast.Attribute)
                    and node.value.attr == "parents"
                    and isinstance(node.slice, ast.Constant)
                    and isinstance(node.slice.value, int)):
                continue
            n = node.slice.value
            parents = py.resolve().parents
            target = parents[n] if n < len(parents) else None
            if target != root.resolve():
                found.append(f"{py.relative_to(root).as_posix()}:{node.lineno} "
                             f"parents[{n}] -> {target.name if target else 'out of range'}")
    return found


def _plant(tmp_path, rel, text):
    f = tmp_path / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text, encoding="utf-8")


def test_a_depth_that_is_wrong_is_found(tmp_path):
    _plant(tmp_path, "dt/pkg/mod.py", "import pathlib\nROOT = pathlib.Path(__file__).resolve().parents[1]\n")
    assert fixed_depth_findings(tmp_path) == ["dt/pkg/mod.py:2 parents[1] -> dt"]


def test_a_depth_that_is_right_is_not_found(tmp_path):
    _plant(tmp_path, "dt/pkg/mod.py", "import pathlib\nROOT = pathlib.Path(__file__).resolve().parents[2]\n")
    assert fixed_depth_findings(tmp_path) == []


def test_a_depth_beyond_the_path_is_found(tmp_path):
    _plant(tmp_path, "governance/x.py", "P = __file__.parents[99]\n")
    assert fixed_depth_findings(tmp_path) == ["governance/x.py:1 parents[99] -> out of range"]


def test_parents_in_a_comment_or_string_is_not_found(tmp_path):
    _plant(tmp_path, "pipelines/x.py", '# never write .parents[7] here\nDOC = "p.parents[7]"\n')
    assert fixed_depth_findings(tmp_path) == []


def test_a_non_literal_depth_is_not_judged(tmp_path):
    _plant(tmp_path, "dt/x.py", "n = 3\nP = __file__.parents[n]\n")
    assert fixed_depth_findings(tmp_path) == []


def test_the_repository_has_no_fixed_depth_off_the_root():
    found = fixed_depth_findings(REPO)
    assert not found, f"{len(found)} off:\n" + "\n".join(found)
