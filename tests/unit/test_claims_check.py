"""The claims check: a committed account must be its template rendered from key_numbers.json, with one non-figure token and no second resolver."""
import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from dt.publish import area_lines as al  # noqa: E402
from dt.publish import claims_check as cc  # noqa: E402

KN = {"_provenance": {"generated": "2026-10-16 13:59"}, "regions": 10, "stations": {"headline": 5968}}
TPL = "Key numbers of {kn_generated}: {kn:stations.headline} stations in {kn:regions} areas.\n"
ACCOUNT = "Key numbers of 2026-10-16 13:59: 5,968 stations in 10 areas.\n"


def _folder(tmp_path, tpl=TPL, account=ACCOUNT):
    (tmp_path / "x.tpl.md").write_text(tpl, encoding="utf-8")
    if account is not None:
        (tmp_path / "x.md").write_text(account, encoding="utf-8")
    return tmp_path


def test_a_committed_account_that_is_its_template_rendered_passes(tmp_path):
    assert cc.check(_folder(tmp_path), KN) == []


def test_it_bites_when_a_key_changes_or_a_figure_is_typed_over(tmp_path):
    folder = _folder(tmp_path)
    changed = json.loads(json.dumps(KN))
    changed["stations"]["headline"] = 5967
    problems = cc.check(folder, changed)
    assert len(problems) == 1 and "x.md differs from x.tpl.md" in problems[0] and "5,967" in problems[0]
    _folder(tmp_path, account=ACCOUNT.replace("5,968", "5,970"))
    assert cc.check(tmp_path, KN)


def test_it_bites_on_a_missing_generated_stamp_and_an_unknown_kn_token(tmp_path):
    folder = _folder(tmp_path)
    no_stamp = {k: v for k, v in KN.items() if k != "_provenance"}
    assert "_provenance.generated" in cc.check(folder, no_stamp)[0]
    blank = dict(KN, _provenance={"generated": " "})
    assert cc.check(folder, blank)
    _folder(tmp_path, tpl=TPL.replace("{kn_generated}", "{kn_when}"))
    problems = cc.check(tmp_path, KN)
    assert problems and "{kn_when}" in problems[0] and "{kn_generated}" in problems[0]


def test_fill_stays_numeric_only_and_an_unfilled_or_missing_key_fails(tmp_path):
    with pytest.raises(al.AreaLinesStop):
        al.fill("{kn_generated}", KN, "x")                                                 # fill() does not learn the stamp
    _folder(tmp_path, tpl=TPL.replace("{kn:regions}", "{kn:no.such.key}"))
    assert "no.such.key" in cc.check(tmp_path, KN)[0]
    _folder(tmp_path, tpl=TPL + "{unfilled}\n")
    assert cc.check(tmp_path, KN)


def test_a_template_without_an_account_and_an_empty_folder_both_fail(tmp_path):
    assert "no committed account" in cc.check(_folder(tmp_path, account=None), KN)[0]
    empty = tmp_path / "empty"
    empty.mkdir()
    assert "examine nothing" in cc.check(empty, KN)[0]


def test_line_endings_do_not_matter(tmp_path):
    folder = _folder(tmp_path)
    (folder / "x.md").write_bytes(ACCOUNT.replace("\n", "\r\n").encode("utf-8"))
    assert cc.check(folder, KN) == []


def test_main_exits_one_on_a_difference_and_zero_when_it_holds(tmp_path, capsys):
    folder = _folder(tmp_path)
    kn = tmp_path / "kn.json"
    kn.write_text(json.dumps(KN), encoding="utf-8")
    assert cc.main(["--check", "--key-numbers", str(kn), "--claims", str(folder)]) == 0
    kn.write_text(json.dumps(dict(KN, regions=9)), encoding="utf-8")
    assert cc.main(["--check", "--key-numbers", str(kn), "--claims", str(folder)]) == 1
    assert "FAIL" in capsys.readouterr().out


def test_render_writes_each_account_the_check_then_holds_and_writes_nothing_when_a_template_stops(tmp_path, capsys):
    folder = _folder(tmp_path, account="a stale account\n")
    (folder / "y.tpl.md").write_text("{kn:regions} areas\n", encoding="utf-8")
    kn = tmp_path / "kn.json"
    kn.write_text(json.dumps(KN), encoding="utf-8")
    assert cc.main(["--render", "--key-numbers", str(kn), "--claims", str(folder)]) == 0
    assert (folder / "x.md").read_bytes() == ACCOUNT.encode("utf-8") and (folder / "y.md").read_bytes() == b"10 areas\n"     # LF, as render() gives it
    assert "rendered" in capsys.readouterr().out and cc.check(folder, KN) == []
    (folder / "y.tpl.md").write_text("{kn:no.such.key} areas\n", encoding="utf-8")
    (folder / "x.md").write_text("a stale account\n", encoding="utf-8")
    with pytest.raises(al.AreaLinesStop):
        cc.main(["--render", "--key-numbers", str(kn), "--claims", str(folder)])
    assert (folder / "x.md").read_text(encoding="utf-8") == "a stale account\n"          # stopped before any account was written
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(al.AreaLinesStop):
        cc.write_accounts(empty, KN)


def test_check_and_render_are_one_mode_each():
    for argv in ([], ["--check", "--render"]):
        with pytest.raises(SystemExit) as e:
            cc.main(argv)
        assert e.value.code == 2


def test_the_committed_claims_render_from_the_committed_key_numbers():
    kn = json.loads((ROOT / "docs" / "key_numbers.json").read_text(encoding="utf-8"))
    assert cc.check(ROOT / "docs" / "product" / "claims", kn) == []
