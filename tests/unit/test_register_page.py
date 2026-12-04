"""The register page: rows from the hourly files, the copy loader, the extra-columns hook, and the checks that stop a wrong build."""
import pathlib

import numpy as np
import pytest

from dt.publish import hourly_export as he
from dt.publish import register_page as rp
from tests.unit.product_text_fixture import copy_text


def t(en):
    return {"en": en, "ja": en}


NOTES = {"stations": {
    "TEPCO/t1": {"tier": t("x"), "series": "own", "flag": None, "engine_ids": ["e1"], "station_name": "Tokyo A", "tier_code": "T1_measured"},
    "KANSAI/k1": {"tier": t("y"), "series": "shared", "flag": t("norm2 key collision"), "engine_ids": ["e2"], "shared_with_count": 1, "station_name": "Alpha"},
    "KANSAI/k2": {"tier": t("y"), "series": "not_available", "flag": t("norm2 key collision"), "engine_ids": ["e2"], "station_name": "Beta"},
}}


def _export(tmp_path):
    files = {}
    net = np.full(he.HOURS, 2.0)
    net[:876] = -1.0                                  # a tenth of the hours below zero
    block = he.station_block(np.stack([net, net + 1.0, np.ones(he.HOURS)], axis=1))
    for area, eid in (("TEPCO", "e1"), ("KANSAI", "e2")):
        p = he.station_path(area, eid)
        (tmp_path / p).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / p).write_bytes(block)
        files[p] = {"bytes": len(block)}
    return tmp_path, files


def test_a_row_carries_the_stable_id_the_basis_and_the_means_and_a_not_available_station_has_no_numbers(tmp_path):
    export, files = _export(tmp_path)
    table = rp.rows(NOTES, export, files)
    by = {r[0]: r for r in table}
    assert [r[0] for r in table] == ["KANSAI/k1", "KANSAI/k2", "TEPCO/t1"]
    assert by["TEPCO/t1"][:4] == ["TEPCO/t1", "TEPCO", "Tokyo A", "own"]
    assert by["TEPCO/t1"][4] == pytest.approx(1.7, abs=0.01) and by["TEPCO/t1"][5] == pytest.approx(1.0)
    assert by["KANSAI/k2"][4:] == [None, None, None]            # no mean values, no municipality


def test_a_file_the_manifest_does_not_list_stops(tmp_path):
    export, files = _export(tmp_path)
    files.pop(he.station_path("TEPCO", "e1"))
    with pytest.raises(SystemExit, match="not in the export's manifest"):
        rp.rows(NOTES, export, files)


def test_the_build_stops_when_the_row_count_is_not_the_published_headline(tmp_path):
    export, files = _export(tmp_path)
    table = rp.rows(NOTES, export, files)
    with pytest.raises(SystemExit, match="3 rows but key_numbers says 5968"):
        build(table, 5968)
    html = build(table, 3)
    assert "Tokyo A" in html and "__DATA_JSON__" not in html and "Internal preview" in html


def test_no_tier_flag_tier_code_or_engine_id_reaches_the_page_by_default(tmp_path):
    export, files = _export(tmp_path)
    html = build(rp.rows(NOTES, export, files), 3)
    for secret in ("T1_measured", "norm2", '"tier"', "engine", "tier_code", "calibration"):
        assert secret not in html


def test_the_extra_columns_hook_adds_a_column_only_when_given_and_rejects_ids_outside_the_register(tmp_path):
    export, files = _export(tmp_path)
    table = rp.rows(NOTES, export, files)
    extra = {"columns": [{"key": "g", "label": {"en": "Grade", "ja": "等級"}}], "values": {"TEPCO/t1": {"g": {"en": "close", "ja": "近い"}}}}  # cjk-ok: ja-ui
    assert '"extra":null' in build(table, 3)
    assert '"Grade"' in build(table, 3, extra=extra)
    with pytest.raises(SystemExit, match="not in the register"):
        build(table, 3, extra={**extra, "values": {"NOPE/x": {"g": "z"}}})
    with pytest.raises(SystemExit, match="en/ja label"):
        build(table, 3, extra={"columns": [{"key": "g", "label": {"en": "Grade"}}], "values": {}})


def build(table, headline, **kw):
    """build_html with the fixture copy: the page has no wording of its own."""
    return rp.build_html(table, headline, i18n=kw.pop("i18n", None) or fx(), **kw)


KNX = {"capture_fy2024": {"outside_10pct": {}}}


def _en(k):
    return {"Sort, options": "a · b · c · d", "Series values": "own · shared · none", "Filter, area": "Area: all · x area",
            "Count line": "Showing {shown} of {matching} ({kn:n} have an estimate)", "Sources, columns": "a · b · c · d · e"}.get(k, f"{k} text {{kn:n}}")


def _ja(k):
    return {"Sort, options": "あ・い・う・え", "Series values": "独自・共有・なし", "Filter, area": "エリア:すべて・〇〇エリア", "Sources, columns": "あ・い・う・え・お"}.get(k, f"ja-{k.replace(':', '').replace(',', '')} {{kn:n}}")  # cjk-ok: ja-ui


NL = chr(10)
COPY = copy_text([(k, _en(k)) for k in rp.EN_NEEDED] + [(n[0], f"line {a} {{kn:n}}") for a, n in rp.AREA_NAMES.items()],
                 [(k, _ja(k)) for k in rp.EN_NEEDED] + [(n[0], f"ja {a} {{kn:n}}") for a, n in rp.AREA_NAMES.items()])


def test_the_copy_loader_reads_both_languages_and_the_fill_takes_every_figure_from_key_numbers():
    copy = rp.load_copy(COPY)
    i18n, lines = rp.apply_copy(copy, {**KNX, "n": 7})
    assert i18n["en"]["title"] == "Title text 7" and i18n["ja"]["net"] == "ja-Column mean net flow 7"
    assert i18n["en"]["negnote"] == "Negative-demand note text 7 Negative-demand note, tail text 7"       # the base note, then the page's own sentence
    assert i18n["ja"]["negnote"] == "ja-Negative-demand note 7ja-Negative-demand note tail 7"
    assert lines["TEPCO"]["en"] == "Tokyo area: line TEPCO 7" and lines["TEPCO"]["ja"] == "ja TEPCO 7"


def test_the_copy_loader_stops_on_a_missing_item_and_the_fill_stops_on_a_zero_or_a_missing_key():
    with pytest.raises(SystemExit, match="lacks"):
        rp.load_copy(COPY.replace("| Title | Title text", "| Titel | Title text"))
    copy = rp.load_copy(COPY)
    with pytest.raises(SystemExit, match="is zero"):
        rp.apply_copy(copy, {**KNX, "n": 0})
    with pytest.raises(SystemExit, match="no 'n'"):
        rp.apply_copy(copy, {})


def test_the_register_page_carries_the_validation_and_source_lines_from_the_copy():
    i18n, _ = rp.apply_copy(rp.load_copy(COPY), {**KNX, "n": 7})
    assert i18n["en"]["vline"] == "Validation line text 7" and i18n["ja"]["sline"] == "ja-Source line 7"


def _data(html):
    import json
    return json.JSONDecoder().raw_decode(html.split("const DATA=", 1)[1])[0]


def test_the_series_basis_is_held_back_except_that_a_shared_series_is_marked_and_its_value_is_unchanged(tmp_path):
    export, files = _export(tmp_path)
    table = rp.rows(NOTES, export, files)
    html = build(table, 3)
    for held in ('"own"', "Own series", "Series basis"):
        assert held not in html
    assert _data(html)["basis"]["not_available"]["en"] == "none"                  # the cell of a row with no value says so (S4), never a bare dash
    rows = {r[0]: r for r in _data(html)["rows"]}
    assert rows["KANSAI/k1"][3] == "shared" and rows["TEPCO/t1"][3] == "" and rows["KANSAI/k2"][3] == ""
    assert rows["KANSAI/k1"][4] == {r[0]: r for r in table}["KANSAI/k1"][4]                    # the value is the series' own, unchanged
    assert _data(html)["basis"]["shared"]["en"]


def test_the_page_shows_no_total_so_no_series_is_counted_twice(tmp_path):
    export, files = _export(tmp_path)
    data = _data(build(rp.rows(NOTES, export, files), 3))
    assert not [k for k in data if "total" in k.lower() or "sum" in k.lower()]
    assert len(data["rows"]) == 3 and data["headline"] == 3                                      # a count of stations, not a sum of series


def test_the_served_data_scan_still_bites_when_an_extra_column_is_passed(tmp_path):
    export, files = _export(tmp_path)
    table = rp.rows(NOTES, export, files)
    harmless = {"columns": [{"key": "g", "label": {"en": "Grade", "ja": "等級"}}], "values": {"TEPCO/t1": {"g": {"en": "close", "ja": "近い"}}}}  # cjk-ok: ja-ui
    build(table, 3, extra=harmless)                                                      # fine on its own
    leaking = [list(r) for r in table]
    leaking[0][2] = 'tier_code x'
    with pytest.raises(SystemExit, match="must never be served"):
        build(leaking, 3, extra=harmless)
    carrying = {**harmless, "values": {"TEPCO/t1": {"g": {"en": "T1_measured", "ja": "x"}}}}
    with pytest.raises(SystemExit, match="must never be served"):
        build(table, 3, extra=carrying)


def fx():
    return rp.apply_copy(rp.load_copy(COPY), {**KNX, "n": 7})[0]


def test_the_page_has_no_wording_of_its_own_so_a_missing_copy_stops_the_build(tmp_path):
    export, files = _export(tmp_path)
    table = rp.rows(NOTES, export, files)
    with pytest.raises(SystemExit, match="#298"):
        rp.build_html(table, 3)
    with pytest.raises(SystemExit, match="copy file .* is missing"):
        rp.main(["--tier-notes", "x", "--export", "x", "--key-numbers", "x", "--out", str(tmp_path / "o.html"), "--copy", str(tmp_path / "none.md"), "--municipality", "x"])
    assert not hasattr(rp, "I18N") and not hasattr(rp, "BASIS")


def test_a_ruling_key_changes_nothing_a_tier_like_column_is_refused_either_way(tmp_path):
    export, files = _export(tmp_path)
    table = rp.rows(NOTES, export, files)
    col = {"columns": [{"key": "validation_tier", "label": {"en": "Validation tier", "ja": "x"}}], "values": {}}
    for extra in (col, {**col, "ruling": "D99"}, {**col, "ruling": "the project lead said yes"}):
        with pytest.raises(SystemExit, match="does not serve"):
            build(table, 3, extra=extra)


def test_the_count_line_keeps_its_two_browser_placeholders_and_fills_the_headline_from_key_numbers():
    i18n = fx()
    assert i18n["en"]["count"] == "Showing {shown} of {matching} (7 have an estimate)"
    assert "{kn" not in i18n["en"]["count"]


def test_a_row_with_no_series_shows_the_copys_words_not_a_dash():
    from pathlib import Path
    src = (Path(rp.__file__).parent / "register_page.template.html").read_text(encoding="utf-8")
    assert 'v===null?DATA.basis.not_available[LANG]' in src and 'v===null?"–"' not in src


def test_values_are_shown_to_three_significant_figures_by_one_shared_definition_on_every_page_that_shows_one():
    import re
    import subprocess

    from tests.unit.node_required import require_node
    node = require_node()
    pub = pathlib.Path(__file__).resolve().parents[2] / "dt" / "publish"
    text = (pub / "register_page.template.html").read_text(encoding="utf-8")
    assert text.count("__SIG_JS__") == 1 and not re.search(r"^const sig=", text, re.M)                   # the page keeps no copy of its own
    line = rp.sig_js().splitlines()[-1]
    assert line.startswith("const sig=")
    out = subprocess.run([node, "-"], input=line + '\nconsole.log(JSON.stringify([123.456,12.3456,0.123456,0,-4.5678,1234.5].map(sig)))', capture_output=True, text=True, encoding="utf-8")
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == '["123","12.3","0.123","0","-4.57","1230"]'


# grid-0.5.0 item 8: the register fits 1024 x 768 with the table above the fold.
TEMPLATE = (pathlib.Path(rp.__file__).parent / "register_page.template.html").read_text(encoding="utf-8")


def test_the_consistency_block_starts_collapsed_so_the_table_starts_above_the_fold():
    assert '<details class="cons" id="cons">' in TEMPLATE and "<details open" not in TEMPLATE


def test_the_long_headings_show_a_short_form_and_keep_the_full_text_as_the_tooltip():
    for full, short in (("muni", "muniShort"), ("net", "netShort"), ("pv", "pvShort")):
        assert f'title="\'+esc(T("{full}"))+\'" aria-label="\'+esc(T("{full}"))+\'">\'+esc(T("{short}"))' in TEMPLATE
    assert {"muniShort", "netShort", "pvShort"} <= set(fx()["en"]) and {"muniShort", "netShort", "pvShort"} <= set(fx()["ja"])


def test_the_fixed_column_widths_fit_the_one_thousand_pixel_page_with_room_for_extra_columns():
    import re
    widths = [int(x) for x in re.search(r"const COLS=\[([\d,]+)\]", TEMPLATE).group(1).split(",")]
    assert len(widths) == 5 and sum(widths) + 150 <= 1000 - 2 * 16        # the code column adds 150; the page is 1,000 wide with 16 px padding
    assert "table-layout:fixed" in TEMPLATE and "text-overflow:ellipsis" in TEMPLATE


def test_a_cell_that_may_be_cut_carries_its_full_text_as_a_tooltip():
    assert '<td title="\'+esc(nameTip(r))+\'">' in TEMPLATE                    # name, with the series mark
    assert '<td title="\'+esc(r[6]||T("munimpty"))+\'">' in TEMPLATE            # municipality, or the reason it is empty


def test_a_row_is_28_px_and_the_header_stays_sticky_with_a_shadow_once_the_table_scrolls():
    assert "padding:4px 8px" in TEMPLATE and ".reg td,.reg th{line-height:19px}" in TEMPLATE      # 19 + 8 + 1 px border = 28
    assert "position:sticky" in TEMPLATE and "#regwrap.scrolled th{box-shadow" in TEMPLATE and 'classList.toggle("scrolled"' in TEMPLATE


def test_the_count_line_is_hidden_when_nothing_matches_and_the_empty_line_says_it_alone():
    assert '$("count").hidden=!rows.length' in TEMPLATE


def test_the_table_is_sized_from_its_own_top_so_the_window_bottom_is_not_below_the_fold():
    import re
    import shutil
    import subprocess
    assert "calc(100vh" not in TEMPLATE
    assert 'addEventListener("resize",fitWrap)' in TEMPLATE and '"toggle",fitWrap' in TEMPLATE and "fitWrap();" in TEMPLATE      # recomputed on resize, on opening the block, on every render
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    fn = re.search(r"function fitWrap\(\)\{.*?\n", TEMPLATE).group(0)
    code = ("const st={};const w={getBoundingClientRect:()=>({top:348}),style:st};const $=()=>w;globalThis.window={scrollY:0};"
            "globalThis.innerHeight=768;" + fn + "fitWrap();const a=st.maxHeight;w.getBoundingClientRect=()=>({top:700});fitWrap();console.log(a+'|'+st.maxHeight)")
    out = subprocess.run([node, "-e", code], capture_output=True, text=True, check=True).stdout.strip()
    assert out == "404px|240px"                    # 768 - 348 - 16; never below the 240 px floor


def test_the_shared_series_mark_is_never_cut_off_and_the_tooltip_carries_it():
    assert '<span class="mut mk">' in TEMPLATE and ".nm .t{min-width:5em;overflow:hidden;text-overflow:ellipsis}" in TEMPLATE and ".nm .mk{min-width:0;overflow:hidden;text-overflow:ellipsis}" in TEMPLATE      # the name keeps a floor; the long English mark shrinks with an ellipsis, never to nothing
    assert 'r[2]+(r[3]?" ("+DATA.basis[r[3]][LANG]+")":"")' in TEMPLATE


def test_the_levels_note_is_the_copy_row_in_both_languages_and_sits_above_the_table_with_the_mean_columns():
    import json
    """grid-0.5.1 item 6 (Zetrach-Solution/power-grid-dt-history#733): the register says what levels outside Tokyo rest on, beside the mean columns, in the copy file's words."""
    root = pathlib.Path(__file__).resolve().parents[2]
    copy = rp.load_copy((root / rp.COPY_FILE).read_text(encoding="utf-8"))
    i18n, _ = rp.apply_copy(copy, json.loads((root / "docs" / "key_numbers.json").read_text(encoding="utf-8")))
    assert i18n["en"]["lvlnote"] == copy["en"]["Levels note"] and i18n["ja"]["lvlnote"] == copy["ja"]["Levels note"]
    assert "Tokyo" in i18n["en"]["lvlnote"] and "\u6771\u4eac" in i18n["ja"]["lvlnote"]
    tpl = (root / "dt" / "publish" / "register_page.template.html").read_text(encoding="utf-8")
    assert 'id="lvlnote"' in tpl and '$("lvlnote").textContent=T("lvlnote")' in tpl
    assert tpl.index('id="count"') < tpl.index('id="lvlnote"') < tpl.index('id="regwrap"')
