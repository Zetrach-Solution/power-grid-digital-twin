"""The firewall additions of migrate_033 (decision 0013): the owner's pv1 output is forbidden to the estimating side,
and an entry waiting for a migration is pending on the MIGRATION, never on the table's absence."""
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "governance"))
import firewall_scope as fw  # noqa: E402

# Written out here, not read from fw.FORBIDDEN: removing an entry from the list must fail this test.
OWNER_OUTPUT = [
    "lab_data.pv1_totalgen_regional", "lab_data.pv1_k_monthly", "lab_data.pv1_haihen_capacity", "lab_data.pv1_accuracy",
    "lab_data.pv_estimation_run",
    "grid.pv_station_weight", "grid.pv_weight_report", "grid.v_pv_generation_station",
]
STEM = "_planted_pv_reader"


def _plant(source, monkeypatch, tmp_path):
    """Add `source` to the firewall's module index as a module of the estimating side, for this test only. The file is in the test's own tmp_path, never in dt/: the tests
    of other xdist workers scan that tree, and a plant written there and deleted by one worker while another was reading it failed the second with FileNotFoundError."""
    planted = tmp_path / f"{STEM}.py"
    planted.write_text(source, encoding="utf-8")
    real = fw._index

    def index():
        idx = real()
        idx[STEM] = planted
        return idx
    monkeypatch.setattr(fw, "_index", index)
    monkeypatch.setattr(fw, "ENTRY", list(fw.ENTRY) + [f"dt/{STEM}.py"])


@pytest.mark.parametrize("table", OWNER_OUTPUT)
def test_estimating_side_read_of_the_owners_output_is_a_violation(table, monkeypatch, tmp_path, clean_firewall_audit):
    """C17a: a module in the estimating closure that reads the table fails; with the plant removed it is as before."""
    before, _, _, _ = clean_firewall_audit
    _plant(f'SQL = "SELECT mw FROM {table} WHERE ts IS NOT NULL"\n', monkeypatch, tmp_path)
    v, _, closure, _ = fw.audit()
    assert STEM in closure or f"dt.{STEM}" in closure, "the plant is not in the closure: the check looked at nothing"
    assert any(t == table for _m, t in v), (table, v)
    monkeypatch.undo()
    after, _, _, _ = fw.audit()
    assert sorted(after) == sorted(before) and not list((ROOT / "dt").glob("_planted*"))          # nothing was written into the tree


def test_a_name_that_only_begins_like_a_forbidden_table_is_not_a_violation(monkeypatch, tmp_path):
    _plant('SQL = "SELECT 1 FROM grid.pv_station_weights_public"\n', monkeypatch, tmp_path)
    v, _, closure, _ = fw.audit()
    assert STEM in closure or f"dt.{STEM}" in closure, "the plant is not in the closure: the check looked at nothing"
    assert not any(m.endswith(STEM) for m, _t in v)


def test_the_public_cell_shares_are_not_forbidden():
    assert "grid.pv_cell_weight" not in fw.FORBIDDEN


def test_every_forbidden_entry_has_its_boundary_regex():
    for t in OWNER_OUTPUT:
        assert t in fw._TBL_RE


# --- pending is keyed to the migration (the Lead's ruling) ---------------------------------------------------------------
def _all_exist():
    return set(fw.FORBIDDEN)


def test_tagged_and_unapplied_is_pending_and_leaves_the_comparison():
    exists = _all_exist() - {n for n, v in fw.PENDING_MIGRATION.items() if v == "033"}
    compare, pending, problems = fw.pending_split({"028"}, exists)
    assert not problems
    assert ("grid.v_pv_generation_station", "033") in pending and ("lab_data.pv1_totalgen_regional", "033") in pending
    assert "grid.v_pv_generation_station" not in compare and "lab_data.pv1_totalgen_regional" not in compare
    assert "validation.flow_lt_truth" in compare


def test_tagged_and_applied_with_the_table_missing_fails():
    exists = _all_exist() - {"grid.v_pv_generation_station"}
    compare, pending, problems = fw.pending_split({"028", "033"}, exists)
    assert not pending
    assert any("grid.v_pv_generation_station" in p and "migrate_033 is applied" in p for p in problems), problems


def test_untagged_and_missing_fails_at_once():
    exists = _all_exist() - {"validation.flow_lt_truth"} - {n for n, v in fw.PENDING_MIGRATION.items() if v == "033"}
    _c, _p, problems = fw.pending_split({"028"}, exists)
    assert any("validation.flow_lt_truth" in p and "no pending tag" in p for p in problems), problems


def test_a_tag_on_a_name_that_is_not_forbidden_or_not_a_version_is_a_problem(monkeypatch):
    monkeypatch.setitem(fw.PENDING_MIGRATION, "grid.pv_station_weigth", "033")          # a typo in the tag table
    _c, _p, problems = fw.pending_split({"028"}, _all_exist())
    assert any("grid.pv_station_weigth" in p and "not in FORBIDDEN" in p for p in problems), problems
    monkeypatch.delitem(fw.PENDING_MIGRATION, "grid.pv_station_weigth")
    monkeypatch.setitem(fw.PENDING_MIGRATION, "grid.pv_station_weight", "33")
    _c, _p, problems = fw.pending_split({"028"}, _all_exist())
    assert any("not a migration version" in p for p in problems), problems


def test_a_typo_in_a_forbidden_entry_never_passes_silently(monkeypatch):
    """The case that 'pending while the table is missing' would turn into a permanent pass."""
    exists = _all_exist()                                                               # the database has the real names only
    monkeypatch.setitem(fw.FORBIDDEN, "grid.v_pv_generation_stasion", "typo")           # untagged: must exist at once
    _c, pending, problems = fw.pending_split({"028"}, exists)
    assert not any(n == "grid.v_pv_generation_stasion" for n, _v in pending)
    assert any("grid.v_pv_generation_stasion" in p for p in problems), problems


def test_once_033_is_applied_nothing_is_pending():
    compare, pending, problems = fw.pending_split({"028", "033"}, _all_exist())
    assert not pending and not problems and compare == set(fw.FORBIDDEN)
