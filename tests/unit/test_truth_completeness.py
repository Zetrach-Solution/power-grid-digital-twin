"""The truth_completeness generator: the rule, the comparison, and a check that bites (IWA-134)."""
import pandas as pd
import pytest

from dt.validate import truth_completeness as TC


def _inputs():
    banks = pd.DataFrame([
        # KANSAI A: two names share key A; ids b1, b2, b2 -> 2 distinct banks
        ("KANSAI", "A1", "b1"), ("KANSAI", "A1", "b2"), ("KANSAI", "A2", "b2"),
        ("KANSAI", "B", "c1"),                     # 1 bank, roster units 3 -> incomplete
        ("KANSAI", "C", "d1"),                     # no roster match -> units NULL
        ("KANSAI", "Z", "z1"),                     # not in the key map -> dropped
        ("CHUBU", "D", "e1"), ("CHUBU", "D", "e2"),  # two roster rows -> two rows
        ("TEPCO", "T", "t1"),                      # bank rule row, plus the constant row
    ], columns=["utility", "equipment_name", "equipment_id"])
    keymap = pd.DataFrame([
        ("KANSAI", "A1", "A"), ("KANSAI", "A2", "A"), ("KANSAI", "B", "B"),
        ("KANSAI", "C", "C"), ("CHUBU", "D", "D"), ("TEPCO", "T", "T"),
        ("TEPCO", "U", "U"),                       # TEPCO key with no FY2024 banks
    ], columns=["utility", "src_name", "key"])
    roster = pd.DataFrame([
        ("KANSAI", "A変電所", 2), ("KANSAI", "B開閉所", 3),  # cjk-ok: data
        ("CHUBU", "D変電所", 2), ("CHUBU", "D配電塔", 0),  # cjk-ok: data
        ("TEPCO", "T変電所", 1),  # cjk-ok: data
    ], columns=["utility", "name", "units"])
    return banks, keymap, roster


def _row(df, u, k):
    return sorted(TC._rows_by_key(df)[(u, k)].elements(), key=str)


# ── the rule ─────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("n_bank,units,want", [
    (3, 2, True),       # n_bank above units
    (2, 2, True),       # equal
    (1, 2, False),      # below
    (5, 0, False),      # units = 0 is never complete
    (0, 0, False),
    (2, None, None),    # units NULL -> NULL, as SQL's three-valued AND gives
])
def test_rule(n_bank, units, want):
    assert TC.is_complete(n_bank, units) is want


def test_roster_key_strips_all_three_suffixes():
    assert TC.roster_key("A変電所") == "A"  # cjk-ok: data
    assert TC.roster_key("B開閉所") == "B"  # cjk-ok: data
    assert TC.roster_key("C配電塔") == "C"  # cjk-ok: data


def test_rebuild_follows_the_archive_rule():
    t = TC.rebuild(*_inputs())
    assert _row(t, "KANSAI", "A") == [(2, 2, True)]
    assert _row(t, "KANSAI", "B") == [(1, 3, False)]
    assert _row(t, "KANSAI", "C") == [(1, None, None)]
    assert ("KANSAI", "Z") not in TC._rows_by_key(t)
    assert _row(t, "CHUBU", "D") == [(2, 0, False), (2, 2, True)]
    assert _row(t, "TEPCO", "T") == [(1, 1, True), (99, 1, True)]
    assert _row(t, "TEPCO", "U") == [(99, 1, True)]
    assert len(t) == 8
    assert list(t.columns) == TC.COLUMNS


def test_rebuild_is_order_independent():
    b, k, r = _inputs()
    a = TC.rebuild(b, k, r)
    z = TC.rebuild(b.iloc[::-1], k.iloc[::-1], r.iloc[::-1])
    pd.testing.assert_frame_equal(a, z)


# ── the comparison ───────────────────────────────────────────────────────────

def test_identical_tables_pass():
    t = TC.rebuild(*_inputs())
    res = TC.compare(t, t.copy(), TC.SCHEMA)
    assert res["identical"], TC.report(res)


def test_planted_difference_fails():
    t = TC.rebuild(*_inputs())
    live = t.copy()
    i = live.index[(live.utility == "KANSAI") & (live.key == "B")][0]
    live.loc[i, "units"] = 1                                  # a different value
    live.loc[i, "complete"] = True
    live = live[~((live.utility == "KANSAI") & (live.key == "C"))]   # a row missing from live
    live = pd.concat([live, pd.DataFrame([("OKINAWA", "X", 1, 1, True)], columns=TC.COLUMNS)])
    live = TC.normalise(live)
    res = TC.compare(t, live, TC.SCHEMA)
    assert not res["identical"]
    assert [k for k, *_ in res["different"]] == [("KANSAI", "B")]
    assert res["different"][0][1:] == ([(1, 1, True)], [(1, 3, False)])
    assert [k for k, _ in res["extra"]] == [("KANSAI", "C")]
    assert [k for k, _ in res["missing"]] == [("OKINAWA", "X")]


def test_duplicate_row_counts_matter():
    t = TC.rebuild(*_inputs())
    tepco_t = t[(t.utility == "TEPCO") & (t.key == "T") & (t.n_bank == 99)]
    live = TC.normalise(pd.concat([t, tepco_t]))              # one row too many under a key
    res = TC.compare(t, live, TC.SCHEMA)
    assert not res["identical"]
    assert res["different"][0][0] == ("TEPCO", "T")


def test_null_is_not_false():
    t = TC.rebuild(*_inputs())
    live = t.copy()
    live["complete"] = live["complete"].fillna(False)
    res = TC.compare(t, TC.normalise(live), TC.SCHEMA)
    assert not res["identical"]
    assert [k for k, *_ in res["different"]] == [("KANSAI", "C")]


@pytest.mark.parametrize("side", ["rebuilt", "live"])
def test_empty_side_never_passes(side):
    t = TC.rebuild(*_inputs())
    empty = TC.normalise(pd.DataFrame(columns=TC.COLUMNS))
    res = TC.compare(empty, t, TC.SCHEMA) if side == "rebuilt" else TC.compare(t, empty, TC.SCHEMA)
    assert not res["identical"]
    assert res["problems"]


def test_both_empty_never_passes():
    empty = TC.normalise(pd.DataFrame(columns=TC.COLUMNS))
    res = TC.compare(empty, empty, TC.SCHEMA)
    assert not res["identical"]
    assert len(res["problems"]) == 2


def test_schema_difference_fails():
    t = TC.rebuild(*_inputs())
    schema = [("utility", "text"), ("key", "text"), ("n_bank", "integer"),
              ("units", "integer"), ("complete", "boolean")]
    res = TC.compare(t, t.copy(), schema)
    assert not res["identical"]


# ── the command line, with the database replaced ─────────────────────────────

def test_main_exit_codes(monkeypatch, capsys):
    b, k, r = _inputs()
    good = TC.rebuild(b, k, r)
    monkeypatch.setattr(TC, "load_inputs", lambda: (b, k, r))
    monkeypatch.setattr(TC, "load_live", lambda: (good.copy(), list(TC.SCHEMA)))
    assert TC.main(["--check"]) == 0
    bad = good.copy()
    bad.loc[0, "n_bank"] = 7
    monkeypatch.setattr(TC, "load_live", lambda: (TC.normalise(bad), list(TC.SCHEMA)))
    assert TC.main(["--check"]) == 1
    assert "NOT IDENTICAL" in capsys.readouterr().out
