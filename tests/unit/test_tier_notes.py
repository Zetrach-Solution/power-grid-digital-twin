"""tier_notes: the series rule, the language pairs and the shape of a record. No database."""
import json
import re

import pytest

from dt.validate import tier_notes as T

JA = re.compile("[\u3040-\u30ff\u4e00-\u9fff]")


def test_self_test():
    T.self_test()


def _pair_ok(v):
    return set(v) == {"en", "ja"} and v["en"] and v["ja"] and not JA.search(v["en"]) and JA.search(v["ja"])


def test_every_card_text_is_a_language_pair():
    for v in list(T.TIER_WORDS.values()) + [T.TOKYO_NOTE, T.NOT_AVAILABLE, T.NO_COVARIATES, T.shared_note(3), T.ASOF["KANSAI"]]:
        assert _pair_ok(v), v


def _build():
    pairs = [("TEPCO", "e1", "r1", "Tokyo one", 10.0),
             ("KANSAI", "e2", "r2", "N", 20.0), ("KANSAI", "e2", "r3", "N", 10.0),
             ("CHUBU", "e3", "r4", "Solo", 5.0)]
    tiers = {"TEPCO:r1": "T1_measured", "KANSAI:r2": "T3_proxy", "CHUBU:r4": "T2_aggregate"}
    roster = {"e2": [("N", "1", 9.0), ("N", "2", 8.0)]}
    return T.build_records(pairs, tiers, {}, roster)


def test_shape_and_series_states():
    st, pa = _build()
    assert set(st) == {"TEPCO/r1", "KANSAI/r2", "KANSAI/r3", "CHUBU/r4"}
    for rec in st.values():
        assert set(rec) >= {"tier", "tier_code", "series", "shared_with", "engine_ids", "flag"} and _pair_ok(rec["tier"])
        assert rec["series"] in {"own", "shared", "not_available"}
        assert (rec["flag"] is None) == (rec["series"] == "own")
    assert st["KANSAI/r2"]["series"] == "shared" and st["KANSAI/r2"]["shared_with"] == ["N"]
    assert st["KANSAI/r3"]["series"] == "not_available" and _pair_ok(st["KANSAI/r3"]["flag"])
    assert pa["KANSAI"]["series_shared"] == 1 and pa["KANSAI"]["series_not_available"] == 1
    json.dumps(T.document(st, pa), ensure_ascii=False)               # serialisable


def test_tokyo_wording_is_inside_the_tier_string_only_for_tepco():
    st, _ = _build()
    assert "Calibration area: calibrated against measurements, not a blind estimate" in st["TEPCO/r1"]["tier"]["en"] and "標定区域" in st["TEPCO/r1"]["tier"]["ja"]  # cjk-ok: ja-ui
    assert "Calibration area" not in st["CHUBU/r4"]["tier"]["en"]


def test_tier_through_engine_id_only_when_the_engine_id_is_the_stations_alone():
    pairs = [("KANSAI", "e", "a", "A", 2.0), ("KANSAI", "e", "b", "B", 1.0), ("CHUGOKU", "f", "c", "C", 1.0)]
    st, _ = T.build_records(pairs, {"KANSAI:n1": "T1_measured", "CHUGOKU:n2": "T2_aggregate"},
                            {("KANSAI", "e"): {"KANSAI:n1"}, ("CHUGOKU", "f"): {"CHUGOKU:n2"}}, {})
    assert st["CHUGOKU/c"]["tier_code"] == "T2_aggregate"
    assert st["KANSAI/a"]["tier_code"] is None and st["KANSAI/b"]["tier_code"] is None, "a shared engine id says nothing about either station's tier"


def test_the_rule_bites():
    cap = {"a": (10.0, "A"), "b": (20.0, "B")}
    r = T.decide({"e": {"a", "b"}}, cap, {})
    assert r["b"]["series"] == "shared" and r["a"]["series"] == "not available"
    with pytest.raises(AssertionError):
        assert r["a"]["series"] == "shared"


def test_tier_counts_by_area_lists_all_four_keys_and_sums_to_the_stations():
    st, _ = _build()
    c = T.tier_counts_by_area(st)
    assert all(set(v) == {"T1", "T2", "T3", "none"} for v in c.values())
    assert sum(sum(v.values()) for v in c.values()) == len(st)
    assert c["TEPCO"]["T1"] == 1 and c["CHUBU"]["T2"] == 1 and c["KANSAI"]["T3"] == 1 and c["KANSAI"]["none"] == 1


def test_card_labels_are_the_glossary_wording_and_reload_dates_follow_the_load_log():
    assert T.shared_note(2)["en"].startswith("Series shared with another substation")
    assert T.shared_note(2)["ja"].startswith("他の配変と系列を共有")  # cjk-ok: ja-ui
    assert T.TOKYO_NOTE["ja"].startswith("標定区域:実測で標定済み。盲検の推計ではありません。")  # cjk-ok: ja-ui
    assert "2026-10-13" in T.ASOF["KANSAI"]["en"] and "2026-10-13" in T.ASOF["CHUBU"]["en"] and "2026-10-14" in T.ASOF["HOKURIKU"]["en"]


def test_a_station_the_engine_gave_no_covariates_keeps_its_series_and_carries_the_flag_words():
    pairs = [("TEPCO", "e1", "r1", "A", 59.0), ("TEPCO", "e2", "r2", "B", 59.0), ("KANSAI", "e3", "r3", "N", 20.0), ("KANSAI", "e3", "r4", "N", 10.0)]
    st, pa = T.build_records(pairs, {}, {}, {"e3": [("N", "1", 9.0), ("N", "2", 8.0)]}, no_covariates={"TEPCO/r1", "KANSAI/r4"})
    assert st["TEPCO/r1"]["series"] == "own" and st["TEPCO/r1"]["flag"] == T.NO_COVARIATES, "own series, still drawn, with the words"
    assert st["TEPCO/r2"]["series"] == "own" and st["TEPCO/r2"]["flag"] is None
    assert st["KANSAI/r4"]["series"] == "not_available" and st["KANSAI/r4"]["flag"] == T.NOT_AVAILABLE, "a shared or missing series keeps its own words"
    assert pa["TEPCO"]["series_own_no_covariates"] == 1 and "series_own_no_covariates" not in pa["KANSAI"]
    words = json.dumps(T.NO_COVARIATES, ensure_ascii=False).lower()
    assert not any(w in words for w in ("layer", "model", "capacity", "fallback", "median", "z2", "level")), "no layer, basis or method word on a member card"


def test_the_no_covariates_query_is_read_only_and_names_the_engine_join_and_the_published_runs():
    sql = T.NO_COVARIATES_SQL
    assert "canonical.mesh_substation_allocation" in sql and "a.station_id = sm.station_id" in sql and "e.src = 'z2'" in sql and "coalesce(e.pvmax, 0) = 0" in sql
    assert "AND NOT EXISTS (SELECT 1 FROM canonical.mesh_substation_allocation a WHERE" in sql, "a station WITHOUT an allocation: reversing the test would flag the other 5,900"
    assert "is_published" in sql and "stage2_pvaware_fy2024_%" in sql and "kind='master'" in sql
    assert not any(word in sql.upper() for word in ("INSERT ", "UPDATE ", "DELETE ", "DROP ", "ALTER ", "CREATE ", "GRANT "))


def test_the_flag_words_begin_with_the_own_series_term_in_both_languages():
    assert T.NO_COVARIATES["en"].startswith("No series of its own")
    assert T.NO_COVARIATES["ja"].startswith("\u72ec\u81ea\u306e\u7cfb\u5217\u306a\u3057"), "independent of the constant: the card's Japanese note is checked against this literal"


def test_load_hands_the_flagged_set_to_the_records(monkeypatch):
    seen = {}

    def fake_rows(db, sql, n):
        if sql is T.NO_COVARIATES_SQL:
            return [("TEPCO", "r1")]
        if "estimated_demand_fy2024" in sql:
            return [("TEPCO", "e1", "r1", "A", "59"), ("TEPCO", "e2", "r2", "B", "59")]
        if "canonical.demand" in sql:
            return [("TEPCO:r1", "T3_proxy"), ("TEPCO:r2", "T3_proxy")]
        return []

    real = T.build_records

    def spy(pairs, tiers, key_node, roster, no_covariates=frozenset()):
        seen["flagged"] = set(no_covariates)
        return real(pairs, tiers, key_node, roster, no_covariates)

    monkeypatch.setattr(T, "rows", fake_rows)
    monkeypatch.setattr(T, "build_records", spy)
    stations, _ = T.load()
    assert seen["flagged"] == {"TEPCO/r1"} and stations["TEPCO/r1"]["flag"] == T.NO_COVARIATES and stations["TEPCO/r2"]["flag"] is None



def test_the_document_does_not_depend_on_the_order_stations_or_counters_were_built(monkeypatch):
    monkeypatch.setenv("DT_BUILD_STAMP", "2026-11-22 00:00")
    st, pa = _build()
    shuffled_st = dict(reversed(list(st.items())))
    shuffled_pa = {u: dict(reversed(list(c.items()))) for u, c in reversed(list(pa.items()))}
    one = json.dumps(T.document(st, pa), ensure_ascii=False, indent=1)
    two = json.dumps(T.document(shuffled_st, shuffled_pa), ensure_ascii=False, indent=1)
    assert one == two and '"generated": "2026-11-22 00:00"' in one
