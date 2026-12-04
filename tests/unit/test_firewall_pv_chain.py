"""C17 walks the chain behind the engine's PV profile (lab_data.pv_regional_gen). Until its producer was named the
chain was outside the closure: a checker that looked at nothing there and reported zero violations."""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "governance"))
import firewall_scope as fw  # noqa: E402

CHAIN = {"compute_pv_regional_fy2024", "build_admin_simplified", "etl_msm_gpv"}


def test_the_pv_profile_chain_is_in_the_closure_and_declared(clean_firewall_audit):
    v, _, closure, undeclared = clean_firewall_audit
    assert CHAIN <= set(closure), CHAIN - set(closure)
    assert not undeclared and v == []
    assert fw.TABLE_PROVENANCE["lab_data.pv_regional_gen"][0] == "compute_pv_regional_fy2024"
    assert fw.TABLE_PROVENANCE["lab_data.pv1_fit_muni_capacity"][0] is None          # the loader is outside the repository


def test_an_examiner_read_planted_in_the_producer_is_now_a_violation(monkeypatch, tmp_path):
    real = fw._index
    src = (ROOT / "dt" / "foundation" / "compute_pv_regional_fy2024.py").read_text(encoding="utf-8")
    planted = tmp_path / "compute_pv_regional_fy2024.py"
    planted.write_text(src + '\n_X = "SELECT utility FROM public_data.meti_demand_stats"\n', encoding="utf-8")

    def index():
        idx = real()
        for k in list(idx):
            if k.endswith("compute_pv_regional_fy2024"):
                idx[k] = planted
        return idx
    monkeypatch.setattr(fw, "_index", index)
    v, _, _, _ = fw.audit()
    assert ("compute_pv_regional_fy2024", "public_data.meti_demand_stats") in v or any(
        m.endswith("compute_pv_regional_fy2024") and t == "public_data.meti_demand_stats" for m, t in v), v


def test_naming_no_producer_for_the_profile_would_be_caught_by_the_ledger():
    ledger = (ROOT / "governance" / "input_provenance_debt.txt").read_text(encoding="utf-8")
    assert "lab_data.pv_regional_gen" not in ledger          # it has a producer now: its line is gone
    assert "lab_data.pv1_fit_muni_capacity" in ledger        # the one honest absence is listed
