"""Tests for the physical band and the coverage scoreboard.

The numbers in the assertions are the live FY2024 figures, so these double as a
record of where each region actually sits.
"""
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from dt.core.bands import capture_pct, distance_from_band, in_band, summarise, within_tolerance  # noqa: E402


def test_capture_is_a_plain_ratio():
    assert capture_pct(1080.0, 1000.0) == pytest.approx(108.0)


def test_absent_reference_is_unmeasured_not_zero():
    # Averaging an unmeasured region in as zero would flatter every summary.
    assert capture_pct(500.0, 0) is None
    assert in_band(None) is False
    assert distance_from_band(None) is None


@pytest.mark.parametrize("pct,expected", [
    (102.0, True), (108.0, True), (105.0, True),   # edges are inside
    (101.9, False), (108.1, False),
])
def test_band_edges_are_inclusive(pct, expected):
    assert in_band(pct) is expected


def test_tolerance_is_weaker_than_the_band():
    # Being within 10% is a weaker claim than being inside the physical band.
    # Conflating the two overstates the result, so they are separate predicates.
    assert within_tolerance(99.0) is True
    assert in_band(99.0) is False


@pytest.mark.parametrize("pct,expected", [
    (105.0, 0.0), (108.0, 0.0),
    (126.0, 18.0),      # Okinawa without the official-load anchor
    (95.1, 6.9),        # Hokkaido
])
def test_distance_counts_only_the_excursion(pct, expected):
    assert distance_from_band(pct) == pytest.approx(expected)


def test_scoreboard_matches_the_live_fy2024_state():
    # Values on the engine-id basis (6,270 stations) after the PLOAD_SCALE
    # restoration and the retirement of the Okinawa anchor.
    #
    # Six regions were inside the band while the anchor was applied; retiring it
    # took Okinawa from 104.5% to 126.0% and left five. That is the honest cost of
    # refusing an examiner statistic in the level, and it is recorded here rather
    # than rounded away. The first draft of this test asserted six, from memory of
    # the state before the change — the test caught it.
    #
    # The map reports four on its own basis (5,968 stations, the published
    # headline). Both are right on their own denominator; mixing them is the
    # single most common error in this project.
    live = {"HOKKAIDO": 95.1, "TOHOKU": 104.7, "TEPCO": 107.8, "CHUBU": 106.0,
            "HOKURIKU": 96.7, "KANSAI": 107.1, "CHUGOKU": 99.0, "SHIKOKU": 97.0,
            "KYUSHU": 102.5, "OKINAWA": 126.0}
    s = summarise(live)
    assert s["regions"] == 10
    assert s["in_band"] == 5
    assert s["within_tolerance"] == 9      # Okinawa is the only one outside +/-10%


def test_a_change_that_helps_one_region_and_hurts_three_is_not_an_improvement():
    # Counting regions in the band is coarse; summed distance is the finer signal.
    # Both moved the same way when the anchor was retired, which is what made that
    # verdict safe to act on.
    before = {"a": 103.0, "b": 100.0, "c": 100.0, "d": 100.0}
    after = {"a": 105.0, "b": 96.0, "c": 96.0, "d": 96.0}
    assert summarise(after)["in_band"] == summarise(before)["in_band"]
    assert summarise(after)["total_distance"] > summarise(before)["total_distance"]
