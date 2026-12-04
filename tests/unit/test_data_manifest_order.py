"""governance/data_manifest.py orders every path by its relative POSIX path, the same on every host.

A Windows path object compares case-insensitively and part by part, a Linux one case-sensitively and part by part; the manifest
key is a plain string with '/' separators, compared by code point. The fixture tree below holds names where the three orders part:
'B.csv' and 'a.csv' (case), and 'x-y.csv' and 'x/y.csv' ('-' sorts before '/', but 'x' before 'x-y.csv' as a part). The file lines
and the directory digests must come out the same whichever order the files were found in.
"""
import hashlib
import pathlib
import sys
from pathlib import PurePosixPath, PureWindowsPath

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "governance"))
import data_manifest as dm  # noqa: E402

TREE = {
    "README.txt": b"root upper\n",
    "notes.txt": b"root lower\n",
    "Beta/one.csv": b"1\n",
    "alpha/B.csv": b"big b\n",
    "alpha/a.csv": b"small a\n",
    "alpha/x-y.csv": b"dash\n",
    "alpha/x/y.csv": b"nested\n",
    "alpha/Zeta/z.csv": b"zeta\n",
    "alpha-b/c.csv": b"sibling\n",
}
KEY_ORDER = [
    "Beta/one.csv", "README.txt", "alpha-b/c.csv", "alpha/B.csv", "alpha/Zeta/z.csv", "alpha/a.csv", "alpha/x-y.csv",
    "alpha/x/y.csv", "notes.txt",
]


def _build(root):
    for rel, body in TREE.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(body)
    (root / "MANIFEST.yaml").write_bytes(b"left out of its own fingerprint\n")
    return root


def _windows_order(rel):
    return PureWindowsPath(rel)          # case-insensitive, part by part


def _linux_order(rel):
    return PurePosixPath(rel)            # case-sensitive, part by part


def _folded_in_given_order(files):
    """The old fold: each directory digest built in the dict's own order."""
    agg = {}
    for rel, (_size, sha) in files.items():
        group = rel.split("/", 1)[0] if "/" in rel else "(root)"
        agg.setdefault(group, hashlib.sha256()).update(f"{rel}:{sha}\n".encode())
    return {k: h.hexdigest() for k, h in agg.items()}


def test_the_key_is_the_same_whatever_the_separator():
    win = dm.rel_key(PureWindowsPath(r"C:\pgdt\data\alpha\Zeta\z.csv"), PureWindowsPath(r"C:\pgdt\data"))
    posix = dm.rel_key(PurePosixPath("/srv/pgdt/data/alpha/Zeta/z.csv"), PurePosixPath("/srv/pgdt/data"))
    assert win == posix == "alpha/Zeta/z.csv"


def test_scan_returns_the_files_in_key_order(tmp_path):
    files = dm.scan(_build(tmp_path))
    assert list(files) == KEY_ORDER == sorted(TREE)
    assert files["alpha/B.csv"] == (len(TREE["alpha/B.csv"]), hashlib.sha256(TREE["alpha/B.csv"]).hexdigest())


def test_the_fixture_tells_the_three_orders_apart():
    assert sorted(TREE, key=_windows_order) != KEY_ORDER
    assert sorted(TREE, key=_linux_order) != KEY_ORDER
    assert sorted(TREE, key=_windows_order) != sorted(TREE, key=_linux_order)


def test_output_does_not_depend_on_the_order_the_files_were_found_in(tmp_path):
    files = dm.scan(_build(tmp_path))
    found = {
        "key": KEY_ORDER,
        "windows": sorted(files, key=_windows_order),
        "linux": sorted(files, key=_linux_order),
        "reversed": list(reversed(KEY_ORDER)),
    }
    as_found = {name: {rel: files[rel] for rel in order} for name, order in found.items()}
    texts = {name: dm.render(f, "2026-12-01 00:00:00") for name, f in as_found.items()}
    assert len(set(texts.values())) == 1, "the manifest text moved with the order the files were found in"
    assert len({repr(dm.sources(f)) for f in as_found.values()}) == 1
    # the fixture does reach the old defect: folding in either path-object order gives another alpha digest
    key_alpha = _folded_in_given_order(as_found["key"])["alpha"]
    assert _folded_in_given_order(as_found["windows"])["alpha"] != key_alpha
    assert _folded_in_given_order(as_found["linux"])["alpha"] != key_alpha


def test_directory_totals_are_folded_in_key_order(tmp_path):
    files = dm.scan(_build(tmp_path))
    src = dm.sources(files)
    assert list(src) == ["(root)", "Beta", "alpha", "alpha-b"]
    alpha = ["alpha/B.csv", "alpha/Zeta/z.csv", "alpha/a.csv", "alpha/x-y.csv", "alpha/x/y.csv"]
    h = hashlib.sha256()
    for rel in alpha:
        h.update(f"{rel}:{hashlib.sha256(TREE[rel]).hexdigest()}\n".encode())
    assert src["alpha"] == {"files": 5, "bytes": sum(len(TREE[r]) for r in alpha), "sha256": h.hexdigest()}
    assert src["(root)"]["files"] == 2


def test_file_lines_are_written_in_key_order_with_lf_and_read_back(tmp_path):
    root = _build(tmp_path / "data")
    files = dm.scan(root)
    manifest = tmp_path / "MANIFEST.yaml"
    dm.write({rel: files[rel] for rel in sorted(files, key=_windows_order)}, manifest)
    raw = manifest.read_bytes()
    assert b"\r\n" not in raw
    lines = raw.decode("utf-8").split("files:\n", 1)[1].splitlines()
    assert [line.strip().split(": [", 1)[0] for line in lines] == KEY_ORDER
    assert dm.load(manifest) == files
    assert dm.check(files, manifest) == 0
