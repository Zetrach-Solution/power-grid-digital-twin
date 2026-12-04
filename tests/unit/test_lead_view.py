"""The lead view's arithmetic: what is added is what is shown, nothing is clipped, and a NaN is never passed over."""
import numpy as np
import pytest

from dt.publish import lead_view as lv

H = lv.HOURS


def stations(n=4, seed=3):
    rng = np.random.default_rng(seed)
    v = rng.normal(0, 20, (n, H))
    v[0, :100] = -35.0                                    # net flow below zero is a value like any other
    return v


ROWS = [(0, 0, 3.0), (0, 1, 1.0), (1, 1, 5.0), (2, 2, 2.0), (2, 0, 2.0)]         # station 3 is not in the crosswalk


def test_each_stations_shares_sum_to_one():
    out = lv.shares(ROWS, 4)
    for s in (0, 1, 2):
        assert sum(w for st, _, w in out if st == s) == pytest.approx(1.0, abs=1e-15)
    assert lv.covered_stations(out) == [0, 1, 2]


@pytest.mark.parametrize("bad", [float("nan"), -1.0, float("inf")])
def test_a_bad_overlap_stops(bad):
    with pytest.raises(lv.LeadViewStop, match="overlap of"):
        lv.shares([(0, 0, bad)], 1)


def test_a_station_whose_overlaps_total_zero_stops():
    with pytest.raises(lv.LeadViewStop, match="total of zero"):
        lv.shares([(0, 0, 0.0)], 1)


def test_the_units_add_up_to_the_covered_stations_every_hour_and_the_uncovered_one_is_not_in_the_sum():
    v = stations()
    rows = lv.shares(ROWS, 4)
    units = lv.allocate(v, rows, 3)
    gap = lv.check_conservation(v, units, rows)
    assert gap < 1e-9
    assert np.allclose(units.sum(axis=0), v[:3].sum(axis=0), atol=1e-9)
    assert not np.allclose(units.sum(axis=0), v.sum(axis=0))                      # station 3 is uncovered, not hidden inside the sum


def test_a_leak_in_the_allocation_is_caught():
    v = stations()
    rows = lv.shares(ROWS, 4)
    units = lv.allocate(v, rows, 3)
    units[1, 500] += 0.01
    with pytest.raises(lv.LeadViewStop, match="do not add up"):
        lv.check_conservation(v, units, rows)


def test_a_nan_in_a_covered_station_stops_before_anything_is_added():
    v = stations()
    v[1, 7] = np.nan
    with pytest.raises(lv.LeadViewStop, match="NaN"):
        lv.allocate(v, lv.shares(ROWS, 4), 3)
    v[1, 7] = np.inf
    with pytest.raises(lv.LeadViewStop, match="NaN or infinite"):
        lv.allocate(v, lv.shares(ROWS, 4), 3)


def test_a_nan_in_an_uncovered_station_does_not_matter_because_that_station_is_left_out_of_the_rows():
    v = stations()
    v[3, :] = np.nan
    units = lv.allocate(v, lv.shares(ROWS, 4), 3)
    assert np.isfinite(units).all()


def test_frames_are_hour_major_and_one_hour_is_one_contiguous_read_that_round_trips():
    v = stations()
    units = lv.allocate(v, lv.shares(ROWS, 4), 3)
    data = lv.frames(units)
    assert len(data) == H * 3 * 2
    off, n = lv.frame_span(1234, 3)
    assert (off, n) == (1234 * 6, 6)
    got = lv.read_frame(data, 1234, 3)
    assert np.allclose(got, units[:, 1234], rtol=2 ** -10, atol=2 ** -14)          # float16 precision only


def test_values_below_zero_are_stored_with_their_sign_and_none_is_clipped_to_zero():
    units = np.full((2, H), 1.0)
    units[0, :10] = -40000.0
    got = lv.read_frame(lv.frames(units), 5, 2)
    assert got[0] == -40000.0 and got[1] == 1.0
    assert (np.frombuffer(lv.frames(units), dtype="<f2") < 0).sum() == 10


def test_a_value_float16_cannot_hold_stops_rather_than_becoming_infinity():
    units = np.zeros((1, H))
    units[0, 3] = 70000.0
    with pytest.raises(lv.LeadViewStop, match="does not fit float16"):
        lv.frames(units)
    units[0, 3] = -70000.0
    with pytest.raises(lv.LeadViewStop, match="does not fit float16"):
        lv.frames(units)
    units[0, 3] = lv.FLOAT16_MAX
    assert np.isfinite(np.frombuffer(lv.frames(units), dtype="<f2")).all()


def test_a_unit_with_a_nan_hour_stops_the_frames():
    units = np.zeros((2, H))
    units[1, 9] = np.nan
    with pytest.raises(lv.LeadViewStop, match="NaN hour"):
        lv.frames(units)


def test_an_hour_outside_the_year_stops():
    for bad in (-1, H):
        with pytest.raises(lv.LeadViewStop, match="outside"):
            lv.frame_span(bad, 3)
