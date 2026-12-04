"""Tests for scope exclusion and key-collision resolution.

Both rules feed the capacity denominator, and the denominator sets the level. The
Kansai collision case is the one that has actually moved published numbers.
"""
import pathlib
import sys

import pandas as pd
import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from dt.core.purify import is_out_of_scope, resolve_collisions  # noqa: E402


@pytest.mark.parametrize("sec_kv", ["500", "275", "154", "77", "66kV"])
def test_transmission_secondary_is_out_of_scope(sec_kv):
    assert is_out_of_scope("大野", sec_kv) is True  # cjk-ok: data


@pytest.mark.parametrize("name", ["中間変電所", "北野開閉所"])  # cjk-ok: data
def test_intermediate_and_switching_are_out_of_scope(name):
    assert is_out_of_scope(name, "6.6") is True


def test_spot_supply_only_is_out_of_scope():
    # 22 kV with nothing on the distribution side: special-high-voltage spot supply.
    assert is_out_of_scope("北野", "22") is True  # cjk-ok: data


def test_spot_voltage_with_distribution_winding_stays_in_scope():
    # The escape that matters. Without it, real distribution substations carrying a
    # 22 kV winding would be dropped from the denominator.
    assert is_out_of_scope("北野", "22/6.6") is False  # cjk-ok: data


def test_plain_distribution_station_stays_in_scope():
    assert is_out_of_scope("北野", "6.6") is False  # cjk-ok: data


def test_collision_keeps_largest_capacity():
    # The real case: "Kitano" is an 85 MW 77 kV station in Osaka and a 2 MW 22 kV
    # station in Nara. Measured cost of the choice: keeping the largest loses
    # 55 MW nationally, keeping the smallest loses 974 MW.
    df = pd.DataFrame({"key": ["北野", "北野", "三田"], "cap": [2.0, 85.0, 38.0],  # cjk-ok: data
                       "where": ["nara", "osaka", "hyogo"]})
    out = resolve_collisions(df)
    assert len(out) == 2
    assert out.set_index("key").loc["北野", "cap"] == 85.0  # cjk-ok: data
    assert out.set_index("key").loc["北野", "where"] == "osaka"  # cjk-ok: data


def test_collision_resolution_is_deterministic_regardless_of_input_order():
    # Sorting before dropping is the whole point. A missing ORDER BY of exactly
    # this kind produced a level that could not be reproduced afterwards.
    rows = [{"key": "北野", "cap": 2.0}, {"key": "北野", "cap": 85.0},  # cjk-ok: data
            {"key": "北野", "cap": 40.0}]  # cjk-ok: data
    first = resolve_collisions(pd.DataFrame(rows))
    second = resolve_collisions(pd.DataFrame(list(reversed(rows))))
    assert first["cap"].tolist() == second["cap"].tolist() == [85.0]


def test_ties_do_not_multiply_rows():
    df = pd.DataFrame({"key": ["a", "a"], "cap": [10.0, 10.0]})
    assert len(resolve_collisions(df)) == 1
