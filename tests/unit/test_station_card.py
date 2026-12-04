"""grid-0.2.0 slice 1: the card's words come only from the Validator's notes, and a series is never invented, summed or silently picked."""
import copy
import json
import pathlib

import pytest

from dt.publish import station_card as sc

LABELS = sc.load_card_copy((pathlib.Path(__file__).resolve().parents[2] / sc.CARD_COPY_FILE).read_text(encoding="utf-8"))


def t(en, ja=None):
    return {"en": en, "ja": ja or en + " (ja)"}


NOTES = {
    "version": 1,
    "areas": {"KANSAI": {"as_of_note": t("not re-scored since 2026-10-13", "2026-10-13以降は再採点していません")}},  # cjk-ok: ja-ui
    "stations": {
        "TEPCO/t1": {"tier": t("calibration area: calibrated, not a blind estimate"), "series": "own", "engine_ids": ["e1"],
                     "tier_code": "T1_measured", "station_name": "Tokyo A"},
        "KANSAI/k1": {"tier": t("blind estimate"), "series": "shared", "shared_with": ["Alpha", "Beta"], "engine_ids": ["e2"]},
        "KANSAI/k2": {"tier": t("blind estimate"), "series": "not_available", "flag": t("norm2 key collision"), "engine_ids": ["e2"]},
        "KANSAI/k3": {"tier": t("blind estimate"), "series": "own", "engine_ids": ["a", "b"]},
    },
}


def test_a_listed_station_shows_the_validators_words_and_its_areas_as_of_note():
    c = sc.card(NOTES, "TEPCO", "t1", include_tier=True)
    assert c["tier"] == "calibration area: calibrated, not a blind estimate" and c["series_note"] is None and c["as_of_note"] is None
    assert c["engine_ids"] == ["e1"] and sc.draws_series(c)
    assert sc.card(NOTES, "KANSAI", "k1")["as_of_note"] == "not re-scored since 2026-10-13"


def test_the_served_card_shows_no_per_station_tier_unless_the_one_flag_is_on(monkeypatch):
    assert sc.SHOW_STATION_TIER is False
    for station in ("t1", "zzz"):
        assert sc.card(NOTES, "TEPCO", station)["tier"] is None and "tier_code" not in sc.card(NOTES, "TEPCO", station)
    assert sc.card(NOTES, "KANSAI", "k1")["series_note"] and sc.card(NOTES, "KANSAI", "k1")["as_of_note"]       # basis and as-of stay
    monkeypatch.setattr(sc, "SHOW_STATION_TIER", True)
    assert sc.card(NOTES, "TEPCO", "t1")["tier"] == "calibration area: calibrated, not a blind estimate"


def test_meta_and_tier_words_are_accepted_for_shape_and_checked():
    ok = copy.deepcopy(NOTES)
    ok["meta"] = {"owner": "validator"}
    ok["tier_words"] = {"T1_measured": t("compared with measurements")}
    assert sc.check_notes(ok) is ok
    ok["tier_words"]["T3_proxy"] = "plain"
    with pytest.raises(sc.NotesError, match="tier_words"):
        sc.check_notes(ok)


def test_the_card_speaks_the_chosen_language_from_the_notes():
    assert sc.card(NOTES, "KANSAI", "k2", "ja")["flag"] == "norm2 key collision (ja)"
    assert sc.card(NOTES, "TEPCO", "t1", "ja", include_tier=True)["tier"].endswith("(ja)")
    assert sc.card(NOTES, "KANSAI", "k1", "ja")["as_of_note"].startswith("2026-10-13以降")  # cjk-ok: ja-ui
    with pytest.raises(sc.NotesError, match="language"):
        sc.card(NOTES, "KANSAI", "k1", "fr")


def test_a_shared_series_says_with_how_many_stations_and_names_them():
    assert sc.card(NOTES, "KANSAI", "k1")["series_note"] == "Series shared with another substation (Alpha, Beta)"
    one = copy.deepcopy(NOTES)
    one["stations"]["KANSAI/k1"]["shared_with"] = ["Alpha"]
    assert sc.card(one, "KANSAI", "k1")["series_note"] == "Series shared with another substation (Alpha)"
    assert sc.card(NOTES, "KANSAI", "k1", "ja")["series_note"].startswith("他の配変と系列を共有(")  # cjk-ok: ja-ui


def test_a_sharer_outside_the_register_is_counted_without_a_name():
    n = copy.deepcopy(NOTES)
    n["stations"]["KANSAI/k1"].update(shared_with=[], shared_with_count=1)
    sc.check_notes(n)
    assert sc.card(n, "KANSAI", "k1")["series_note"] == "Series shared with another substation"
    assert sc.card(n, "KANSAI", "k1", "ja")["series_note"] == "他の配変と系列を共有"  # cjk-ok: ja-ui
    n["stations"]["KANSAI/k1"].update(shared_with_count=0)
    with pytest.raises(sc.NotesError, match="neither names nor a count"):
        sc.check_notes(n)
    n["stations"]["KANSAI/k1"].update(shared_with_count=-1)
    with pytest.raises(sc.NotesError, match="non-negative integer"):
        sc.check_notes(n)


def test_a_series_marked_not_available_draws_nothing_and_says_so():
    c = sc.card(NOTES, "KANSAI", "k2")
    assert c["series_note"] == "Series not available" and c["flag"] == "norm2 key collision" and not sc.draws_series(c)


def test_a_not_available_station_may_name_the_stations_it_shares_the_series_with():
    n = copy.deepcopy(NOTES)
    n["stations"]["KANSAI/k2"]["shared_with"] = ["Alpha"]
    sc.check_notes(n)
    assert sc.card(n, "KANSAI", "k2")["series_note"] == "Series not available (shown only for the larger of: Alpha)"
    assert not sc.draws_series(sc.card(n, "KANSAI", "k2"))


def test_several_engine_ids_are_listed_not_combined_and_draw_no_line():
    c = sc.card(NOTES, "KANSAI", "k3")
    assert c["engine_ids"] == ["a", "b"] and c["series_note"] == "2 series in the estimate; not combined" and not sc.draws_series(c)


def test_a_station_the_notes_do_not_list_is_unclassified_never_given_a_tier():
    c = sc.card(NOTES, "KANSAI", "zzz", include_tier=True)
    assert c["tier"] == "tier not yet recorded" and c["flag"] is None and c["as_of_note"] == "not re-scored since 2026-10-13"
    assert c["engine_ids"] == []


@pytest.mark.parametrize("change, match", [
    (lambda n: n.update(version=2), "version 1"),
    (lambda n: n.update(extra=1), "version 1"),
    (lambda n: n["stations"]["TEPCO/t1"].pop("tier"), "tier"),
    (lambda n: n["stations"]["TEPCO/t1"].update(tier="plain string"), "'en' and 'ja'"),
    (lambda n: n["stations"]["TEPCO/t1"].update(tier={"en": "x"}), "'en' and 'ja'"),
    (lambda n: n["stations"]["TEPCO/t1"].update(tier={"en": "x", "ja": " "}), "'en' and 'ja'"),
    (lambda n: n["stations"]["KANSAI/k2"].update(flag="plain"), "flag"),
    (lambda n: n["areas"]["KANSAI"].update(as_of_note="plain"), "as_of_note"),
    (lambda n: n["stations"]["TEPCO/t1"].update(series="maybe"), "expected one of"),
    (lambda n: n["stations"]["TEPCO/t1"].update(note="x"), "does not understand"),
    (lambda n: n["stations"]["KANSAI/k1"].update(shared_with=[]), "neither names nor a count"),
    (lambda n: n["stations"]["TEPCO/t1"].update(shared_with=["x"]), "names shared stations"),   # 'own' cannot name sharers
    (lambda n: n["stations"]["KANSAI/k3"].update(engine_ids=["a", 3]), "non-empty strings"),
    (lambda n: n["areas"]["KANSAI"].update(other="x"), "only an as_of_note"),
    (lambda n: n["stations"].update({"nokey": {"tier": t("t"), "series": "own"}}), "AREA/id"),
])
def test_a_file_the_card_does_not_understand_stops_before_any_card_is_drawn(change, match):
    bad = copy.deepcopy(NOTES)
    change(bad)
    with pytest.raises(sc.NotesError, match=match):
        sc.check_notes(bad)


def test_the_served_payload_carries_series_basis_but_no_as_of_note_tier_flag_or_tier_code():
    from dt.publish import hourly_export as he
    n = copy.deepcopy(NOTES)
    n["stations"]["TEPCO/t1"]["station_name"] = "Tokyo A"
    p = sc.served_payload(n, labels=LABELS)
    blob = json.dumps(p, ensure_ascii=False)
    for secret in ("calibration area", "blind estimate", "norm2 key collision", "tier_code", "T1_measured", '"tier"', '"flag"'):
        assert secret not in blob
    assert p["stations"]["TEPCO/t1"] == {"name": "Tokyo A", "series": "own", "note": {"en": None, "ja": None}, "file": he.station_path("TEPCO", "e1"), "typical": 1}
    assert p["stations"]["KANSAI/k1"]["note"]["en"] == "Series shared with another substation (Alpha, Beta)"
    assert p["stations"]["KANSAI/k2"]["file"] is None and p["stations"]["KANSAI/k3"]["file"] is None       # not available / several ids: no line
    assert p["areas"] == {}                                                                                 # the as-of sentence is in the area line, never a second note
    assert list(p["stations"]) == sorted(p["stations"])                                                     # deterministic order
    assert sc.typical_keys(n) == ["KANSAI/k1", "TEPCO/t1"]                                                  # not_available and several ids: no block
    assert p["stations"]["KANSAI/k1"]["typical"] == 0 and p["stations"]["TEPCO/t1"]["typical"] == 1
    assert "typical" not in p["stations"]["KANSAI/k2"] and "typical" not in p["stations"]["KANSAI/k3"]


def test_an_area_line_is_passed_through_only_with_both_languages():
    line = {"en": "Area line", "ja": "エリア行"}  # cjk-ok: ja-ui
    assert sc.served_payload(NOTES, labels=LABELS, area_lines={"TEPCO": line})["areas"]["TEPCO"]["line"] == line
    with pytest.raises(sc.NotesError, match="area line"):
        sc.served_payload(NOTES, labels=LABELS, area_lines={"TEPCO": {"en": "only English"}})


def test_the_validators_extra_fields_are_accepted_and_the_good_file_loads_from_disk(tmp_path):
    p = tmp_path / "tier_notes.json"
    p.write_text(json.dumps(NOTES, ensure_ascii=False), encoding="utf-8")
    assert sc.load_notes(p) == NOTES


TIER_NOTES = {"version": 1, "areas": {}, "stations": {
    "TEPCO/a": {"tier": {"en": "x", "ja": "x"}, "series": "own", "engine_ids": ["ea"], "tier_code": "T1_measured"},
    "TEPCO/b": {"tier": {"en": "x", "ja": "x"}, "series": "own", "engine_ids": ["eb"], "tier_code": "T2_aggregate"},
    "KANSAI/c": {"tier": {"en": "x", "ja": "x"}, "series": "own", "engine_ids": ["ec"], "tier_code": "T3_proxy"},
    "KANSAI/d": {"tier": {"en": "x", "ja": "x"}, "series": "own", "engine_ids": ["ed"], "tier_code": None},
}}


def test_the_served_payload_carries_no_tier_unless_asked_and_then_one_per_register_station_on_the_register_basis():
    """grid-0.5.1 item 7 (Zetrach-Solution/power-grid-dt-history#735): the tier is a build option for internal-preview pages; every register station gets its own, and a station with none says so."""
    assert not any("vt" in s for s in sc.served_payload(TIER_NOTES, labels=LABELS)["stations"].values())
    got = {k: s["vt"] for k, s in sc.served_payload(TIER_NOTES, labels=LABELS, with_tier=True)["stations"].items()}
    assert got == {"TEPCO/a": "measured", "TEPCO/b": "aggregate", "KANSAI/c": "notyet", "KANSAI/d": "none"}      # not-yet-validated (a tier) and no tier (none) stay apart


def test_a_tier_the_card_does_not_know_or_a_station_without_the_field_stops_the_build():
    bad = {**TIER_NOTES, "stations": {"TEPCO/a": {**TIER_NOTES["stations"]["TEPCO/a"], "tier_code": "T9_new"}}}
    with pytest.raises(sc.NotesError, match="T9_new"):
        sc.served_payload(bad, labels=LABELS, with_tier=True)
    missing = {**TIER_NOTES, "stations": {"TEPCO/a": {k: v for k, v in TIER_NOTES["stations"]["TEPCO/a"].items() if k != "tier_code"}}}
    with pytest.raises(sc.NotesError, match="tier_code"):
        sc.served_payload(missing, labels=LABELS, with_tier=True)


def test_a_no_covariates_station_shows_the_flag_words_and_never_the_own_series_line():
    from dt.validate import tier_notes as T
    notes = copy.deepcopy(NOTES)
    notes["stations"]["TEPCO/nc"] = {"tier": t("blind estimate"), "series": "own", "engine_ids": ["e9"], "flag": T.NO_COVARIATES, "station_name": "No data"}
    for lang in ("en", "ja"):
        c = sc.card(notes, "TEPCO", "nc", lang)
        assert c["series_note"] == T.NO_COVARIATES[lang] and sc.draws_series(c), "the series is still drawn, with the flag words as its note"
        entry = sc.served_payload(notes, labels=LABELS)["stations"]["TEPCO/nc"]
        assert entry["note"][lang] == T.NO_COVARIATES[lang] and entry["file"], "served: the note is the flag words, so the page does not print its 'Series, own' line"
        own = LABELS[lang]["Series, own"]
        assert entry["note"][lang] != own and entry["note"][lang].startswith({"en": "No series of its own", "ja": "\u72ec\u81ea\u306e\u7cfb\u5217\u306a\u3057"}[lang])          # the Japanese flag begins with the own-series term and then says there is none
        assert lang == "ja" or own not in entry["note"][lang]
    own_en = sc.served_payload(notes, labels=LABELS)["stations"]["TEPCO/t1"]
    assert own_en["note"]["en"] is None, "an ordinary own series is still worded by the page's 'Series, own' item"

