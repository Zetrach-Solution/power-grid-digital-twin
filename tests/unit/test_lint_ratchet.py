"""governance/lint_ratchet.py: the language and naming ratchet (issue 666). No database, no network; the repository tests read tracked files and
the base branch's committed baseline only.

The Japanese used in the fixtures is built from code points, so this file itself carries no disallowed line.
"""
import importlib.util
import json
import pathlib
import re
import subprocess

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("lint_ratchet", REPO / "governance" / "lint_ratchet.py")
lr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lr)

JA = "".join(chr(c) for c in (0x65E5, 0x672C, 0x8A9E, 0x306E, 0x30B3, 0x30E1, 0x30F3, 0x30C8))      # a Japanese comment
ZH = "".join(chr(c) for c in (0x4E2D, 0x6587, 0x6CE8, 0x91CA))                                      # a Chinese comment
HALF = "".join(chr(c) for c in (0xFF8A, 0xFF9D, 0xFF76, 0xFF78))                                    # halfwidth katakana


def _base(cjk=None, markers=None, names=None):
    return {"cjk": cjk or {}, "markers": markers or {}, "names": names or []}


def test_the_scanner_proves_it_detects_japanese_before_it_counts():
    lr.prove_detects()
    assert lr.CJK.search(JA) and lr.CJK.search(ZH) and lr.CJK.search(HALF)
    assert not lr.CJK.search("plain ASCII and caf" + chr(0xE9))


def test_a_blind_pattern_is_refused_not_reported_as_zero():
    with pytest.raises(SystemExit):
        lr.prove_detects(re.compile("[" + chr(0xFF) + "]"))                  # matches nothing it should
    with pytest.raises(SystemExit):
        lr.prove_detects(re.compile("."))                                     # matches everything, ASCII included


def test_scan_itself_raises_when_the_pattern_is_blind(monkeypatch, tmp_path):
    files = _repo(tmp_path, {"a.py": "# " + JA + "\n"})
    monkeypatch.setattr(lr, "CJK", re.compile("[" + chr(0xFF) + "]"))
    with pytest.raises(SystemExit):
        lr.scan(tmp_path, files)                                              # a blind scanner must fail, never report a clean tree
    monkeypatch.setattr(lr, "ROOT", tmp_path)
    monkeypatch.setattr(lr, "BASELINE", tmp_path / "base.json")
    monkeypatch.setattr(lr, "tracked_files", lambda root=tmp_path: files)
    with pytest.raises(SystemExit):
        lr.main(["--write-baseline"])                                         # and the CLI path fails the same way
    assert not (tmp_path / "base.json").exists()


def test_lines_are_counted_marked_and_blocks_work():
    text = "\n".join(["x = 1", "# " + JA, "# " + ZH, "ok = 1  # cjk-ok: ja-ui " + JA,
                      "# cjk-ok-begin: data", "# " + JA, "# " + JA, "# cjk-ok-end", "# " + HALF])
    bad, marked = lr.classify_lines(text)
    assert bad == [2, 3, 9] and marked == [4, 6, 7]
    assert lr.count_lines(text) == 3


def test_a_marker_without_a_known_class_exempts_nothing():
    assert lr.count_lines("# cjk-ok: whatever " + JA) == 1
    assert lr.count_lines("# cjk-ok " + JA) == 1
    assert lr.count_lines("# cjk-ok-begin: whatever\n# " + JA + "\n# cjk-ok-end") == 1


def test_a_begin_and_end_on_one_line_or_an_unclosed_begin_exempt_nothing():
    same = "# cjk-ok-begin: data and cjk-ok-end\n# " + JA + "\n# " + JA + "\n"
    assert lr.classify_lines(same) == ([2, 3], [])
    unclosed = "x\n# cjk-ok-begin: data\n# " + JA + "\n# " + JA + "\ny\n# " + ZH + "\n"
    assert lr.classify_lines(unclosed) == ([3, 4, 6], [])               # the rest of the file is still counted
    closed_later = "# cjk-ok-begin: data\n# " + JA + "\n# cjk-ok-end\n# " + JA + "\n"
    assert lr.classify_lines(closed_later) == ([4], [2])


def test_the_method_record_is_counted_not_exempt():
    assert not lr.is_exempt("docs/method_v65/haihen_demand_method_v65.md") and not lr.is_exempt("docs/method_v65/haihen_demand_pipeline_v65.md")
    assert lr.is_exempt("docs/GLOSSARY.md")


def test_a_ja_ui_copy_fence_in_the_product_copy_folders_is_allowed_text_and_nothing_else_is():
    fence = "JA UI copy (the same items, composed in Japanese with the glossary's terms):\n\n```text\nTitle (title): " + JA + "\nStatus: " + ZH + "\n```\n"
    inside = "docs/product/copy/shell.md"
    assert lr.classify_lines(fence, inside) == ([], [])                                 # neither counted nor marked
    assert lr.classify_lines("## JA UI copy\n```text\n" + JA + "\n```\n", inside) == ([], [])    # the heading form of the intro line
    assert lr.classify_lines(fence, "docs/product/claims/validation-account.md") == ([], [])
    assert lr.count_lines(fence, "dt/publish/register_page.py") == 2 and lr.count_lines(fence) == 2    # outside the two folders it is counted
    after = fence + "| Shell, language | " + JA + " |\nJA UI copy mentioned in prose " + JA + "\n"
    assert lr.classify_lines(after, inside)[0] == [7, 8]                              # a table cell and a prose line are still counted
    assert lr.classify_lines("```text\n" + JA + "\n```\n", inside)[0] == [2]             # a fence without the intro line is counted
    assert lr.classify_lines("JA UI copy:\n\n```text\n" + JA + "\n", inside)[0] == [4]   # an unclosed fence is counted, not a licence to the end
    later = "JA UI copy:\n\n```text\n" + JA + "\nprose " + JA + "\n| row | " + JA + " |\n```bash\necho hi\n```\n"
    assert lr.classify_lines(later, inside)[0] == [4, 5, 6]                             # a later opening fence does not close the block
    spaced = "JA UI copy:\n\n```text\n" + JA + "\n  ```  \nafter " + JA + "\n"
    assert lr.classify_lines(spaced, inside)[0] == [6]                                  # a bare closing fence (spaces allowed) does
    assert lr.classify_lines("JA UI copy:\n\nplain " + JA + "\n```text\nx\n```\n", inside)[0] == [3]    # the fence must follow the intro line directly


def test_exempt_globs_cover_folders_files_and_templates_only():
    ex = ["docs/GLOSSARY.md", "dt/publish/*.template.html", "data/**"]
    assert lr.is_exempt("docs/GLOSSARY.md", ex) and lr.is_exempt("dt/publish/register_page.template.html", ex) and lr.is_exempt("data/a.py", ex)
    assert not lr.is_exempt("dt/publish/register_page.py", ex) and not lr.is_exempt("docs/GLOSSARY.md.bak", ex)
    assert not lr.is_exempt("dt/publish/lang_choice.js") and not lr.is_exempt("docs/reports/a.md")           # counted, not exempt
    assert lr.is_exempt("dt/publish/grid_platform.template.html") and lr.is_exempt("data/MANIFEST.yaml")
    assert lr.is_exempt("output/vendor/maplibre.js") and not lr.is_exempt("output/map.js")                    # third-party code only
    assert lr.is_exempt("web/src/data/strings.served.ts") and lr.is_exempt("web/src/data/strings.buildtime.ts")   # generated from the copy fences
    assert not lr.is_exempt("web/scripts/strings-from-docs.mjs") and not lr.is_exempt("web/src/data/fixture.ts")    # their generator is counted


def test_typescript_and_module_scripts_are_read_as_text(tmp_path):
    files = _repo(tmp_path, {"a.ts": "// " + JA + "\n", "b.tsx": "const t = '" + ZH + "';\n", "c.mjs": "// " + HALF + "\n",
                             "d.ts": "const t = '" + JA + "'; // cjk-ok: ja-ui\n"})
    counts, marks, _ = lr.scan(tmp_path, files)
    assert counts == {"a.ts": len(JA), "b.tsx": len(ZH), "c.mjs": len(HALF)} and marks == {"d.ts": len(JA)}


def _repo(tmp_path, files):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    for name, text in files.items():
        p = tmp_path / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    subprocess.run(["git", "-C", str(tmp_path), "add", "-A"], check=True)
    return lr.tracked_files(tmp_path)


def test_scan_counts_per_file_skips_exempt_and_non_text(tmp_path):
    files = _repo(tmp_path, {"a.py": "# " + JA + "\n", "b/c.md": "plain\n", "data/frozen.py": "x = '" + JA + "'\n",
                             "data.json": '{"k": "' + JA + '"}\n', "d.py": "x = 1  # cjk-ok: data " + JA + "\n"})
    counts, marks, names = lr.scan(tmp_path, files, exempt=["data/**"])
    assert counts == {"a.py": len(JA)} and marks == {"d.py": len(JA)} and names == []      # characters, one per Japanese character


def test_a_rise_and_a_new_file_fail_and_a_fall_passes():
    base = _base({"a.py": 3, "b.py": 2})
    assert lr.check({"a.py": 3, "b.py": 1}, {}, [], base) == []
    rose = lr.check({"a.py": 4, "b.py": 2}, {}, [], base)
    assert len(rose) == 1 and "count rose" in rose[0]
    new = lr.check({"a.py": 3, "c.py": 1}, {}, [], base)
    assert len(new) == 1 and "new file" in new[0]


def test_marked_lines_may_only_be_converted_never_added():
    base = _base({"a.py": 3}, {"a.py": 1})
    assert lr.check({"a.py": 2}, {"a.py": 2}, [], base) == []                  # one counted line converted to a marked one: total unchanged
    assert lr.check({"a.py": 3}, {"a.py": 2}, [], base) != []                  # a marker added without converting a counted line
    assert lr.check({}, {"b.py": 1}, [], base) != []                           # a marked line in a file the baseline does not know
    assert lr.check({"a.py": 1}, {"a.py": 1}, [], base) == []                  # the total fell


def test_ratchet_down_lowers_and_never_raises():
    base = {"exempt": ["x/**"], "cjk": {"a.py": 3, "b.py": 2, "gone.py": 5}, "markers": {"a.py": 1}, "names": ["old_v2.py", "removed_new.py"]}
    new = lr.lowered({"a.py": 2, "b.py": 9}, {"a.py": 5}, ["old_v2.py"], base)
    assert new["cjk"] == {"a.py": 2, "b.py": 2}                      # b.py stays at 2, gone.py is dropped, nothing rises
    assert new["markers"] == {"a.py": 2}                              # markers follow conversion but total 4 never exceeds the old 3 + 1
    assert new["names"] == ["old_v2.py"] and "exempt" not in new


@pytest.mark.parametrize("name,bad", [("build_v2.py", True), ("report-new.md", True), ("x.final.md", True), ("data_old.sql", True), ("m_bak.sh", True),
                                      ("tables_v5r.py", True), ("estimate-0.6.5.md", False), ("v65_note.md", True), ("review.py", False),
                                      ("convert.py", False), ("renew.py", False), ("migrate_023_latest_ingestion_view.sql", True),
                                      ("newton.py", False), ("covenant.py", False), ("flow_2026-10-20.md", False)])
def test_version_and_state_words_in_file_names(name, bad):
    assert bool(lr.name_problem("some/dir/" + name)) is bad


def test_only_the_file_name_is_looked_at_not_the_folders():
    assert lr.name_problem("docs/method_v65/summary.md") == ""


def test_a_new_versioned_name_fails_and_a_listed_one_passes():
    base = _base(names=["old_v2.py"])
    assert lr.check({}, {}, ["old_v2.py"], base) == []
    out = lr.check({}, {}, ["old_v2.py", "fresh_final.md"], base)
    assert len(out) == 1 and "fresh_final.md" in out[0] and "decision 0026" in out[0]


def test_the_report_groups_by_owner():
    out = lr.report({"governance/lint_ratchet.py": 4, "dt/engine/estimate/v6_5/engine.py": 9}, ["x_v2.py"], {"governance/a.py": 2})
    assert "| estimation | 9 | 1 |" in out and "| platform | 4 | 1 |" in out and "x_v2.py" in out and "2 marked characters" in out


def test_the_repository_obeys_its_committed_baseline():
    base = lr.load_baseline()
    assert base is not None and not any(ord(c) > 127 for c in (REPO / "governance" / "lint_baseline.json").read_text(encoding="utf-8"))
    assert base.get("unit") == "characters"                                  # the unit is recorded; a baseline in lines is refused
    assert "exempt" not in base                                                # the exempt list is code, not data a pull request can edit
    assert base["cjk"] == {} and lr.check_absolute(base) == []                # absolute: no file may carry an unmarked CJK character
    counts, marks, names = lr.scan(REPO)
    assert counts == {} and lr.check(counts, marks, names, base) == []


def test_the_baseline_is_not_raised_against_the_base_branch():
    cur = lr.load_baseline()
    base = lr.base_baseline()                                                  # None only while the base branch has no baseline (the introduction)
    assert lr.compare_to_base(cur, base, lr.base_text_ext()) == []


def test_the_rule_is_absolute_any_entry_in_the_cjk_section_fails():
    assert lr.check_absolute(_base()) == [] and lr.check_absolute(_base(markers={"a.py": 4})) == []     # marked characters stay allowed
    why = lr.check_absolute(_base({"a.py": 1}))
    assert len(why) == 1 and why[0].startswith("the baseline's cjk section lists a.py") and "absolute" in why[0]
    assert lr.check({"a.py": 1}, {}, [], _base()) != []                         # with the section empty, one unmarked character fails


def test_a_file_type_the_base_scanner_did_not_read_is_recorded_not_raised(tmp_path):
    base = _base(markers={"a.py": 2})
    cur = _base(markers={"a.py": 2, "web/b.ts": 40})
    assert lr.compare_to_base(cur, base) != []                                  # without the base's types: a new file with marked characters
    assert lr.compare_to_base(cur, base, {".py"}) == []                         # .ts is introduced by this change: recorded
    assert lr.compare_to_base(_base(markers={"a.py": 3}), base, {".py"}) != []  # a type the base read is still held to it
    _commit(tmp_path, {"governance/lint_ratchet.py": "import x\nTEXT_EXT = {'.py', '.md'}\n"})
    assert lr.base_text_ext("basebranch", tmp_path) == {".py", ".md"}           # read as a literal from the base's source, never imported
    other = tmp_path / "other"
    other.mkdir()
    _commit(other, {"governance/lint_ratchet.py": "TEXT_EXT = set(['.py'])\n"})
    assert lr.base_text_ext("basebranch", other) is None                        # not a plain literal: every file is compared
    assert lr.base_text_ext("basebranch", tmp_path / "nowhere") is None


def test_comparing_with_the_base_branch_catches_raises_and_new_names():
    base = _base({"a.py": 3}, {"a.py": 1}, ["o_v2.py"])
    assert lr.compare_to_base(_base({"a.py": 2}, {"a.py": 2}, ["o_v2.py"]), base) == []
    assert lr.compare_to_base(_base({"a.py": 4}, {"a.py": 1}), base) != []
    assert lr.compare_to_base(_base({"a.py": 3}, {"a.py": 2}), base) != []
    assert lr.compare_to_base(_base({"a.py": 3, "b.py": 1}, {"a.py": 1}), base) != []
    assert lr.compare_to_base(_base({"a.py": 3}, {"a.py": 1}, ["o_v2.py", "n_v3.py"]), base) != []
    assert lr.compare_to_base(_base({"a.py": 9}), None) == []


def test_an_unreadable_base_ref_fails_instead_of_skipping(tmp_path):
    _repo(tmp_path, {"a.py": "x = 1\n"})
    with pytest.raises(SystemExit):
        lr.base_baseline("origin/nothing-here", tmp_path)


def _commit(tmp_path, files):
    _repo(tmp_path, files)
    subprocess.run(["git", "-C", str(tmp_path), "-c", "user.email=t@example.org", "-c", "user.name=t", "commit", "-q", "-m", "x"], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "branch", "-M", "basebranch"], check=True)


def test_a_base_branch_with_the_scanner_but_no_baseline_fails_and_one_with_neither_passes(tmp_path):
    _commit(tmp_path, {"governance/lint_ratchet.py": "x = 1\n"})
    with pytest.raises(SystemExit):
        lr.base_baseline("basebranch", tmp_path)                              # the baseline was moved or deleted: never a silent pass
    other = tmp_path / "other"
    other.mkdir()
    _commit(other, {"a.py": "x = 1\n"})
    assert lr.base_baseline("basebranch", other) is None                     # neither file yet: this pull request is the introduction
    _commit(tmp_path / "third", {"governance/lint_ratchet.py": "x = 1\n", "governance/lint_baseline.json": json.dumps(_base({"a.py": 1}))})
    assert lr.base_baseline("basebranch", tmp_path / "third")["cjk"] == {"a.py": 1}


def test_this_scanner_and_its_tests_carry_no_disallowed_line_even_below_their_markers():
    for f in ("governance/lint_ratchet.py", "tests/unit/test_lint_ratchet.py"):
        text = (REPO / f).read_text(encoding="utf-8")
        assert lr.classify_lines(text) == ([], []), f                             # no counted and no marked line at all


def test_the_failing_lines_are_named(tmp_path, monkeypatch, capsys):
    assert lr.disallowed_line_numbers("x\n# " + JA + "\ny\n# " + ZH + "\n") == [2, 4]
    files = _repo(tmp_path, {"a.py": "x = 1\n"})
    monkeypatch.setattr(lr, "ROOT", tmp_path)
    monkeypatch.setattr(lr, "BASELINE", tmp_path / "base.json")
    monkeypatch.setattr(lr, "tracked_files", lambda root=tmp_path: files)
    assert lr.main(["--write-baseline"]) == 0
    (tmp_path / "a.py").write_text("x = 1\n# " + JA + "\n", encoding="utf-8")
    assert lr.main(["--check"]) == 1
    assert "lines: 2" in capsys.readouterr().out


def test_main_check_exit_codes(tmp_path, monkeypatch):
    files = _repo(tmp_path, {"a.py": "# " + JA + "\n"})
    monkeypatch.setattr(lr, "ROOT", tmp_path)
    monkeypatch.setattr(lr, "BASELINE", tmp_path / "base.json")
    monkeypatch.setattr(lr, "tracked_files", lambda root=tmp_path: files)
    assert lr.main(["--check"]) == 2                                  # no baseline yet
    assert lr.main(["--write-baseline"]) == 0 and lr.main(["--write-baseline"]) == 2
    assert lr.main(["--check"]) == 1 and lr.main(["--ratchet-down"]) == 1        # absolute: the unmarked line fails even once it is in the baseline
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")
    base = json.loads((tmp_path / "base.json").read_text(encoding="utf-8"))
    (tmp_path / "base.json").write_text(json.dumps({**base, "cjk": {}}), encoding="utf-8")
    assert lr.main(["--check"]) == 0
    (tmp_path / "a.py").write_text("# " + JA + "\n", encoding="utf-8")
    assert lr.main(["--check"]) == 1 and lr.main(["--ratchet-down"]) == 1
    (tmp_path / "a.py").write_text("x = 1  # cjk-ok: data " + JA + "\n", encoding="utf-8")
    assert lr.main(["--check"]) == 1                                  # a marked line the baseline's markers do not hold is a rise
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")
    assert lr.main(["--ratchet-down"]) == 0 and json.loads((tmp_path / "base.json").read_text(encoding="utf-8"))["cjk"] == {}


# ---- the unit is the CJK character (not the line): a formatter cannot move a count, any added character raises it

REFLOWED_BEFORE = "x = ['" + JA + "', '" + ZH + "', '" + HALF + "']  # " + JA + "\nf(a, '" + ZH + "')\n"
REFLOWED_AFTER = 'x = [\n    "' + JA + '",\n    "' + ZH + '",\n    "' + HALF + '",\n]  # ' + JA + '\nf(\n    a,\n    "' + ZH + '",\n)\n'


def test_re_wrapping_requoting_and_trailing_commas_leave_the_count_unchanged():
    """What a formatter does to a file: lines split, quotes normalised, trailing commas added. The line count moves, the character count does not."""
    assert lr.count_lines(REFLOWED_BEFORE) != lr.count_lines(REFLOWED_AFTER)
    assert lr.count_chars(REFLOWED_BEFORE) == lr.count_chars(REFLOWED_AFTER)


def test_the_real_formatter_leaves_the_count_unchanged_when_it_is_available(tmp_path):
    import os
    import shutil

    ruff = os.environ.get("PGDT_RUFF") or shutil.which("ruff")
    if not ruff:
        pytest.skip("ruff is not installed here (it is not a dependency of this repository); set PGDT_RUFF to run this test")
    f = tmp_path / "m.py"
    f.write_text(REFLOWED_BEFORE, encoding="utf-8")
    subprocess.run([ruff, "format", "--isolated", "--line-length", "40", str(f)], check=True, capture_output=True)
    after = f.read_text(encoding="utf-8")
    assert after != REFLOWED_BEFORE and lr.count_lines(after) != lr.count_lines(REFLOWED_BEFORE)      # it did re-wrap
    assert lr.count_chars(after) == lr.count_chars(REFLOWED_BEFORE)


def test_adding_a_single_cjk_character_raises_the_count_and_fails_the_check(tmp_path):
    files = _repo(tmp_path, {"a.py": "# " + JA + "\n"})
    counts, marks, names = lr.scan(tmp_path, files)
    base = {"unit": "characters", "cjk": counts, "markers": marks, "names": names}
    assert lr.check(counts, marks, names, base) == []
    (tmp_path / "a.py").write_text("# " + JA + ZH[0] + "\n", encoding="utf-8")              # one more character on the same line
    counts2, marks2, names2 = lr.scan(tmp_path, files)
    assert counts2 == {"a.py": len(JA) + 1}
    why = lr.check(counts2, marks2, names2, base)
    assert len(why) == 1 and "count rose" in why[0] and "characters" in why[0]


def test_a_baseline_in_lines_is_refused_by_check_and_converted_once(tmp_path, monkeypatch):
    files = _repo(tmp_path, {"a.py": "# " + JA + "\nx = 1\n# " + ZH + "\n", "b.py": "x = 1\n"})
    monkeypatch.setattr(lr, "ROOT", tmp_path)
    monkeypatch.setattr(lr, "BASELINE", tmp_path / "base.json")
    monkeypatch.setattr(lr, "tracked_files", lambda root=tmp_path: files)
    (tmp_path / "base.json").write_text(json.dumps({"cjk": {"a.py": 2}, "markers": {}, "names": []}), encoding="utf-8")
    assert lr.main(["--check"]) == 2                                                        # a line baseline is not silently compared with characters
    assert lr.main(["--convert-to-characters"]) == 0
    new = json.loads((tmp_path / "base.json").read_text(encoding="utf-8"))
    assert new["unit"] == "characters" and new["cjk"] == {"a.py": len(JA) + len(ZH)} and new["names"] == []
    assert lr.main(["--check"]) == 1                                                        # converted, but the absolute rule refuses the counts
    assert lr.main(["--convert-to-characters"]) == 2                                        # once only


def test_the_conversion_refuses_a_tree_above_its_line_baseline_or_a_file_the_baseline_does_not_list(tmp_path, monkeypatch):
    files = _repo(tmp_path, {"a.py": "# " + JA + "\n# " + JA + "\n"})
    monkeypatch.setattr(lr, "ROOT", tmp_path)
    monkeypatch.setattr(lr, "BASELINE", tmp_path / "base.json")
    monkeypatch.setattr(lr, "tracked_files", lambda root=tmp_path: files)
    (tmp_path / "base.json").write_text(json.dumps({"cjk": {"a.py": 1}, "markers": {}, "names": []}), encoding="utf-8")
    assert lr.main(["--convert-to-characters"]) == 1                                        # two counted lines, baseline says one
    (tmp_path / "base.json").write_text(json.dumps({"cjk": {"z.py": 9}, "markers": {}, "names": []}), encoding="utf-8")
    assert lr.main(["--convert-to-characters"]) == 1                                        # a.py is not listed
    assert json.loads((tmp_path / "base.json").read_text(encoding="utf-8")).get("unit") is None


def test_across_the_change_of_unit_only_the_file_set_and_names_are_held_to_the_base():
    base = {"cjk": {"a.py": 3}, "markers": {}, "names": ["o_v2.py"]}                         # the base branch still counts lines (no unit)
    cur = {"unit": "characters", "cjk": {"a.py": 120}, "markers": {}, "names": ["o_v2.py"]}
    assert lr.compare_to_base(cur, base) == []                                              # counts are not comparable across units
    assert lr.compare_to_base({**cur, "cjk": {"a.py": 120, "b.py": 1}}, base) != []          # a new file is still refused
    assert lr.compare_to_base({**cur, "names": ["o_v2.py", "n_v3.py"]}, base) != []
    assert lr.compare_to_base(cur, {**cur}) == [] and lr.compare_to_base({**cur, "cjk": {"a.py": 121}}, {**cur}) != []      # same unit: a raise fails


def test_any_other_change_of_unit_is_refused():
    """Only none to characters is the conversion. A baseline that records another unit, or one that drops its unit, is not compared by skipping the counts."""
    cur = {"unit": "characters", "cjk": {"a.py": 1}, "markers": {}, "names": []}
    for base_unit in ("lines", "words"):
        why = lr.compare_to_base(cur, {**cur, "unit": base_unit})
        assert len(why) == 1 and "unit changed" in why[0] and base_unit in why[0]
    no_unit = {"cjk": {"a.py": 1}, "markers": {}, "names": []}
    assert lr.compare_to_base(cur, no_unit) == []                                           # the one-time conversion is still allowed
    back = lr.compare_to_base(no_unit, cur)                                                 # characters back to no unit: not a conversion
    assert len(back) == 1 and "unit changed" in back[0]
    assert lr.compare_to_base({**cur, "unit": "lines"}, no_unit) != []                       # none to something other than characters


# ---- the database ratchet (Zetrach-Solution/power-grid-dt-history#1776): psql shell-outs and SQL built by string formatting may only fall

P = "ps" + "ql"                                     # the program name, built so that this file does not spell a shell-out itself


@pytest.mark.parametrize("src", [
    "q = f'SELECT a FROM t WHERE k = {k}'\n",
    "q = f\"\"\"\n  select a\n  from t where k = '{k}'\n\"\"\"\n",
    "q = 'DELETE FROM t WHERE k = %s' % k\n",
    "q = 'INSERT INTO t VALUES ({})'.format(v)\n",
    "q = 'UPDATE t SET a = ' + v + ' WHERE b = 1'\n",
    "q = f'COPY {t} FROM STDIN WITH CSV'\n",
    "q = f'CREATE OR REPLACE VIEW {v} AS SELECT 1'\n",
    "q = f'GRANT SELECT ON {t} TO r'\n",
    "q = f'TRUNCATE {t}'\n",
])
def test_sql_built_by_string_formatting_is_found(src):
    assert [k for _, k in lr.sql_findings(src)] == ["formatted SQL"]


@pytest.mark.parametrize("src", [
    "run(['docker', 'exec', '-i', c, '" + P + "', '-U', u])\n",
    "exe = shutil.which('" + P + "')\n",
    "subprocess.run(['/usr/bin/" + P + "', '-d', d])\n",
    "os.system('" + P + " -d x -c q')\n",
    "os.system(f'docker exec {c} " + P + " -U {u} -c q')\n",
    "from dt import db\ndb." + P + "(['-tAc', q])\n",
    "from dt.db import client as dbc\ndbc." + P + "(['-tAc', q])\n",
    "import dt.db\ndt.db." + P + "(['-tAc', q])\n",
    "from dt.db import " + P + " as run_it\nrun_it(['-tAc', q])\n",
])
def test_a_psql_shell_out_is_found(src):
    assert [k for _, k in lr.sql_findings(src)] == ["psql shell-out"]


@pytest.mark.parametrize("src", [
    "q = 'SELECT a FROM t WHERE k = %s'\nrows(q, params=[k])\n",                          # a plain literal with bound params
    "q = sql.SQL('SELECT {} FROM {}').format(sql.Identifier(c), sql.Identifier(t))\n",   # psycopg composition
    "def f():\n    \"\"\"Runs SELECT a FROM t with " + P + " -c inside the container.\"\"\"\n",   # a docstring
    "# q = f'SELECT a FROM {t}' and " + P + " -U x\nx = 1\n",                               # a comment
    "msg = f'selected {n} rows from the register'\n",                                    # prose: no statement shape
    "msg = f'the {s} schema, which dbt has no grant on'\n",
    "msg = f'no " + P + " client on {path}'\n",
    "__all__ = ['text', 'rows', '" + P + "']\n",                                           # an export list names the function, it does not run it
    "x = obj." + P + "(1)\n",                                                              # a method of something that is not dt.db
    "if node.attr == '" + P + "':\n    pass\n",                                            # the name compared, not run
])
def test_what_is_not_a_finding(src):
    assert lr.sql_findings(src) == []


def test_one_statement_is_one_finding_and_lines_are_named():
    src = "x = 1\nq = ('SELECT a FROM t ' +\n     f'WHERE k = {k} AND j = {j}' + ' ORDER BY 1')\n"
    assert lr.sql_findings(src) == [(2, "formatted SQL")]
    src = "q = 'SELECT a FROM t WHERE ' + f'k = {k}'\n"                                     # the f-string alone does not read as SQL: the + does
    assert lr.sql_findings(src) == [(1, "formatted SQL")]
    src = "q = 'BEGIN; ' + f'SELECT a FROM t WHERE k = {k}'\n"                             # the f-string is the finding; the + is not counted again
    assert lr.sql_findings(src) == [(1, "formatted SQL")]


def test_shell_and_yaml_lines_that_run_psql_are_found_and_prose_is_not():
    text = "echo start\n" + P + " -U x -c 'select 1'\n# see the " + P + " manual\n  run: docker exec -i db " + P + " -d lab_database\n"
    assert lr.sql_findings(text, "run.sh") == [(2, "psql shell-out"), (4, "psql shell-out")]
    assert lr.sql_findings(text, "w.yml") == lr.sql_findings(text, "w.ps1") != []


def test_the_database_scanner_proves_it_detects_before_it_counts(monkeypatch):
    lr.prove_sql_detects()
    monkeypatch.setattr(lr, "SQL_STATEMENT", re.compile(r"(?!x)x"))                       # a pattern that matches nothing
    with pytest.raises(SystemExit, match="blind scanner"):
        lr.prove_sql_detects()


def test_scan_sql_counts_per_file_skips_exempt_and_other_types_and_reports_unparsable(tmp_path):
    files = _repo(tmp_path, {"a.py": "q = f'SELECT a FROM t WHERE k = {k}'\nr = f'SELECT b FROM u WHERE k = {k}'\n",
                             "tests/t.py": "q = f'SELECT a FROM t WHERE k = {k}'\n",
                             "run.sh": P + " -U x -c 'select 1'\n", "notes.md": P + " -U x\n", "bad.py": "def (\n", "ok.py": "x = 1\n"})
    counts, unparsable = lr.scan_sql(tmp_path, files)
    assert counts == {"a.py": 2, "run.sh": 1} and unparsable == ["bad.py"]


def test_a_rise_a_new_file_and_an_unparsable_file_fail_and_a_fall_passes():
    base = {"sql": {"a.py": 3}}
    assert lr.check_sql({"a.py": 2}, [], base) == []
    rose = lr.check_sql({"a.py": 4}, [], base)
    assert len(rose) == 1 and "count rose" in rose[0] and "#1776" in rose[0]
    assert "new file" in lr.check_sql({"a.py": 3, "b.py": 1}, [], base)[0]
    assert "does not parse" in lr.check_sql({}, ["c.py"], base)[0]
    assert lr.check_sql({"a.py": 1}, [], {}) != []                                         # a baseline without the section allows nothing


def test_the_sql_section_is_held_to_the_base_branch():
    assert lr.compare_sql_to_base({"sql": {"a.py": 2}}, {"sql": {"a.py": 3}}) == []
    assert lr.compare_sql_to_base({"sql": {"a.py": 4}}, {"sql": {"a.py": 3}}) != []
    assert lr.compare_sql_to_base({"sql": {"a.py": 3, "b.py": 1}}, {"sql": {"a.py": 3}}) != []
    assert lr.compare_sql_to_base({"sql": {"a.py": 9}}, {"cjk": {}}) == []                  # the introduction: the base has no section yet
    assert lr.compare_sql_to_base({"sql": {"a.py": 9}}, None) == []


def test_ratchet_down_lowers_the_sql_section_and_never_raises_it():
    base = {"cjk": {}, "markers": {}, "names": [], "sql": {"a.py": 3, "b.py": 2, "gone.py": 1}}
    new = lr.lowered({}, {}, [], base, {"a.py": 1, "b.py": 7, "c.py": 4})
    assert new["sql"] == {"a.py": 1, "b.py": 2}
    assert "sql" not in lr.lowered({}, {}, [], {"cjk": {}, "markers": {}, "names": []}, {"a.py": 1})


def test_the_repository_obeys_its_sql_baseline_and_the_baseline_is_not_raised():
    base = lr.load_baseline()
    assert "sql" in base
    counts, unparsable = lr.scan_sql(REPO)
    assert lr.check_sql(counts, unparsable, base) == []
    assert lr.compare_sql_to_base(base, lr.base_baseline()) == []
    assert base["sql"].get("dt/db/client.py", 0) <= 3                                       # the docker route and the psql() escape hatch only


def test_main_writes_checks_and_lowers_the_sql_section(tmp_path, monkeypatch, capsys):
    files = _repo(tmp_path, {"a.py": "q = f'SELECT a FROM t WHERE k = {k}'\n"})
    monkeypatch.setattr(lr, "ROOT", tmp_path)
    monkeypatch.setattr(lr, "BASELINE", tmp_path / "base.json")
    monkeypatch.setattr(lr, "tracked_files", lambda root=tmp_path: files)
    (tmp_path / "base.json").write_text(json.dumps({"unit": "characters", "cjk": {}, "markers": {}, "names": []}), encoding="utf-8")
    assert lr.main(["--check"]) == 1                                                        # no section yet: every finding is new
    assert "lines: 1 (formatted SQL)" in capsys.readouterr().out
    assert lr.main(["--write-sql-baseline"]) == 0 and lr.main(["--write-sql-baseline"]) == 2
    assert json.loads((tmp_path / "base.json").read_text(encoding="utf-8"))["sql"] == {"a.py": 1}
    assert lr.main(["--check"]) == 0
    (tmp_path / "a.py").write_text("q = f'SELECT a FROM t WHERE k = {k}'\nr = f'DELETE FROM t WHERE k = {k}'\n", encoding="utf-8")
    assert lr.main(["--check"]) == 1 and lr.main(["--ratchet-down"]) == 1
    (tmp_path / "a.py").write_text("q = 'SELECT a FROM t WHERE k = %s'\n", encoding="utf-8")
    assert lr.main(["--ratchet-down"]) == 0 and json.loads((tmp_path / "base.json").read_text(encoding="utf-8"))["sql"] == {}


# ---- the entry-point ratchet: no new runnable file outside Airflow, host_tasks.yaml and dbt; the list only shrinks

GUARD = 'if __name__ == "__main__":\n    main()\n'


@pytest.mark.parametrize("src, want", [
    (GUARD, True), ("if __name__=='__main__': main()\n", True), ("if '__main__' == __name__:\n    run()\n", True),
    ("def f():\n    return 1\n\n" + GUARD, True), ("x = (\n" + GUARD, True),                       # a file that does not parse is read as lines
    ("x = 1\n", False), ("# " + GUARD, False), ("src = 'if __name__ == \"__main__\":'\n", False),
    ("runpy.run_path(p, run_name='__main__')\n", False), ("ns = {'__name__': '__main__'}\n", False),
    ("if __name__ != '__main__':\n    x = 1\n", False)])
def test_a_main_guard_is_read_as_a_syntax_tree(src, want):
    assert lr.has_main_guard(src) is want


def test_scan_entry_points_judges_tests_and_skips_history_and_other_types(tmp_path):
    files = _repo(tmp_path, {"dt/run.py": GUARD, "tests/unit/test_x.py": GUARD, "dt/lib.py": "x = 1\n",
                             "dt/archive/once.py": GUARD, "run.sh": GUARD, "notes.md": GUARD})
    assert lr.scan_entry_points(tmp_path, files) == ["dt/run.py", "tests/unit/test_x.py"]


def test_a_new_entry_point_fails_and_a_retired_one_must_leave_the_list():
    base = {"entry_points": ["a.py", "b.py"]}
    assert lr.check_entry_points(["a.py", "b.py"], base) == []
    new = lr.check_entry_points(["a.py", "b.py", "c.py"], base)
    assert len(new) == 1 and new[0].startswith("c.py: a new runnable entry point") and "Airflow" in new[0] and "host_tasks.yaml" in new[0]
    gone = lr.check_entry_points(["a.py"], base)
    assert len(gone) == 1 and gone[0].startswith("b.py: listed") and "delete it from the list" in gone[0]
    assert lr.check_entry_points(["a.py"], {}) != []                                           # a baseline without the section allows nothing
    assert lr.check_entry_points(["a.py", "b.py"], {"entry_points": ["b.py", "a.py"]}) != []    # unsorted
    assert lr.check_entry_points(["a.py"], {"entry_points": ["a.py", "a.py"]}) != []            # duplicated


def test_the_entry_points_section_is_held_to_the_base_branch_and_lowered_never_raised():
    assert lr.compare_entry_points_to_base({"entry_points": ["a.py"]}, {"entry_points": ["a.py", "b.py"]}) == []
    assert lr.compare_entry_points_to_base({"entry_points": ["a.py", "c.py"]}, {"entry_points": ["a.py"]}) != []
    assert lr.compare_entry_points_to_base({"entry_points": ["a.py"]}, {"cjk": {}}) == []          # the introduction: the base has no section
    base = {"cjk": {}, "markers": {}, "names": [], "entry_points": ["a.py", "b.py"]}
    assert lr.lowered({}, {}, [], base, entry_points=["a.py", "c.py"])["entry_points"] == ["a.py"]


def test_main_checks_and_lowers_the_entry_points_section(tmp_path, monkeypatch, capsys):
    files = _repo(tmp_path, {"a.py": GUARD, "b.py": GUARD})
    monkeypatch.setattr(lr, "ROOT", tmp_path)
    monkeypatch.setattr(lr, "BASELINE", tmp_path / "base.json")
    monkeypatch.setattr(lr, "tracked_files", lambda root=tmp_path: files)
    (tmp_path / "base.json").write_text(json.dumps({"unit": "characters", "cjk": {}, "markers": {}, "names": [], "sql": {}}), encoding="utf-8")
    assert lr.main(["--check"]) == 1                                                        # no section yet: every entry point is new
    assert lr.main(["--write-entry-points-baseline"]) == 0 and lr.main(["--write-entry-points-baseline"]) == 2
    assert json.loads((tmp_path / "base.json").read_text(encoding="utf-8"))["entry_points"] == ["a.py", "b.py"]
    assert lr.main(["--check"]) == 0
    capsys.readouterr()
    (tmp_path / "c.py").write_text(GUARD, encoding="utf-8")
    monkeypatch.setattr(lr, "tracked_files", lambda root=tmp_path: files + ["c.py"])
    assert lr.main(["--check"]) == 1 and lr.main(["--ratchet-down"]) == 1                  # a new one is refused, never written in
    assert "c.py: a new runnable entry point" in capsys.readouterr().out
    (tmp_path / "c.py").unlink()
    (tmp_path / "b.py").write_text("x = 1\n", encoding="utf-8")
    monkeypatch.setattr(lr, "tracked_files", lambda root=tmp_path: files)
    assert lr.main(["--check"]) == 1                                                        # b.py lost its guard: the list must shrink
    assert lr.main(["--ratchet-down"]) == 0 and json.loads((tmp_path / "base.json").read_text(encoding="utf-8"))["entry_points"] == ["a.py"]
    assert lr.main(["--check"]) == 0


def test_the_repository_obeys_its_entry_point_list_sorted_equal_to_head_and_not_raised():
    base = lr.load_baseline()
    listed = base["entry_points"]
    assert listed == sorted(set(listed))
    found = lr.scan_entry_points(REPO)
    assert lr.check_entry_points(found, base) == []
    assert listed == found                                                                   # the list is exactly the tree's runnable files
    assert lr.compare_entry_points_to_base(base, lr.base_baseline()) == []


# ---- the naming ratchet: the names the naming registry retires may only fall, per file (migration step A11)

REGISTRY_TEXT = (REPO / lr.NAMING_REGISTRY).read_text(encoding="utf-8")


def _registry():
    import yaml
    return yaml.safe_load(REGISTRY_TEXT)["names"]


@pytest.mark.parametrize("src, want", [
    ("DT_DB_CONTAINER=pgdt-db python governance/verify.py", 0), ("docker exec pgdt-db psql -d lab_database", 1),
    ("FROM lab_data.substation_master", 1), ("the lab database and the lab schemas", 2), ("the Windows account lab-db", 1),
    ("task PGDT_StartLabStack runs governance/start_lab_stack.ps1", 2), ("the lab_stack folder", 1), ("Lab list", 1),
    ("the frozen baseline on port 55432", 0), ("PGDT_FROZEN_CONTAINER_NAME", 0), ("label, labels, collaboration, laboratory", 0), ("pgdt-db, pgdt_db", 0)])
def test_the_retired_names_are_counted_and_the_kept_name_and_lookalikes_are_not(src, want):
    assert lr.naming_count(src, "x.md") == want


def test_the_naming_scanner_proves_it_detects_before_it_counts(monkeypatch):
    lr.prove_naming_detects()
    monkeypatch.setattr(lr, "NAMING_RETIRED", re.compile(r"(?!)"))
    with pytest.raises(SystemExit):
        lr.prove_naming_detects()
    monkeypatch.setattr(lr, "NAMING_RETIRED", re.compile(r"lab", re.I))                         # would count every label
    with pytest.raises(SystemExit):
        lr.prove_naming_detects()


def test_the_path_counts_the_registry_section_does_not_and_history_is_skipped(tmp_path):
    model = "a: 1  # lab_database\nnames:\n  retired:\n    - {name: lab_database, target: pgdt_db}\n  # lab_data\nconcerns: lab_data\n"
    files = _repo(tmp_path, {"governance/start_lab_stack.ps1": "Write-Host lab_database\n", "docs/a.md": "the lab database\n",
                             lr.NAMING_REGISTRY: model, "docs/decisions/0001-x.md": "lab_database\n", "db/migrate_099_x.sql": "lab_data\n",
                             "dt/archive/once.py": "x = 'lab_database'\n", "data/x.csv": "lab\n", "img/lab-logo.png": "", "ok.py": "label = 1\n"})
    assert lr.scan_naming(tmp_path, files) == {"governance/start_lab_stack.ps1": 2, "docs/a.md": 1, lr.NAMING_REGISTRY: 2, "img/lab-logo.png": 1}
    assert lr.registry_line_numbers(model) == {1, 2, 3, 4}                                       # the key line to the next top-level key
    assert lr.naming_line_numbers(model, lr.NAMING_REGISTRY) == [1, 6]
    assert lr.registry_line_numbers("concerns: {}\n") == set()


def test_a_rise_and_a_new_file_fail_a_fall_passes_and_the_section_is_held_to_the_base():
    base = {"naming": {"a.md": 3}}
    assert lr.check_naming({"a.md": 2}, base) == []
    rose = lr.check_naming({"a.md": 4}, base)
    assert len(rose) == 1 and "count rose" in rose[0] and "naming registry" in rose[0]
    assert "new file" in lr.check_naming({"a.md": 3, "b.md": 1}, base)[0]
    assert lr.check_naming({"a.md": 1}, {}) != []                                                # a baseline without the section allows nothing
    assert lr.compare_naming_to_base({"naming": {"a.md": 2}}, {"naming": {"a.md": 3}}) == []
    assert lr.compare_naming_to_base({"naming": {"a.md": 4}}, {"naming": {"a.md": 3}}) != []
    assert lr.compare_naming_to_base({"naming": {"a.md": 3, "b.md": 1}}, {"naming": {"a.md": 3}}) != []
    assert lr.compare_naming_to_base({"naming": {"a.md": 9}}, {"cjk": {}}) == []                # the introduction: the base has no section yet
    new = lr.lowered({}, {}, [], {"cjk": {}, "markers": {}, "names": [], "naming": {"a.md": 3, "b.md": 2, "gone.md": 1}},
                     naming_counts={"a.md": 1, "b.md": 7, "c.md": 4})
    assert new["naming"] == {"a.md": 1, "b.md": 2}


def test_main_writes_checks_and_lowers_the_naming_section(tmp_path, monkeypatch, capsys):
    files = _repo(tmp_path, {"a.md": "the lab database\n"})
    monkeypatch.setattr(lr, "ROOT", tmp_path)
    monkeypatch.setattr(lr, "BASELINE", tmp_path / "base.json")
    monkeypatch.setattr(lr, "tracked_files", lambda root=tmp_path: files)
    (tmp_path / "base.json").write_text(json.dumps({"unit": "characters", "cjk": {}, "markers": {}, "names": [], "sql": {}, "entry_points": []}),
                                        encoding="utf-8")
    assert lr.main(["--check"]) == 1                                                              # no section yet: every retired name is new
    assert "a.md: 1 retired names" in capsys.readouterr().out
    assert lr.main(["--write-naming-baseline"]) == 0 and lr.main(["--write-naming-baseline"]) == 2
    assert json.loads((tmp_path / "base.json").read_text(encoding="utf-8"))["naming"] == {"a.md": 1}
    assert lr.main(["--check"]) == 0
    (tmp_path / "a.md").write_text("the lab database\npsql -d lab_database\n", encoding="utf-8")
    assert lr.main(["--check"]) == 1 and lr.main(["--ratchet-down"]) == 1
    assert "lines: 1, 2" in capsys.readouterr().out
    (tmp_path / "a.md").write_text("the warehouse database\n", encoding="utf-8")
    assert lr.main(["--ratchet-down"]) == 0 and json.loads((tmp_path / "base.json").read_text(encoding="utf-8"))["naming"] == {}


def test_the_registry_and_the_scan_agree():
    reg = _registry()
    for e in reg["retired"]:
        assert {"name", "kind", "target", "stage"} <= set(e) and e["stage"] in (1, 2, 3), e
        assert e["target"] != "open" or e.get("decide"), f"{e['name']}: an open target names who decides"
        if e.get("ratchet", True):
            assert lr.NAMING_RETIRED.search(e["name"]), f"{e['name']}: retired, but the scan's pattern does not count it"
    kept = [e["name"] for e in reg["unchanged"]["names"]]
    assert "the frozen baseline's container" in kept and not lr.NAMING_RETIRED.search("the frozen baseline")   # Paper A's baseline is never renamed nor counted
    assert set(reg["unchanged"]["paths"]) <= set(lr.NAMING_EXEMPT), "a path the registry keeps unchanged is counted by the scan"
    assert set(lr.NAMING_EXEMPT) - set(reg["unchanged"]["paths"]) == {"governance/lint_ratchet.py", "tests/unit/test_lint_ratchet.py",
                                                                        "governance/lint_baseline.json"}


def test_live_docker_targets_are_not_throwaway_names():
    """The separator rule: a live container or volume never matches the throwaway grammar, read from the two places that enforce it."""
    features = (REPO / "dt" / "grid" / "features.py").read_text(encoding="utf-8")
    rehearsal = (REPO / "db" / "rehearsal" / "lib.sh").read_text(encoding="utf-8")
    grammars = re.findall(r'THROWAWAY_NAME = re\.compile\(r"([^"]+)"\)', features) + re.findall(r'reh_name_ok\(\) \{\n.*?=~ \^?([^ $]+)\$? \]\]',
                                                                                                  rehearsal, re.S)
    assert len(grammars) == 2, "the throwaway grammar moved: read it again from dt/grid/features.py and db/rehearsal/lib.sh"
    live = [e["target"] for e in _registry()["retired"] if e["kind"] in ("container", "volume") and e["target"] != "open"]
    assert live == ["pgdt-db", "pgdt-db-data"]
    for g in grammars:
        assert re.fullmatch(g, "pgdt_db") and not any(re.fullmatch(g, t) for t in live), (g, live)


def test_the_alias_map_is_not_counted_holds_only_its_own_strings_and_fails_closed():
    block = '# naming-aliases-begin\nLIVE = {"pgdt_db": "lab_database"}\n# naming-aliases-end\n'
    text = '"""The map."""\n' + block + 'x = "lab_database"\n'
    assert lr.naming_count(text, lr.NAMING_ALIASES) == 1                                         # only the line after the block
    assert lr.naming_count(text, "dt/other.py") == 2                                             # the block is exempt in the map's file only
    assert lr.alias_block_line_numbers(text) == {1, 2, 3} and lr.alias_block_strays(text) == []
    commented = text.replace('"lab_database"}', '"lab_database"}  # the lab database', 1)
    assert lr.alias_block_strays(commented) == [3]                                               # a comment in the block is not a hiding place
    unclosed = text.replace("# naming-aliases-end\n", "")
    assert lr.alias_block_line_numbers(unclosed) == set() and lr.naming_count(unclosed, lr.NAMING_ALIASES) == 2   # a begin with no end hides nothing


def test_the_repository_alias_map_is_the_registry_s_targets_and_nothing_else():
    spec = importlib.util.spec_from_file_location("retired_names", REPO / lr.NAMING_ALIASES)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    text = (REPO / lr.NAMING_ALIASES).read_text(encoding="utf-8")
    assert lr.alias_block_line_numbers(text) and lr.check_alias_map(REPO) == []
    pairs = {**m.LIVE, **m.SETTINGS}
    block = "\n".join(text.splitlines()[i] for i in sorted(lr.alias_block_line_numbers(text)))
    assert set(re.findall(r'"([^"]*)"', block)) == set(pairs) | set(pairs.values())                # the block holds the map's strings only
    targets = {e["name"]: e["target"] for e in _registry()["retired"]}
    for new, old in pairs.items():
        assert targets.get(old) == new, f"{old} -> {new}: the registry gives {targets.get(old)!r}"
        assert not lr.NAMING_RETIRED.search(new) and lr.NAMING_RETIRED.search(old)
    assert len(set(pairs.values())) == len(pairs)                                                 # one new name per retired one
    by_target = {e["target"]: e for e in _registry()["retired"] if e.get("host_setting")}
    for new, setting in m.HOST_NAMED.items():                                                       # a name a host gives is the registry's too
        assert by_target[new]["host_setting"] == setting and by_target[new].get("ratchet") is False, new
    frozen = [e for e in _registry()["unchanged"]["names"] if e.get("host_setting") == m.FROZEN_SETTING]
    assert len(frozen) == 1 and "frozen baseline" in frozen[0]["name"]


# ---- forbidden names: a person's name is refused in every file and path, and the tree holds it only as a digest (the ruling of 2026-12-03)

def _probe(*words):
    """FORBIDDEN_NAMES-shaped pairs for stand-in words: the real name is written nowhere, not even here."""
    import hashlib
    return tuple((len(w), hashlib.sha256(w.encode("utf-8")).hexdigest()) for w in words)


KANJI = chr(0x6c34) + chr(0x6728)          # a stand-in two-character name, built with chr() as this file holds no CJK character


def test_the_forbidden_names_are_the_registry_s_and_are_digests_only():
    reg = [(e["length"], e["sha256"]) for e in _registry()["forbidden"]]
    assert reg == list(lr.FORBIDDEN_NAMES) and len(reg) >= 2
    for n, d in lr.FORBIDDEN_NAMES:
        assert isinstance(n, int) and n > 1 and re.fullmatch(r"[0-9a-f]{64}", d)


@pytest.mark.parametrize("src, want", [
    ("DT_DB_CONTAINER=qzxwv_db", 1), ("QZXWV_DB_FROZEN", 1), ("QzxwvLabDatabase_Backup", 1), ("qzxwv-lab-unit-2 and qzxwv_pg_data", 2),
    ("the " + KANJI + chr(0x7814), 1), ("q z x w v", 0), ("qzxw", 0), ("pgdt-db", 0)])
def test_a_forbidden_name_is_found_in_any_case_inside_identifiers_and_in_either_script(src, want):
    assert lr.forbidden_count(src, _probe("qzxwv", KANJI)) == want


def test_the_forbidden_scan_reads_every_file_and_path_and_exempts_none_not_even_an_applied_migration(tmp_path):
    files = _repo(tmp_path, {"docs/decisions/0001-x.md": "qzxwv_db\n", "tests/unit/test_lint_ratchet.py": "QZXWV\n", "data/x.csv": "a,qzxwv\n",
                             "img/qzxwv-logo.png": "", "db/migrate_001_x.sql": "-- on qzxwv_db\n", "ok.py": "label = 1\n"})
    probe = _probe("qzxwv")
    assert lr.scan_forbidden(tmp_path, files, probe) == {"docs/decisions/0001-x.md": 1, "tests/unit/test_lint_ratchet.py": 1,
                                                         "data/x.csv": 1, "img/qzxwv-logo.png": 1, "db/migrate_001_x.sql": 1}
    bad = lr.check_forbidden({"ok.py": 1})
    assert len(bad) == 1 and bad[0].startswith("ok.py: 1 occurrence")


def test_the_forbidden_scanner_proves_it_detects_before_it_reports(monkeypatch):
    lr.prove_forbidden_detects()
    monkeypatch.setattr(lr, "_FORBIDDEN_WORD", re.compile(r"(?!)"))
    with pytest.raises(SystemExit):
        lr.prove_forbidden_detects()


def test_the_repository_carries_no_forbidden_name():
    assert lr.check_forbidden(lr.scan_forbidden(REPO)) == []
    assert not hasattr(lr, "FORBIDDEN_KEPT")                       # applied migrations are not exempt: their edits go through --repair


# ---- forbidden addresses: no address of our own hosts' networks in any file or path, held only as a digest (the public repository, 2026-12-03)

DOC_NET = _probe("192.0.2.0/24")[0][1]       # a documentation network (RFC 5737) standing in for the real one, which is written nowhere


def test_the_forbidden_networks_are_digests_only():
    assert len(lr.FORBIDDEN_NETWORKS) >= 1
    for prefix, digest in lr.FORBIDDEN_NETWORKS:
        assert isinstance(prefix, int) and 8 <= prefix <= 32 and re.fullmatch(r"[0-9a-f]{64}", digest)


@pytest.mark.parametrize("src, want", [
    ("https://192.0.2.53:8443/api/v1/copy", 1), ("allow from 192.0.2.0/24 only", 1), ("binds: [\"192.0.2.53:8443\"]", 1), ("192.0.2.1, 192.0.2.254", 2),
    ("192.0.3.1", 0), ("192.0.2.256", 0), ("1.192.0.2.53", 0), ("192.0.2", 0), ("10.0.0.1 127.0.0.1", 0)])
def test_an_address_of_a_forbidden_network_is_found_in_urls_ranges_and_lists(src, want):
    assert lr.forbidden_address_count(src, ((24, DOC_NET),)) == want


def test_the_forbidden_address_scan_reads_every_file_and_path_and_exempts_none(tmp_path):
    files = _repo(tmp_path, {"RUNBOOK.md": "curl https://192.0.2.53:8443/x\n", "conf/x.ps1": "$Remote = '192.0.2.0/24'\n",
                             "img/192.0.2.9.png": "", "data/x.bin": "\x00192.0.2.7\x00", "ok.py": "v = '1.2.3.4'\n"})
    assert lr.scan_forbidden_addresses(tmp_path, files, ((24, DOC_NET),)) == {"RUNBOOK.md": 1, "conf/x.ps1": 1, "img/192.0.2.9.png": 1,
                                                                              "data/x.bin": 1}
    bad = lr.check_forbidden_addresses({"ok.py": 2})
    assert len(bad) == 1 and bad[0].startswith("ok.py: 2 address(es)") and "host.env.template" in bad[0]


def test_the_forbidden_address_scanner_proves_it_detects_before_it_reports(monkeypatch):
    lr.prove_forbidden_addresses_detect()
    monkeypatch.setattr(lr, "_IPV4_LITERAL", re.compile(r"(?!)"))
    with pytest.raises(SystemExit):
        lr.prove_forbidden_addresses_detect()


def test_the_repository_carries_no_address_of_a_forbidden_network():
    assert lr.check_forbidden_addresses(lr.scan_forbidden_addresses(REPO)) == []


def test_the_repository_obeys_its_naming_baseline_and_the_baseline_is_not_raised():
    base = lr.load_baseline()
    assert "naming" in base
    assert lr.check_naming(lr.scan_naming(REPO), base) == []
    assert lr.compare_naming_to_base(base, lr.base_baseline()) == []


# ---- relative Markdown links: every one names a tracked file or folder (architecture review, action 7)

def test_links_are_found_outside_code_and_footnotes_are_not_links():
    text = "\n".join(["See [a](a.md) and ![img](pics/x.png \"title\").", "`[not](code.md)` and [b](<b c.md>)",
                      "```bash", "[inside](fence.md)", "```", "[ref]: refs/r.md", "[^1]: a footnote, not a link",
                      "~~~~", "[x](tilde.md)", "~~~", "[still](fenced.md)", "~~~~", "[[wiki]](prose)"])
    assert lr.markdown_links(text) == [(1, "a.md"), (1, "pics/x.png"), (2, "<b c.md>"), (6, "refs/r.md"), (13, "prose")]


@pytest.mark.parametrize("source,target,want", [
    ("docs/a.md", "b.md", "docs/b.md"), ("docs/a.md", "../README.md", "README.md"), ("docs/a.md", "./x/y.md#part", "docs/x/y.md"),
    ("docs/a.md", "/RUNBOOK.md", "RUNBOOK.md"), ("docs/a.md", "b%20c.md", "docs/b c.md"), ("docs/a.md", "<b c.md>", "docs/b c.md"),
    ("docs/a.md", "https://example.org/x.md", None), ("docs/a.md", "mailto:x@example.org", None), ("docs/a.md", "#anchor", None),
    ("docs/a.md", "../../outside.md", "../outside.md")])
def test_a_link_resolves_from_the_linking_file(source, target, want):
    assert lr.link_path(source, target) == want


def test_dead_links_names_each_missing_target_and_skips_history(tmp_path):
    files = _repo(tmp_path, {"README.md": "[ok](docs/a.md) [folder](docs) [dead](docs/gone.md#x) [web](https://example.org)\n",
                             "docs/a.md": "[up](../README.md)\n[sibling repo](../../pgdt-ops/x.md)\n",
                             "docs/archive/old.md": "[moved](gone.md)\n",
                             "docs/b.txt": "[not markdown](gone.md)\n"})
    out = lr.dead_links(tmp_path, files)
    assert [x.split(" (")[0] for x in out] == ["README.md:1: docs/gone.md#x", "docs/a.md:2: ../../pgdt-ops/x.md"]


def test_the_repository_has_no_dead_relative_markdown_link():
    """Over the repository's tracked files (git ls-files), so a change to a document alone is checked."""
    dead = lr.dead_links(REPO)
    assert dead == [], "dead relative links:\n" + "\n".join(dead)
