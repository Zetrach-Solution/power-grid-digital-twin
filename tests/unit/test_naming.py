"""Tests for station name normalisation.

These cases are not invented. Each one is a shape that appears in a utility's
published naming and that broke a join at some point.
"""
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from dt.core.naming import norm2, norm2_blend  # noqa: E402


# cjk-ok-begin: data (published station names and the keys they normalise to)
@pytest.mark.parametrize("raw,expected", [
    ("北野変電所", "北野"),
    ("三原変", "三原"),                      # Chugoku contracts the suffix
    ("上野SS", "上野"),
    ("与根配変1号", "与根"),
    ("東京都西東京市配電塔", "東京都西東京市"),
    ("１２３号変電所", "号"),                 # full-width digits fold, leading digits drop
])
# cjk-ok-end
def test_suffix_and_width_folding(raw, expected):
    assert norm2(raw) == expected


def test_bracketed_substation_wins_over_leading_switching_station():
    # "Iyo switching station (Saijo substation)" must resolve to the substation.
    # Order matters: the bracket rescue runs after bare suffixes are stripped.
    assert norm2("伊予開閉所（西条変電所）") == "伊予（西条）"  # cjk-ok: data


@pytest.mark.parametrize("raw", ["ヶ丘変電所", "が丘変電所", "ガ丘変電所"])  # cjk-ok: data
def test_ke_variants_collapse(raw):
    # The hiragana, small katakana and katakana spellings of "ga" are written
    # interchangeably in station names across utilities.
    assert norm2(raw) == "ケ丘"  # cjk-ok: data


@pytest.mark.parametrize("raw", [None, float("nan"), ""])
def test_missing_input_yields_empty_key(raw):
    # An empty key must never raise: rosters carry null names, and a crash here
    # would take down a whole region's build.
    assert norm2(raw) == ""


def test_normalisation_is_idempotent():
    for raw in ["北野変電所", "伊予開閉所（西条変電所）", "新寺田変電所 66/22kV"]:  # cjk-ok: data
        assert norm2(norm2(raw)) == norm2(raw)


# --- the divergence between the two variants ------------------------------------
# Pinned, not fixed. norm2_blend is used by the blind monthly validation and lacks
# the voltage-annotation and direct-feed suffix rules. On live data this affects 29 names in
# lab_data.substation_master and 16 in validation.station_key_map, all Hokuriku
# style, so those stations cannot match across the estimate and validation sides.
#
# These tests exist so the difference is visible and cannot widen unnoticed. When
# it is resolved, they should fail — and that commit re-runs the pipeline, explains
# what moved, and re-freezes the golden reference.

# cjk-ok-begin: data (Hokuriku station names with a voltage or direct-feed suffix)
@pytest.mark.parametrize("raw,engine,blend", [
    ("新寺田変電所 66/22kV", "新寺田", "新寺田66/22kV"),
    ("北金沢変電所 77/6kV", "北金沢", "北金沢77/6kV"),
    ("尾口変電所 直配", "尾口", "尾口直配"),
    ("吉野第一変電所 直配", "吉野第一", "吉野第一直配"),
])
# cjk-ok-end
def test_known_divergence_is_pinned(raw, engine, blend):
    assert norm2(raw) == engine
    assert norm2_blend(raw) == blend
    assert norm2(raw) != norm2_blend(raw)


@pytest.mark.parametrize("raw", ["北野変電所", "伊予開閉所（西条変電所）", "三原変", "与根配変1号"])  # cjk-ok: data
def test_variants_agree_where_no_voltage_annotation(raw):
    # The divergence is confined to the two missing rules; everything else matches.
    assert norm2(raw) == norm2_blend(raw)
