"""Consumers select an area's estimate by champion (lab_data.champion), not by a literal run id (Zetrach-Solution/power-grid-dt-history#793).

What is tested here is what can be tested without the database: the helper stops on a missing or doubled champion instead of returning nothing, and the two consumers carry no
literal slot name in the statements that select an area's estimate. That a contract fails on a literal run id anywhere is a follow-up after the demo (Zetrach-Solution/power-grid-dt-history#793).
"""
import json
import pathlib
import re
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from dt.registry import runs  # noqa: E402

REGIONS = ["TEPCO", "KANSAI"]


class FakeDb:
    def __init__(self, champions, present=True):
        self.champions, self.is_present, self.sql = champions, present, []

    def text(self, sql):
        self.sql.append(sql)
        if "to_regclass" in sql:
            return "t" if self.is_present else "f"
        return "\n".join(f"{u}|{r}" for u, r in self.champions)


def test_champions_returns_the_one_current_run_of_each_area():
    db = FakeDb([("KANSAI", "stage2_pvaware_fy2024_kansai"), ("TEPCO", "stage2_pvaware_fy2024_tepco")])
    assert runs.champions(REGIONS, db) == {"TEPCO": "stage2_pvaware_fy2024_tepco", "KANSAI": "stage2_pvaware_fy2024_kansai"}
    assert runs.champion_of("KANSAI", db) == "stage2_pvaware_fy2024_kansai"


@pytest.mark.parametrize("rows, named", [([("TEPCO", "a")], "KANSAI (0)"),
                                         ([("TEPCO", "a"), ("KANSAI", "b"), ("KANSAI", "c")], "KANSAI (2)"),
                                         ([], "TEPCO (0), KANSAI (0)")])
def test_an_area_without_exactly_one_champion_stops_the_consumer(rows, named):
    with pytest.raises(SystemExit) as e:
        runs.champions(REGIONS, FakeDb(rows))
    assert named in str(e.value)


def test_a_database_without_the_registry_stops_the_consumer():
    with pytest.raises(SystemExit) as e:
        runs.champions(REGIONS, FakeDb([], present=False))
    assert "migrate_019" in str(e.value)


def test_the_default_regions_are_those_of_the_run_configuration():
    import yaml
    regions = yaml.safe_load((ROOT / "conf" / "run" / "fy2024.yaml").read_text(encoding="utf-8"))["regions"]
    db = FakeDb([(u, f"r_{u}") for u in regions])
    assert list(runs.champions(None, db)) == regions


LITERAL = re.compile(r"run_id\s*(=|LIKE)\s*'stage2_pvaware|run_id=\s*'stage2_pvaware|\.lower\(\)\}'")


@pytest.mark.parametrize("script", ["pipelines/sync_canonical.py"])
def test_the_consumers_name_no_literal_slot_in_the_statements_that_select_an_estimate(script):
    text = (ROOT / script).read_text(encoding="utf-8")
    assert not [l for l in text.splitlines() if LITERAL.search(l)]
    assert "lab_data.champion" in text or "_runs.champions" in text


def test_sync_canonical_asks_for_the_champions_before_it_deletes_anything():
    text = (ROOT / "pipelines" / "sync_canonical.py").read_text(encoding="utf-8")
    assert text.index("_runs.champions()") < text.index('q("DELETE FROM canonical.demand")')


def _sync_canonical():
    import importlib.util
    spec = importlib.util.spec_from_file_location("sync_canonical_under_test", ROOT / "pipelines" / "sync_canonical.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize("answer", [[["f"]], [[""]], []])
def test_sync_canonical_stops_before_any_write_when_the_audit_trail_is_missing(monkeypatch, answer):
    mod = _sync_canonical()
    asked = []

    def fake_q(sql, quiet=False):
        asked.append(sql)
        if "to_regclass('canonical.correction_log')" in sql:
            return answer
        raise AssertionError("main() went past the guard: " + sql[:80])

    monkeypatch.setattr(mod, "q", fake_q)
    monkeypatch.setattr(mod._runs, "champions", lambda *a, **k: pytest.fail("main() asked for champions before the guard"))
    with pytest.raises(RuntimeError, match="correction_log does not exist"):
        mod.main()
    assert len(asked) == 1


def test_sync_canonical_creates_no_table_in_schema_canonical():
    text = (ROOT / "pipelines" / "sync_canonical.py").read_text(encoding="utf-8")
    assert re.search(r"(?i)create\s+table[^;]*\bcanonical\.", text) is None


class TrailDb:
    """Answers the queries trail_run makes with one registration whose derived says the dirty state is not known."""

    def __init__(self, derived):
        self.reg = {"reg_id": 7, "run_id": "r", "utility": "TEPCO", "code_commit": "abc", "code_in_repo": False, "code_dirty": False, "code_diff_sha256": None,
                    "model_version": "m", "model_sha256": "not-recorded", "params_sha256": "not-recorded", "parent_run_id": None, "parent_reg_id": None,
                    "data_digest": "not-recorded", "input_change": None, "derived": derived}

    def text(self, sql):
        if "to_regclass" in sql:
            return "t"
        if "FROM lab_data.run_registration" in sql:
            return json.dumps(self.reg)
        if "FROM lab_data.run_input" in sql:
            return "[]"
        if "FROM lab_data.estimation_run" in sql:
            return json.dumps({"utility": "TEPCO", "git_commit": "abc", "engine": "e", "created_at": "2026-08-01", "is_published": True})
        if "lab_data.champion" in sql:
            return "[]"
        return ""


def test_the_trail_does_not_call_a_registration_clean_when_its_dirty_state_is_not_known():
    text = chr(10).join(runs.trail_run("r", TrailDb({"code_dirty_known": False})))
    assert "dirty state not known" in text and ", clean" not in text
    clean = chr(10).join(runs.trail_run("r", TrailDb({})))
    assert ", clean" in clean and "not known" not in clean
