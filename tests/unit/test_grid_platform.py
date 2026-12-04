"""dt/publish/grid_platform.py: the arithmetic behind the page, the page's disclosure rules, and that it cannot start by itself."""
import json
import pathlib
import random
import re
import sys

import numpy as np
import pandas as pd
import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from dt.grid import jis_mesh  # noqa: E402
from dt.publish import grid_platform as g  # noqa: E402
from dt.publish import product_text  # noqa: E402

TEMPLATE = (REPO / "dt" / "publish" / "grid_platform.template.html").read_text(encoding="utf-8")
FORBIDDEN_WORDS = re.compile(r"proprietary|validation\.|occto|meti_|pv1_|examiner|flow_measured|lt_truth|is_lt_truth", re.I)


def _codes(level, n=300, seed=7):
    rnd = random.Random(seed)
    return sorted({jis_mesh.mesh_code(rnd.uniform(24.5, 45.4), rnd.uniform(123.0, 145.8), level) for _ in range(n)})


@pytest.mark.parametrize("level,digits", [(1, 4), (2, 6), (3, 8), (4, 9)])
def test_cell_centres_agree_with_the_mesh_arithmetic_at_every_level(level, digits):
    codes = _codes(level)
    assert all(len(c) == digits for c in codes)
    lon, lat = g.centres(codes)
    for c, x, y in zip(codes, lon, lat, strict=False):
        la0, la1, lo0, lo1 = jis_mesh.mesh_bounds(c)
        assert (lo0 + lo1) / 2 == pytest.approx(x, abs=1e-9) and (la0 + la1) / 2 == pytest.approx(y, abs=1e-9), c


def _cells(n=400, seed=3):
    rnd = random.Random(seed)
    codes = sorted({jis_mesh.mesh_code(rnd.uniform(33.0, 36.5), rnd.uniform(134.0, 137.5), 4) for _ in range(n)})
    return pd.DataFrame({"code": codes, "res": [rnd.uniform(0, 900) for _ in codes], "com": [rnd.uniform(0, 400) for _ in codes]})


def test_coarser_levels_are_the_exact_sums_of_the_cells_inside_them():
    cells = _cells()
    lv = g.aggregate_levels(cells)
    assert sorted(lv) == [1, 2, 3, 4]
    for level, f in lv.items():
        assert f["res"].sum() == pytest.approx(cells["res"].sum()) and f["com"].sum() == pytest.approx(cells["com"].sum()), level
        assert f["code"].is_unique and list(f["code"]) == sorted(f["code"])
    assert len(lv[4]) == len(cells) and len(lv[3]) <= len(lv[4]) and len(lv[1]) < len(lv[2]) <= len(lv[3])
    # one 1 km value, checked by hand
    parent = cells["code"].iloc[0][:8]
    inside = cells[cells["code"].str.startswith(parent)]
    row = lv[3][lv[3]["code"] == parent].iloc[0]
    assert row["res"] == pytest.approx(inside["res"].sum())


def test_packed_columns_round_trip_and_are_smaller_than_the_raw_floats():
    a, b = np.arange(1000, dtype=float) * 1.5, np.linspace(0, 9, 1000)
    text = g.pack(a, b)
    back = g.unpack(text, 2)
    assert np.allclose(back[0], a.astype("f4")) and np.allclose(back[1], b.astype("f4"))
    assert len(text) < 1000 * 4 * 2 * 4 / 3                                   # smaller than base64 of the raw bytes


def _stations():
    return pd.DataFrame({"utility": ["A", "A", "B", "B"], "station_id": ["1", "2", "3", "4"],
                         "lon": [135.0, 135.1, None, 136.0], "lat": [35.0, 35.1, None, 36.0],
                         "register_kw": [100.0, None, 300.0, 50.0], "grid_kw": [110.0, 20.0, None, 40.0],
                         "grid_res_kw": [80.0, 15.0, None, 30.0], "grid_com_kw": [30.0, 5.0, None, 10.0],
                         "bridged": [1, 1, 0, 0]})


def test_figures_are_computed_from_the_data_and_the_headline_is_only_passed_through():
    fig = g.figures(_cells(50), _stations(), headline=5968)
    assert fig["headline_stations"] == 5968
    assert (fig["grid_rollup_stations"], fig["matched"]) == (3, 2) and "register_rows" not in fig      # the register table's row count is not shown
    assert (fig["register_only"], fig["grid_only"], fig["without_location"]) == (1, 1, 1)
    assert fig["register_total_mw"] == pytest.approx(0.45) and fig["grid_rollup_total_mw"] == pytest.approx(0.17)
    assert fig["moved_mw"] == pytest.approx((10 + 10) / 2000.0)


def test_the_engine_id_station_count_is_never_shown():
    g.assert_no_engine_id_count(TEMPLATE, {"grid_rollup_stations": 6095, "matched": 6077})
    with pytest.raises(SystemExit):
        g.assert_no_engine_id_count("<td>6,270</td>", {})
    with pytest.raises(SystemExit):
        g.assert_no_engine_id_count("const n=6270", {})
    for key in ("grid_rollup_stations", "matched", "register_only", "grid_only"):
        with pytest.raises(SystemExit):
            g.assert_no_engine_id_count(TEMPLATE, {key: 6270})
    g.assert_no_engine_id_count(TEMPLATE, {"cells_with_pv": 6270})          # a count of cells is not a station count


def test_no_internal_station_count_is_typed_into_the_template_and_the_guard_bites_on_each():
    for count in (6378, 6270, 6105, 6095):
        for text in (str(count), f"{count:,}"):
            assert text not in TEMPLATE, text
            with pytest.raises(SystemExit):
                g.assert_no_engine_id_count(f"<td>{text}</td>", {})


def test_the_figure_guard_stops_6105_everywhere_and_6095_outside_the_roll_up_row_and_lets_the_roll_up_row_through():
    for key in ("headline_stations", "matched", "register_only", "bridge_denominator"):
        with pytest.raises(SystemExit):
            g.assert_no_engine_id_count(TEMPLATE, {key: 6105})
    for key in ("headline_stations", "register_only", "without_location_stations"):
        with pytest.raises(SystemExit):
            g.assert_no_engine_id_count(TEMPLATE, {key: 6095})                   # a roll-up count as the headline or elsewhere
    g.assert_no_engine_id_count(TEMPLATE, {"grid_rollup_stations": 6095, "matched": 6095, "bridge_denominator": 6095, "bridged_to_register": 6095})
    g.assert_no_engine_id_count(TEMPLATE, {"cells_with_pv": 6105})                # a count of cells is not a station count


def test_the_status_bar_shows_no_station_count_and_the_roll_up_note_names_its_basis():
    line = next(ln for ln in TEMPLATE.splitlines() if "$('cellcount').textContent=T('status')(" in ln)
    assert "grid_rollup_stations" not in line and "headline_stations" not in line
    status = [ln for ln in TEMPLATE.splitlines() if "status:b=>" in ln]
    assert len(status) == 2 and not any("substations" in ln or "\u914d\u5909" in ln or "配変" in ln for ln in status)  # cjk-ok: ja-ui
    assert "service-area polygon received grid cells" in TEMPLATE and "rollNote" in TEMPLATE


def test_digit_runs_that_base64_and_coordinates_hold_by_chance_do_not_stop_a_build():
    rows = [[136.62701, 35.6270, "A", "1", 6270.0, 6270.4]]
    packed = g.pack(np.array([1.0, 2.0]), np.array([3.0, 4.0]))
    page = json.dumps({"stations": rows, "cols": packed + "XX6270YY"})
    assert "6270" in page
    g.assert_no_engine_id_count(TEMPLATE, g.figures(_cells(20), _stations(), headline=5968))     # what main() checks


def test_the_share_of_the_grid_stations_that_are_also_in_the_register_is_computed():
    fig = g.figures(_cells(20), _stations(), headline=5968)
    assert fig["matched_pct_of_grid"] == pytest.approx(round(100.0 * 2 / 3, 1))


def test_the_bridge_to_a_register_key_is_its_own_figure_and_not_the_allocation_match():
    fig = g.figures(_cells(20), _stations(), headline=5968)
    # grid stations are rows 1, 2 and 4; rows 1 and 2 are bridged, row 4 is not
    assert fig["bridged_to_register"] == 2 and fig["bridged_pct_of_grid"] == pytest.approx(round(100.0 * 2 / 3, 1))


def test_the_bridge_row_and_the_roll_up_row_count_the_same_stations():
    """The bridge is counted over the roll-up stations, and the page says so: the denominator it shows is the roll-up row's count
    (the label and the denominator disagreed once, 6,095 against 6,105)."""
    fig = g.figures(_cells(20), _stations(), headline=5968)
    assert fig["bridge_denominator"] == fig["grid_rollup_stations"]
    assert fig["bridged_to_register"] <= fig["bridge_denominator"]
    cell = re.search(r"fmt\(F\.bridged_to_register\)[^,]*F\.(\w+)\)", TEMPLATE)
    assert cell and cell.group(1) == "bridge_denominator"                  # the bridge cell shows that denominator
    assert "const v=[F.headline_stations,F.grid_rollup_stations," in TEMPLATE     # the roll-up row shows the roll-up count
    assert "crosswalk basis" not in TEMPLATE and "対応表基準" not in TEMPLATE      # the roll-up count is not the crosswalk basis (6,105); cjk-ok: ja-ui


def test_the_map_follows_its_container_when_the_layout_settles_late():
    assert "new ResizeObserver(()=>map.resize()).observe($('map'))" in TEMPLATE


def test_stations_without_a_location_are_left_off_the_map_payload():
    rows = g.stations_payload(_stations())
    assert len(rows) == 3 and [r[3] for r in rows] == ["1", "2", "4"]
    assert rows[1][4] is None and rows[2][5] == 40.0
    assert rows[0][6:] == [80.0, 30.0] and rows[2][6:] == [30.0, 10.0]          # the residential and commercial split of the roll-up
    assert all(len(r) == 8 for r in rows)


def test_the_station_query_reads_the_split_from_the_roll_up_table_and_adds_no_table():
    assert "w.pv_res_kw" in g.STATIONS_SQL and "w.pv_com_kw" in g.STATIONS_SQL


def test_the_public_view_has_one_substation_value_and_the_internal_flag_gates_everything_else():
    assert "const INTERNAL=__INTERNAL__;" in TEMPLATE                                    # fixed when the file is built, not by the address
    assert "mode=INTERNAL?'register':'grid'" in TEMPLATE                                 # the public value is the area-weighted roll-up
    assert 'class="int" data-i="stValue"' in TEMPLATE and '<div class="seg int" id="mode">' in TEMPLATE
    assert '<div class="int">\n    <h2 data-i="counts"></h2>\n    <table id="fig">' in TEMPLATE      # the counts table is internal
    assert "if(INTERNAL)document.querySelectorAll('[data-t]')" in TEMPLATE               # the hints that name tables stay internal
    assert "if(!INTERNAL)ST=ST.filter(s=>s.grid!=null)" in TEMPLATE
    css = TEMPLATE[TEMPLATE.index(".int{display:none}"):][:120]
    assert "body.internal .int{display:block}" in css and "body.internal .seg.int{display:flex}" in css


def test_the_public_tooltip_and_click_box_name_no_table_and_show_the_split():
    tip = TEMPLATE[TEMPLATE.index("function tooltip(info)"):TEMPLATE.index("function showStation")]
    pub = tip[tip.index("if(!INTERNAL)return"):].splitlines()[0]
    assert "T('cap')" in pub and "T('reg')" not in pub and "canonical" not in pub
    box = TEMPLATE[TEMPLATE.index("function showStation"):][:900]
    pub_box = box[box.index("if(!INTERNAL)"):box.index("return;}")]
    assert "T('cap')" in pub_box and "T('res')" in pub_box and "T('com')" in pub_box
    assert "canonical" not in pub_box and "grid." not in pub_box and "T('reg')" not in pub_box


def test_the_panel_title_is_the_question_in_both_languages_and_the_flows_line_replaces_the_flows_heading():
    assert not re.search(r"\btitle:'", TEMPLATE) and "I18N.en.title=DATA.meta.title.en;I18N.ja.title=DATA.meta.title.ja;" in TEMPLATE       # the title is the copy file's row, not a string of the template's own
    copy = REPO / "docs" / "product" / "copy" / "grid-page.md"
    if copy.is_file():
        text = copy.read_text(encoding="utf-8")
        assert re.search(r"^\| Title \(`title`\) \| Where is the solar PV, and how much is behind each substation\? \|$", text, re.M)      # the question, in English
        assert product_text.parse(text).ja["Title (`title`)"].startswith("\u914d\u96fb\u7528\u5909\u96fb\u6240(\u914d\u5909)\u3054\u3068\u306e\u592a\u967d\u5149\u306e\u8a8d\u5b9a\u5bb9\u91cf(FIT)")                      # the Japanese spells the substation term out at its first mention
    assert TEMPLATE.count("flowsLine:'") == 2 and 'data-i="flows"' not in TEMPLATE and "flowsNote" not in TEMPLATE
    assert "Coming in a later grid release" not in TEMPLATE and "This map shows certified PV capacity only." in TEMPLATE      # the copy file's line (grid-0.2.1)
    assert "counts:'Nationwide counts and totals'" in TEMPLATE and "counts:'全国の件数と合計'" in TEMPLATE  # cjk-ok: ja-ui
    assert TEMPLATE.count("headline:'") == 0 and TEMPLATE.count("cap:'") == 2                  # no count heading: the page leads with its question (W1)


def test_the_glossary_has_the_term_the_japanese_title_uses_before_the_title_does():
    gloss = (pathlib.Path(__file__).resolve().parents[2] / "docs" / "GLOSSARY.md").read_text(encoding="utf-8")
    assert "認定容量" in gloss and "配変" in gloss  # cjk-ok: source-term
    assert "認定容量" in TEMPLATE  # cjk-ok: ja-ui


def test_the_public_split_comes_only_from_the_roll_up_columns_and_is_never_derived():
    src = (pathlib.Path(__file__).resolve().parents[2] / "dt" / "publish" / "grid_platform.py").read_text(encoding="utf-8")
    assert "w.pv_res_kw AS grid_res_kw" in src and "w.pv_com_kw AS grid_com_kw" in src
    # the payload row takes the two columns as they are; a missing one stays missing and is not filled from the total
    rows = g.stations_payload(pd.DataFrame({"utility": ["A"], "station_id": ["1"], "lon": [135.0], "lat": [35.0], "register_kw": [100.0],
                                            "grid_kw": [110.0], "grid_res_kw": [None], "grid_com_kw": [None], "bridged": [1]}))
    assert rows[0][5] == 110.0 and rows[0][6] is None and rows[0][7] is None
    rows = g.stations_payload(_stations())
    assert [(r[6], r[7]) for r in rows] == [(80.0, 30.0), (15.0, 5.0), (30.0, 10.0)]          # exactly the fixture's columns
    for text in (src, TEMPLATE):                                  # no constant ratio anywhere that could stand in for a split
        assert not re.search(r"\*\s*0\.[37]\b|\b0\.[37]\s*\*|\*\s*(?:70|30)\s*/\s*100", text)
    assert "res:r[6],com:r[7]" in TEMPLATE and TEMPLATE.count("r[6]") == 1 and TEMPLATE.count("r[7]") == 1


def test_the_public_view_renders_no_station_count_but_the_headline():
    assert "if(INTERNAL){const v=[F.headline_stations," in TEMPLATE                          # the counts table is not built in the public view
    for key in ("status:b=>", "zoom:(s,z)=>"):
        for ln in (ln for ln in TEMPLATE.splitlines() if key in ln):
            assert "ST.length" not in ln and "stations" not in ln.lower()                  # the status bar and the zoom note carry no station count
    tip = TEMPLATE[TEMPLATE.index("function tooltip(info)"):TEMPLATE.index("function showStation")]
    assert "ST.length" not in tip and "figures" not in tip.lower()
    assert "$('hlSentence').textContent=DATA.meta.headlineSentence[LANG]" in TEMPLATE        # the published headline reaches the page only inside the copy file's sentence
    assert "hlNum" not in TEMPLATE and "hlLab" not in TEMPLATE


def _realistic_data():
    """A payload with every internal figure set to a value that must never reach the public file's bytes."""
    fig = {"headline_stations": 5968, "grid_rollup_stations": 6095, "matched": 6095, "matched_pct_of_grid": 100.0,
           "bridged_to_register": 6039, "bridge_denominator": 6095, "bridged_pct_of_grid": 99.1, "register_only": 10, "grid_only": 0,
           "cells_with_pv": 581339, "cells_total_mw": 66663.5, "register_total_mw": 66663.6, "grid_rollup_total_mw": 66663.5,
           "moved_mw": 3141.5, "without_location": 6270, "crosswalk_basis": 6105, "register_rows": 6378}
    rows = [[135.1, 35.0, "KANSAI", "s1", 123.4, 110.0, 80.0, 30.0], [135.2, 35.1, "KANSAI", "s2", 55.5, None, None, None],
            [135.3, 35.2, "CHUBU", "s3", None, 20.0, 15.0, 5.0]]
    return {"meta": {"source": "x", "source_ja": "y", "generated": "t", "banner": g.BANNER, **LINES}, "figures": fig,
            "levels": [{"level": 4, "size_m": 500, "n": 3, "cols": "AAAA"}], "stations": rows}


VENDOR = {"deckjs": "/*deck*/", "mlbjs": "/*mlb*/", "mlbcss": "/*css*/"}


def test_the_public_files_bytes_carry_no_internal_rung_figure_table_name_or_register_value():
    data = _realistic_data()
    pub = g.build_html(TEMPLATE, VENDOR, g.public_data(data), internal=False)
    raw = pub.encode("utf-8")
    assert g.find_internal_rungs(pub) == []                                            # 6,378 / 6,270 / 6,105 / 6,095 / 6,039, plain or comma-grouped
    assert g.find_internal_rungs(g.build_html(TEMPLATE, VENDOR, data, internal=True)) != []          # and the guard does bite on the internal file
    for key in data["figures"]:
        if key != "headline_stations":
            assert ('"' + key + '"').encode() not in raw, key                          # not even the name of an internal figure
    for word in ("canonical.substation_pv", "grid.substation_pv_area_weighted", "123.4", "55.5"):
        assert word.encode() not in raw, word                                           # no table name, no hint key, no register value
    assert b'"headline_stations":5968' in raw and b"const INTERNAL=false;" in raw and b"const INT_TIPS={en:{},ja:{}};" in raw
    assert b'"s2"' not in raw                                                             # a station with no roll-up row is not carried


def test_the_rung_finder_bites_on_each_form_and_ignores_chance_digits_coordinates_and_packed_columns():
    for n in (6378, 6270, 6105, 6095, 6039):
        for text in (f"<td>{n}</td>", f"<td>{n // 1000},{n % 1000:03d}</td>", f'"matched":{n},"x":1', f"of {n} stations"):
            assert g.find_internal_rungs(text) == [n], text
    assert g.find_internal_rungs('"cols":"AAA6270BBB6105CC"') == []                    # digits inside the packed columns are chance
    for text in ("136.6095", "35.62700", "x 16270 y", "6,0955", "kW 6095.2", "id 26105", "lG=6378e3;", "r=6378E3"):
        assert g.find_internal_rungs(text) == [], text                                 # a longer number, a fraction, a coordinate
    assert g.find_internal_rungs("5,968 substations") == []                            # the published headline is not an internal rung


def test_the_internal_page_has_no_version_in_its_name_and_is_on_the_allowlist():
    assert g.INTERNAL_PAGE == "grid_platform_internal.html" and "_v" not in g.INTERNAL_PAGE


def test_the_internal_file_carries_the_validation_view_and_the_hints():
    data = _realistic_data()
    internal = g.build_html(TEMPLATE, VENDOR, data, internal=True)
    assert "const INTERNAL=true;" in internal and "grid.substation_pv_area_weighted" in internal and '"grid_rollup_stations":6095' in internal
    assert "/*INTERNAL_BEGIN*/" in internal and '"s2"' in internal


def test_the_public_file_names_no_database_container_or_source_label_but_the_internal_file_and_the_sidecar_keep_them():
    data = _realistic_data()
    data["meta"].update({"container": "pgdt-db", "source": "pgdt-db", "source_ja": "pgdt-db"})
    pub = g.public_data(data)
    assert sorted(pub["meta"]) == sorted(g.PUBLIC_META) and "pgdt-db" not in json.dumps(pub)
    html = g.build_html(TEMPLATE, VENDOR, pub, internal=False)
    assert "pgdt-db" not in html and '"container"' not in html
    assert '"container":"pgdt-db"' in g.build_html(TEMPLATE, VENDOR, data, internal=True)        # the internal file keeps what the validator uses


def test_public_data_keeps_the_roll_up_split_and_drops_the_register_value_but_not_the_row_shape():
    pub = g.public_data(_realistic_data())
    assert list(pub["figures"]) == ["headline_stations"] and len(pub["stations"]) == 2
    assert all(len(r) == 8 and r[4] is None for r in pub["stations"])
    assert [(r[5], r[6], r[7]) for r in pub["stations"]] == [(110.0, 80.0, 30.0), (20.0, 15.0, 5.0)]


def test_the_public_build_still_passes_the_forbidden_word_and_placeholder_checks():
    pub = g.build_html(TEMPLATE, VENDOR, g.public_data(_realistic_data()), internal=False)
    assert not FORBIDDEN_WORDS.search(pub) and "__INTERNAL__" not in pub and "INTERNAL_BEGIN" not in pub


def test_two_legends_one_for_the_cells_with_the_level_max_and_one_for_the_substations_both_log_and_a_capacity_not_flow_line():
    assert 'id="zoomnote"' in TEMPLATE and 'id="legc"' in TEMPLATE and 'id="lc1"' in TEMPLATE and 'id="legst"' in TEMPLATE and 'id="leg"' in TEMPLATE
    assert TEMPLATE.index('id="legc"') < TEMPLATE.index('id="legst"') < TEMPLATE.index('data-i="legNote"')     # cells, then substations, then the one line
    assert TEMPLATE.count("log scale") == 2 and TEMPLATE.count("対数目盛") == 2                  # the cell title and the substation title, in each language; cjk-ok: ja-ui
    assert "$('lc1').textContent=L?fmt(L.max)" in TEMPLATE                                        # the cell legend shows the current level's maximum
    assert "legNote:'Certified capacity includes approved facilities not yet built; it is not installed capacity. Nor is it generation, demand or flow.'" in TEMPLATE
    assert "legNote:'認定容量には、認定済みでまだ建設されていない設備も含まれます。導入容量ではありません。発電量・需要・潮流でもありません。'" in TEMPLATE  # cjk-ok: ja-ui
    assert "$('legc').style.background=RAMP_CSS" in TEMPLATE


def _node_fn(names, body):
    import shutil
    import subprocess
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    src = []
    for n in names:
        i = TEMPLATE.index("function " + n + "(")
        j = TEMPLATE.index("\n", i)
        src.append(TEMPLATE[i:j])
    return subprocess.run([node, "-e", "\n".join(src) + "\n" + body], capture_output=True, text=True, check=True).stdout


def test_the_viewport_cut_keeps_exactly_the_cells_inside_the_window_and_a_pan_inside_it_redraws_nothing():
    out = _node_fn(["cullWindow", "insideWindow", "cullIndices"], """
const pos=new Float32Array(3*100);for(let i=0;i<100;i++){pos[3*i]=i;pos[3*i+1]=0;}
const b={west:40,east:60,south:-1,north:1};const win=cullWindow(b);
const idx=Array.from(cullIndices(pos,100,win));
const want=[];for(let i=0;i<100;i++)if(i>=win[0]&&i<=win[1])want.push(i);
process.stdout.write(JSON.stringify({win,ok:JSON.stringify(idx)===JSON.stringify(want),n:idx.length,
  inside:insideWindow({west:45,east:65,south:-1,north:1},win),outside:insideWindow({west:25,east:45,south:-1,north:1},win)}));""")
    r = json.loads(out)
    assert r["win"] == [30, 70, -2, 2] and r["ok"] and r["n"] == 41
    assert r["inside"] is True and r["outside"] is False                              # a small pan stays in the window; a big one cuts again


def test_only_the_two_finest_levels_are_cut_and_the_cell_hover_maps_back_to_the_full_index():
    assert "if(li<2){cellIdx=null;" in TEMPLATE and "cellIdx=CULL.idx;return CULL.dataObj;" in TEMPLATE
    assert "i=cellIdx?cellIdx[info.index]:info.index" in TEMPLATE
    assert "map.on('moveend',()=>{if(needsRebuild())refresh();else zoomNote();});" in TEMPLATE
    assert "map.on('zoomend',refresh)" not in TEMPLATE and "fadeDuration:0" in TEMPLATE


LINES = {"title": {"en": "T", "ja": "T"}, "headlineSentence": {"en": "H", "ja": "H"}, "sourceLine": {"en": "S", "ja": "S"},
         "legRescale": {"en": "R", "ja": "R"}, "tiles": {"en": "Tiles.", "ja": "Tiles."}, "ui": {"ctlZoomIn": {"en": "Zoom in", "ja": "JA zoom in"}, "ctlZoomOut": {"en": "Zoom out", "ja": "JA zoom out"}, "ctlCompass": {"en": "North", "ja": "JA north"}, "ctlCredits": {"en": "Credits", "ja": "JA credits"}, "ctlMap": {"en": "Map", "ja": "JA map"}, "failed": {"en": "Failed", "ja": "JA failed"}, "error": {"en": "Could not start:", "ja": "JA could not start:"}, "figNote": {"en": "Fig note", "ja": "JA fig note"}}}
COPY = '''| Key | EN |
|---|---|
| Title (`title`) | The page title. |
| Headline sentence (`headline`) | Certified PV capacity behind {kn:stations.headline} substations. |
| Source line (`source`) | Source: {source}, municipality data {fit_city_month}, file saved {fit_facility_saved}, retrieved {fit_facility_retrieved}, read {read}. Built {built}. |
| Legend, rescale note (`legRescale`) | The cell colours rescale. |
| Tile line (`tiles`) | Tiles from a third party. |
| Map control, zoom in | Zoom in |
| Map control, zoom out | Zoom out |
| Map control, reset bearing | North |
| Map control, credits | Credits |
| Map control, map label | Map |
| Status line, failed | Failed |
| Failure line | Could not start: |
| Figure note | A published figure is the headline. |


JA UI copy:

```text
| Title (`title`) | JA title |
| Headline sentence (`headline`) | JA {kn:stations.headline} |
| Source line (`source`) | JA {source} {fit_city_month} {fit_facility_saved} {fit_facility_retrieved} {read} {built} |
| Legend, rescale note (`legRescale`) | JA rescale |
| Tile line (`tiles`) | JA tiles |
| Map control, zoom in | JA zoom in |
| Map control, zoom out | JA zoom out |
| Map control, reset bearing | JA north |
| Map control, credits | JA credits |
| Map control, map label | JA map |
| Status line, failed | JA failed |
| Failure line | JA could not start: |
| Figure note | JA fig note |
```
'''


def _built():
    data = {"meta": {"source": "x", "generated": "t", "banner": g.BANNER, **LINES}, "figures": {}, "levels": [], "stations": []}
    vendor = {"deckjs": "/*deck*/", "mlbjs": "/*mlb*/", "mlbcss": "/*css*/"}
    return g.build_html(TEMPLATE, vendor, data), data


def test_the_page_carries_the_banner_the_data_and_no_unfilled_placeholder():
    html, data = _built()
    assert json.dumps(g.BANNER) in html and json.dumps(g.BANNER_JA, ensure_ascii=False) in html
    from dt.publish import register_page as rp
    assert g.BANNER == rp.BANNER["en"] and g.BANNER_JA == rp.BANNER["ja"]                 # one banner for every page; no second, page-specific one (W3)
    assert "preview" not in TEMPLATE.split("const I18N")[0].split('<div id="panel">')[1] and "Internal demo" not in TEMPLATE
    assert "__INTERNAL__" not in html and "__DATA__" not in html and "__BANNER_JSON__" not in html and "__BANNER_JA_JSON__" not in html and "__MLBJS__" not in html
    assert json.dumps(data, separators=(",", ":")) in html
    assert html.count("/*deck*/") == 1 and html.count("/*mlb*/") == 1


def test_nothing_that_is_forbidden_to_a_public_page_is_named_in_the_template_or_the_queries():
    html, _ = _built()
    assert not FORBIDDEN_WORDS.search(html), FORBIDDEN_WORDS.search(html).group(0)
    for sql in (g.CELLS_SQL, g.STATIONS_SQL):
        assert not FORBIDDEN_WORDS.search(sql), sql
        assert "select *" not in sql.lower() and "order by" in sql.lower()
    tables = set(re.findall(r"(?:FROM|JOIN)\s+([a-z_]+\.[a-z_0-9]+)", g.CELLS_SQL + g.STATIONS_SQL))
    assert tables == {"grid.pv_capacity_cell", "grid.substation_pv_area_weighted", "canonical.substation_pv", "lab_data.substation_master",
                      "grid.crosswalk_substation"}


def test_the_tool_has_a_help_that_touches_nothing_and_refuses_to_run_without_a_target(monkeypatch):
    monkeypatch.delenv("DT_DB_CONTAINER", raising=False)
    with pytest.raises(SystemExit) as e:
        g.main(["--help"])
    assert e.value.code == 0
    with pytest.raises(SystemExit) as e:
        g.main([])
    assert "DT_DB_CONTAINER" in str(e.value) and "no default" in str(e.value)


def _vendor_texts():
    d = REPO / "output" / "vendor"
    return {fn: (d / fn).read_text(encoding="utf-8") for _, fn in g.VENDOR_FILES}


def test_the_vendored_libraries_are_the_pinned_files_and_plain_library_text():
    texts = _vendor_texts()
    g.check_vendor(texts)                                                  # hashes equal the pins, nothing forbidden inside
    assert set(g.VENDOR_SHA256) == {fn for _, fn in g.VENDOR_FILES}
    assert texts["deckgl.min.js"].lstrip().startswith("(function webpackUniversalModuleDefinition")
    assert texts["maplibre.js"].lstrip().startswith("/* MapLibre GL JS is licensed under the 3-Clause BSD License")
    assert max(len(l) for l in texts["maplibre.js"].split("\n")) > 10000        # minified, not readable project code


def test_a_changed_vendor_file_is_refused_even_if_it_only_adds_a_digit_run_or_a_forbidden_word():
    texts = _vendor_texts()
    for name in texts:
        for extra in ("\n/* 6270 */", "\n/* proprietary.sm_catalog */", " "):
            bad = dict(texts)
            bad[name] = texts[name] + extra
            with pytest.raises(SystemExit):
                g.check_vendor(bad)


def test_every_start_view_has_a_label_in_both_languages():
    import re
    views = re.findall(r"(\w+):\{c:\[[\d.]+,[\d.]+\],z:[\d.]+\}", TEMPLATE)
    assert set(views) == {"japan", "kanto", "chubu", "kansai", "kyushu"}
    for v in views:
        key = "v" + v[0].upper() + v[1:]
        assert TEMPLATE.count(key + ":'") == 2, key                      # one English and one Japanese label


def _view_chosen_by(query):
    """Run the template's own start-view lines in node, with a fake location, and return the view it picks."""
    import shutil
    import subprocess
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    lines = [ln for ln in TEMPLATE.splitlines() if ln.startswith(("const VIEWS=", "let VIEW=", "{const m=/[?&]view="))]
    assert len(lines) == 3, lines
    script = "const location={search:%s};\n%s\nprocess.stdout.write(VIEW);" % (json.dumps(query), "\n".join(lines))  # noqa: UP031  (a JavaScript template: every brace would double in an f-string)
    return subprocess.run([node, "-e", script], capture_output=True, text=True, check=True).stdout


def test_a_link_with_a_name_that_is_not_a_view_falls_back_to_the_default_view():
    assert _view_chosen_by("?view=japan") == "japan"
    for bad in ("constructor", "toString", "__proto__", "hasOwnProperty", "valueOf", "nowhere", ""):
        assert _view_chosen_by("?view=" + bad) == "kansai", bad


def test_main_writes_the_public_file_the_internal_file_and_the_sidecar_and_refuses_a_public_file_that_carries_an_internal_count(tmp_path, monkeypatch):
    (tmp_path / "output" / "vendor").mkdir(parents=True)
    (tmp_path / "docs").mkdir()
    for _, fn in g.VENDOR_FILES:
        (tmp_path / "output" / "vendor" / fn).write_text("/*" + fn + "*/", encoding="utf-8")
    (tmp_path / "docs" / "key_numbers.json").write_text(json.dumps({"stations": {"headline": 5968}}), encoding="utf-8")
    (tmp_path / "docs" / "product" / "copy").mkdir(parents=True)
    (tmp_path / g.COPY_FILE).write_text(COPY, encoding="utf-8")
    (tmp_path / g.SOURCES_FILE).write_text((pathlib.Path(__file__).resolve().parents[2] / g.SOURCES_FILE).read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setattr(g, "ROOT", tmp_path)
    monkeypatch.setattr(g, "check_vendor", lambda texts: None)                     # the pinned hashes are tested on their own
    monkeypatch.setattr(g, "load_cells", lambda: _cells(60))
    monkeypatch.setattr(g, "load_stations", _stations)
    monkeypatch.setenv("DT_DB_CONTAINER", "pgdt_test")
    out = tmp_path / "out" / "grid_platform.html"
    assert g.main(["--out", str(out), "--source-label", "live x", "--source-label-ja", "本番 x"]) == 0  # cjk-ok: ja-ui
    internal, side = out.with_name(g.INTERNAL_PAGE), out.with_name("grid_platform_figures.json")
    pub_text, int_text = out.read_text(encoding="utf-8"), internal.read_text(encoding="utf-8")
    assert "const INTERNAL=false;" in pub_text and "const INTERNAL=true;" in int_text          # one template, two builds
    assert '"headline_stations":5968' in pub_text and '"grid_rollup_stations":' not in pub_text   # the public payload carries the headline only
    assert '"grid_rollup_stations":3' in int_text and "live x" in int_text                                                  # the internal file keeps the source label
    assert "live x" not in pub_text and "本番 x" not in pub_text and "pgdt_test" not in pub_text and '"container"' not in pub_text   # the public file carries neither the label nor the container name; cjk-ok: ja-ui
    figures = json.loads(side.read_text(encoding="utf-8"))
    assert figures["figures"]["headline_stations"] == 5968 and figures["meta"]["source"] == "live x"
    assert figures["figures"]["grid_rollup_stations"] == 3                                    # computed from the stubbed stations
    # a public file that would carry an internal count is not written at all, and neither is the internal one
    monkeypatch.setattr(g, "find_internal_rungs", lambda text: [6270])
    out2 = tmp_path / "out2" / "grid_platform.html"
    with pytest.raises(SystemExit, match="internal counts"):
        g.main(["--out", str(out2)])
    assert not out2.exists() and not out2.with_name(g.INTERNAL_PAGE).exists()


def test_the_counts_table_rows_say_certified_pv_capacity_with_fit_written_once_per_row_in_both_languages():
    en = ("'Cells with certified PV capacity (500 m)','Certified PV capacity (FIT) on cells (MW)',"
          "'Certified PV capacity (FIT) in register allocation (MW)','Certified PV capacity (FIT) in grid roll-up (MW)'")
    ja = ("'太陽光の認定容量があるメッシュ数(500 m)','メッシュ上の太陽光の認定容量(FIT、MW)',"  # cjk-ok: ja-ui
          "'台帳割当の太陽光の認定容量(FIT、MW)','面積按分集計の太陽光の認定容量(FIT、MW)'")  # cjk-ok: ja-ui
    assert en in TEMPLATE and ja in TEMPLATE
    for stale in ("'PV on cells (MW)'", "'PV in grid roll-up (MW)'", "'メッシュ上の太陽光(MW)'", "'Cells with PV (500 m)'"):  # cjk-ok: ja-ui
        assert stale not in TEMPLATE


def test_the_page_title_carries_no_release_version_and_the_status_line_says_certified_capacity():
    assert re.search(r"<title>[^<]*</title>", TEMPLATE) and not re.search(r"<title>[^<]*\d+\.\d+\.\d+[^<]*</title>", TEMPLATE)
    assert "document.title=T('title')" in TEMPLATE                                           # the tab follows the page's own heading, in the language shown
    assert "status:b=>'500 m cells with PV" not in TEMPLATE and "PVのある500" not in TEMPLATE  # cjk-ok: ja-ui


def test_the_status_and_flows_lines_are_the_copy_files_wording():
    copy = REPO / "docs" / "product" / "copy" / "grid-page.md"
    if not copy.is_file():
        pytest.skip("docs/product/copy/grid-page.md is not in this tree yet (the product manager's pull request)")
    text = copy.read_text(encoding="utf-8")
    c = product_text.parse(text)
    en_status, ja_status = (c.get(lang)["Status line (`status`)"].replace("{b}", "") for lang in ("en", "ja"))
    en_flows, ja_flows = (c.get(lang)["Flows line (`flowsLine`)"] for lang in ("en", "ja"))
    for placed in (f"status:b=>'{en_status}'+b", f"status:b=>'{ja_status}'+b", f"flowsLine:'{en_flows}'", f"flowsLine:'{ja_flows}'"):
        assert placed in TEMPLATE, placed


def test_the_page_copy_fills_the_headline_from_key_numbers_and_the_source_line_from_the_sources_row_and_names_no_container():
    from dt.publish import register_sources as rs
    root = pathlib.Path(__file__).resolve().parents[2]
    sources = rs.load_sources((root / g.SOURCES_FILE).read_text(encoding="utf-8"))
    out = g.page_copy(COPY, {"stations": {"headline": 5968}}, sources, "2026-10-19", g.fit_vintage(VINTAGE_SECTION))
    assert "5,968" in out["headline"]["en"] or "5968" in out["headline"]["en"]
    row = sources[len(rs.UTILITY_KEYS) + rs.OTHER_KEYS.index(g.SOURCE_KEY)]
    assert row["en"][1][0][0] in out["source"]["en"] and "2026-10-19" in out["source"]["en"] and "{" not in out["source"]["en"] + out["source"]["ja"]
    for container in ("pgdt-db", "pgdt_", "lab_database"):
        assert container not in json.dumps(out)


def test_a_missing_copy_row_stops_the_build_and_names_the_copy_file():
    from dt.publish import register_sources as rs
    root = pathlib.Path(__file__).resolve().parents[2]
    sources = rs.load_sources((root / g.SOURCES_FILE).read_text(encoding="utf-8"))
    with pytest.raises(SystemExit, match="Source line.*grid-page.md"):
        g.page_copy(COPY.replace("| Source line (`source`) |", "| Other line |"), {"stations": {"headline": 5968}}, sources, "d", g.fit_vintage(VINTAGE_SECTION))


VINTAGE_SECTION = """## Data vintage of the FIT sources

Intro prose.

- `fit_city_month`: September 2025. FIT by municipality.
- `fit_facility_saved`: 9 June 2026. Saved.
- `fit_facility_retrieved`: 10 July 2026. Retrieved.

JA UI copy:

```text
fit_city_month: JA-month
fit_facility_saved: JA-saved
fit_facility_retrieved: JA-retrieved
```
"""


def test_the_fit_vintage_is_read_from_its_one_section_and_each_key_must_occur_exactly_once_in_both_languages():
    v = g.fit_vintage("# Sources\n\n" + VINTAGE_SECTION)
    assert v["en"] == {"fit_city_month": "September 2025", "fit_facility_saved": "9 June 2026", "fit_facility_retrieved": "10 July 2026"}
    assert v["ja"]["fit_facility_saved"] == "JA-saved"
    with pytest.raises(SystemExit, match="no section"):
        g.fit_vintage("# Sources\n")
    with pytest.raises(SystemExit, match=r"fit_city_month.*\(en\)"):
        g.fit_vintage(VINTAGE_SECTION.replace("- `fit_city_month`: September 2025. FIT by municipality.\n", ""))
    with pytest.raises(SystemExit, match=r"fit_facility_saved.*\(ja\)"):
        g.fit_vintage(VINTAGE_SECTION.replace("fit_facility_saved: JA-saved\n", "fit_facility_saved: JA-saved\nfit_facility_saved: again\n"))


def test_the_page_copy_fills_the_title_and_the_fit_dates_from_the_vintage_and_stops_on_an_unfilled_placeholder():
    from dt.publish import register_sources as rs
    root = pathlib.Path(__file__).resolve().parents[2]
    sources = rs.load_sources((root / g.SOURCES_FILE).read_text(encoding="utf-8"))
    out = g.page_copy(COPY, {"stations": {"headline": 5968}}, sources, "2026-10-19", g.fit_vintage(VINTAGE_SECTION))
    assert out["title"]["en"] == "The page title." and out["title"]["ja"] == "JA title"
    assert "municipality data September 2025, file saved 9 June 2026, retrieved 10 July 2026" in out["source"]["en"]
    assert "JA-month" in out["source"]["ja"] and "{" not in out["source"]["en"] + out["source"]["ja"]
    with pytest.raises(SystemExit):
        g.page_copy(COPY.replace("{fit_city_month}", "{fit_city_mnth}"), {"stations": {"headline": 5968}}, sources, "2026-10-19", g.fit_vintage(VINTAGE_SECTION))


def _copy_rows():
    c = product_text.load(REPO / "docs" / "product" / "copy" / "grid-page.md")
    names = (("legRescale", "Legend, rescale note"), ("tiles", "Tile line"))
    return ({k: c.en[f"{n} (`{k}`)"] for k, n in names}, {k: c.ja[f"{n} (`{k}`)"] for k, n in names})


def _drop_ja(text, key):
    """The copy text without the Japanese row `key` (the row inside a JA UI copy fence), the English row kept."""
    out, in_fence = [], False
    for ln in text.split("\n"):
        in_fence = in_fence != ln.startswith("```")
        if not (in_fence and ln.startswith("| " + key + " | ")):
            out.append(ln)
    return "\n".join(out)


def test_the_rescale_note_and_the_tile_line_come_from_the_copy_file_and_the_template_carries_no_wording_of_its_own():
    """grid-0.4.1 G1: both lines are rows of docs/product/copy/grid-page.md, read by page_copy into the page's data, so a narrowed sentence cannot drift."""
    from dt.publish import register_sources as rs
    sources = rs.load_sources((REPO / g.SOURCES_FILE).read_text(encoding="utf-8"))
    copy_text = (REPO / "docs" / "product" / "copy" / "grid-page.md").read_text(encoding="utf-8")
    en, ja = _copy_rows()
    out = g.page_copy(copy_text, {"stations": {"headline": 5968}}, sources, "2026-10-19", g.fit_vintage((REPO / g.SOURCES_FILE).read_text(encoding="utf-8")))
    for k in ("legRescale", "tiles"):
        assert out[k]["en"] == en[k] and out[k]["ja"] == ja[k], k                              # the served string is the copy row, character for character
        assert k in g.PUBLIC_META
    assert "fetches the map tiles" not in TEMPLATE and "\u5730\u56f3\u30bf\u30a4\u30eb\u306f" not in TEMPLATE and "rescale each time" not in TEMPLATE        # no wording of its own in the template
    assert "tiles:'" not in TEMPLATE and "legRescale:'" not in TEMPLATE
    assert "for(const k of ['legRescale','tiles'])" in TEMPLATE


def test_a_missing_rescale_or_tile_row_stops_the_build():
    from dt.publish import register_sources as rs
    sources = rs.load_sources((REPO / g.SOURCES_FILE).read_text(encoding="utf-8"))
    vint = g.fit_vintage((REPO / g.SOURCES_FILE).read_text(encoding="utf-8"))
    text = (REPO / "docs" / "product" / "copy" / "grid-page.md").read_text(encoding="utf-8")
    for row in ("| Legend, rescale note (`legRescale`) |", "| Tile line (`tiles`) |"):
        with pytest.raises(SystemExit, match="grid-page.md"):
            g.page_copy(text.replace(row, "| Other line |"), {"stations": {"headline": 5968}}, sources, "d", vint)
    for row in ("Legend, rescale note (`legRescale`)", "Tile line (`tiles`)"):
        with pytest.raises(SystemExit, match="grid-page.md"):
            g.page_copy(_drop_ja(text, row), {"stations": {"headline": 5968}}, sources, "d", vint)


def test_the_cell_legend_is_followed_by_the_rescale_note_and_the_cell_count_before_the_substation_legend():
    """G2: the count of 500 m cells sits under the cell legend it describes, no longer in a box at the foot of the map; the rescale note is directly under that legend."""
    i_leg, i_note, i_count, i_st = (TEMPLATE.index(m) for m in ('id="legc"', 'data-i="legRescale"', 'id="cellcount"', 'id="legst"'))
    assert i_leg < i_note < i_count < i_st
    assert "$('cellcount').textContent=T('status')(" in TEMPLATE and "$('status').textContent=T('status')(" not in TEMPLATE
    assert "#status:empty{display:none}" in TEMPLATE                                          # the old foot box shows only loading and errors


def test_the_language_buttons_name_each_language_by_its_own_name_japanese_first_as_every_other_menu_does():
    """grid-0.5.0 item 3: the grid page said EN where the register page says English."""
    import re
    m = re.search(r'<div id="lang">(.*?)</div>', TEMPLATE)
    assert m
    assert re.findall(r"<button data-l=.(ja|en).[^>]*>([^<]*)</button>", m.group(1)) == [("ja", "\u65e5\u672c\u8a9e"), ("en", "English")]
    for other in ("register_page",):
        text = (REPO / "dt" / "publish" / (other + ".template.html")).read_text(encoding="utf-8")
        assert '<option value="ja">\u65e5\u672c\u8a9e</option><option value="en">English</option>' in text, other


def test_the_internal_preview_banner_keeps_clear_of_the_language_switch():
    """The switch (measured 113 px wide at 8 px from the right edge with English spelled out) sits over the banner, so the banner's right padding must cover it: 150 px, not the 70 px of the two-letter label."""
    import re
    m = re.search(r"#banner\{[^}]*padding:\d+px (\d+)px", TEMPLATE)
    assert m and int(m.group(1)) >= 121


def test_the_panel_starts_below_the_banner_whatever_height_the_banner_has():
    """At phone widths the notice wraps onto three or four lines; a fixed top would hide the panel's first line."""
    import re
    m = re.search(r"#panel\{[^}]*", TEMPLATE)
    assert m and "top:calc(var(--bh,33px) + 5px)" in m.group(0) and "max-height:calc(100% - var(--bh,33px) - 27px)" in m.group(0)
    assert "style.setProperty('--bh',$('banner').offsetHeight+'px')" in TEMPLATE and ".observe($('banner'))" in TEMPLATE


def _ui_rows():
    c = product_text.load(REPO / "docs" / "product" / "copy" / "grid-page.md")
    key = lambda n: "Failure line (`error`)" if n == "Failure line" else n
    return {k: (c.en[key(n)], c.ja[key(n)]) for k, n in UI_NAMES}


UI_NAMES = (("ctlZoomIn", "Map control, zoom in"), ("ctlZoomOut", "Map control, zoom out"), ("ctlCompass", "Map control, reset bearing"),
            ("ctlCredits", "Map control, credits"), ("ctlMap", "Map control, map label"), ("failed", "Status line, failed"), ("error", "Failure line"))


def test_the_map_controls_the_failed_status_and_the_failure_line_are_the_copy_rows_in_both_languages():
    """grid-0.5.0 item 2 (JA walk R4, R5): no English button label or typed "error" on a Japanese page; the template holds none of the wording."""
    from dt.publish import register_sources as rs
    sources = rs.load_sources((REPO / g.SOURCES_FILE).read_text(encoding="utf-8"))
    copy_text = (REPO / "docs" / "product" / "copy" / "grid-page.md").read_text(encoding="utf-8")
    out = g.page_copy(copy_text, {"stations": {"headline": 5968}}, sources, "2026-10-19", g.fit_vintage((REPO / g.SOURCES_FILE).read_text(encoding="utf-8")))
    rows = _ui_rows()
    assert set(g.UI_KEYS) - {"figNote"} == set(rows)
    for k, (en, ja) in rows.items():
        assert out[k]["en"] == en and out[k]["ja"] == ja, k
    assert "ui" in g.PUBLIC_META
    assert "error:'" not in TEMPLATE and "textContent='error'" not in TEMPLATE and "Zoom in" not in TEMPLATE
    assert "locale:mapLocale()" in TEMPLATE and "textContent=T('failed')" in TEMPLATE and "T('error')+(LANG==='ja'?'':' ')+e" in TEMPLATE and "relabelMap();" in TEMPLATE.split("map.addControl(new maplibregl.NavigationControl()")[1][:200]
    assert "renderStatic();relabelMap();});" in TEMPLATE                                      # a language switch sets the labels again


def test_a_missing_control_label_or_failure_row_stops_the_build():
    from dt.publish import register_sources as rs
    sources = rs.load_sources((REPO / g.SOURCES_FILE).read_text(encoding="utf-8"))
    vint = g.fit_vintage((REPO / g.SOURCES_FILE).read_text(encoding="utf-8"))
    text = (REPO / "docs" / "product" / "copy" / "grid-page.md").read_text(encoding="utf-8")
    for name in ("Map control, zoom in", "Status line, failed", "Failure line (`error`)"):
        with pytest.raises(SystemExit, match="grid-page.md"):
            g.page_copy(text.replace("| " + name + " |", "| Other line |"), {"stations": {"headline": 5968}}, sources, "d", vint)
    for name in ("Map control, credits", "Failure line (`error`)"):
        with pytest.raises(SystemExit, match="grid-page.md"):
            g.page_copy(_drop_ja(text, name), {"stations": {"headline": 5968}}, sources, "d", vint)


# grid-0.5.1 Zetrach-Solution/power-grid-dt-history#727: the zoom control sits below the banner, so it never lies under the language switch, at any width.
def test_the_zoom_control_starts_below_the_banner_which_holds_the_language_switch():
    rule = re.search(r"\.maplibregl-ctrl-top-right\{([^}]*)\}", TEMPLATE)
    assert rule and "top:var(--bh,33px)" in rule.group(1)                               # the banner's own height, measured, with the one-line default
    assert "setProperty('--bh',$('banner').offsetHeight+'px')" in TEMPLATE            # --bh follows the banner as it wraps at narrow widths
    assert re.search(r"#lang\{[^}]*top:4px", TEMPLATE)                               # the switch sits inside the banner, which is what the control must clear


def test_the_figure_note_is_the_copy_row_in_both_languages_and_names_no_file():
    """grid-0.5.1 item 3 (Zetrach-Solution/power-grid-dt-history#730, audit N5): the note is the copy file's "Figure note" row, EN and JA; the template holds no wording of it and no path."""
    from dt.publish import register_sources as rs
    sources_text = (REPO / g.SOURCES_FILE).read_text(encoding="utf-8")
    text = (REPO / "docs" / "product" / "copy" / "grid-page.md").read_text(encoding="utf-8")
    c = product_text.parse(text)
    en, ja = c.en["Figure note"], c.ja["Figure note"]
    out = g.page_copy(text, {"stations": {"headline": 5968}}, rs.load_sources(sources_text), "2026-10-19", g.fit_vintage(sources_text))
    assert out["figNote"] == {"en": en, "ja": ja} and "figNote" in g.UI_KEYS
    assert "figNote:'" not in TEMPLATE and "key_numbers.json" not in TEMPLATE
    assert "docs/" not in en and "docs/" not in ja and "json" not in en
