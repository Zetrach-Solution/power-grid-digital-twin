"""The pv1 accuracy file is forbidden to the estimating side (decision 0013): a planted read is a violation, however the
path is written, and a sibling file is not."""
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "governance"))
import firewall_scope as fw  # noqa: E402

ENTRY = "artifacts/fit/out/pv1_accuracy_fy2024.csv"
FILES = ["pv1_accuracy_fy2024.csv", "pv1_k_monthly_fy2024.csv", "pv1_totalgen_regional_fy2024.csv", "pv1_haihen_capacity_fy2024.csv"]
STEM = "_planted_pv1_file_reader"

WRITTEN_OUT = 'import pandas as pd\nD = pd.read_csv("artifacts/fit/out/pv1_accuracy_fy2024.csv")\n'
ASSEMBLED = ('import pathlib\nROOT = pathlib.Path(__file__).resolve().parents[1]\n'
             'D = ROOT / "artifacts" / "fit" / "out" / "pv1_accuracy_fy2024.csv"\n')
SIBLING = 'D = "artifacts/fit/out/some_other_report.csv"\n'


def _violations(source, monkeypatch, tmp_path):
    """Audit with `source` planted as a module of the estimating side. The plant is a file of this test's own tmp_path, added to the firewall's module index for this
    test only: it is never written into dt/, where the tests running in other xdist workers scan the same tree (a shared planted path was deleted by one worker while
    another was reading it: FileNotFoundError on the second)."""
    planted = tmp_path / f"{STEM}.py"
    planted.write_text(source, encoding="utf-8")
    real = fw._index

    def index():
        idx = real()
        idx[STEM] = planted
        return idx
    monkeypatch.setattr(fw, "_index", index)
    monkeypatch.setattr(fw, "ENTRY", list(fw.ENTRY) + [f"dt/{STEM}.py"])
    v, _, closure, _ = fw.audit()
    assert any(m.endswith(STEM) for m in closure), "the plant is not in the closure: the check looked at nothing"
    return [t for m, t in v if m.endswith(STEM)]


def test_the_file_is_in_the_forbidden_list():
    assert ENTRY in fw.FORBIDDEN_FILES


@pytest.mark.parametrize("source", [WRITTEN_OUT, ASSEMBLED], ids=["written out", "assembled from parts"])
def test_a_planted_read_of_the_file_is_a_violation(source, monkeypatch, tmp_path, clean_firewall_audit):
    before, _, _, _ = clean_firewall_audit
    assert _violations(source, monkeypatch, tmp_path) == [ENTRY]
    monkeypatch.undo()
    after, _, _, _ = fw.audit()
    assert sorted(after) == sorted(before) and not list((ROOT / "dt").glob("_planted*"))          # nothing was written into the tree


@pytest.mark.parametrize("name", FILES)
def test_each_of_the_four_pv1_outputs_is_forbidden_however_the_path_is_written(name, monkeypatch, tmp_path):
    full = f"artifacts/fit/out/{name}"
    assert full in fw.FORBIDDEN_FILES
    assert _violations(f'D = "{full}"' + chr(10), monkeypatch, tmp_path) == [full]
    monkeypatch.undo()
    parts = " / ".join(f'"{x}"' for x in ("artifacts", "fit", "out", name))
    assert _violations("import pathlib" + chr(10) + "R = pathlib.Path('.')" + chr(10) + "D = R / " + parts + chr(10), monkeypatch, tmp_path) == [full]


def test_a_sibling_file_in_the_same_directory_is_not_a_violation(monkeypatch, tmp_path):
    assert _violations(SIBLING, monkeypatch, tmp_path) == []


def test_the_scan_of_other_artifacts_is_unchanged(clean_firewall_audit):
    v, _, closure, undeclared = clean_firewall_audit
    assert v == [] and not undeclared and len(closure) >= 40          # the closure did not shrink to pass
