"""The shared per-station scorer: masking, inclusion and the metric formulas (IWA-67)."""
import numpy as np
import pandas as pd
import pytest

from dt.engine.estimate.v6_5 import IDX
from dt.validate import station_scores as S


def test_mask_removes_sensor_spike_and_keeps_real_peak():
    t = np.full(len(IDX), 20.0)
    t[10] = 1904.0          # sentinel-like value: > 150 MW and > 15 x median
    t[20] = 90.0            # a real peak: 4.5 x median, kept
    c = {"rows": 0, "stations": 0}
    out = S.mask_outliers(t, c)
    assert np.isnan(out[10]) and out[20] == 90.0
    assert c == {"rows": 1, "stations": 1}


def test_mask_leaves_short_series_alone():
    t = np.array([1.0, 5000.0])
    assert S.mask_outliers(t) is t


def _frames(truth, est):
    tw = pd.DataFrame(truth, index=IDX)
    ew = pd.DataFrame(est, index=IDX)
    return tw, ew


def test_inclusion_rule_and_metrics():
    rng = np.random.default_rng(0)
    base = 10 + 3 * np.sin(np.arange(len(IDX)) * 2 * np.pi / 24)
    noisy = base + rng.normal(0, 0.5, len(IDX))
    short = np.where(np.arange(len(IDX)) < 2000, base, np.nan)    # < 3,000 hours: excluded
    tiny = np.full(len(IDX), 0.2)                                  # mean < 0.5 MW: excluded
    tw, ew = _frames({"a": base, "short": short, "tiny": tiny},
                     {"a": noisy * 1.1, "short": base, "tiny": tiny})
    got = list(S.iter_scored("TEPCO", tw, ew, {}))
    assert [g[0] for g in got] == ["a"]
    k, e, t0, t, m, s = got[0]
    assert s["mq"] == "station"
    assert s["ape"] == round(abs(e[m].mean() - t[m].mean()) / t[m].mean() * 100, 1)
    assert s["r"] == round(float(np.corrcoef(e[m], t[m])[0, 1]), 3)
    rmse = np.sqrt(np.mean((e[m] - t[m]) ** 2))
    assert S.cv_rmse(e, t, m) == round(float(rmse) / float(t[m].mean()) * 100, 1)


def _pinned_rows():
    return [(u, k, *row) for (u, k), (_, rows) in S.FROZEN_COMPLETENESS.items() for row in rows]


def _other_rows():
    return [("KANSAI", "one", 2, 2, True), ("CHUBU", "two", 1, 3, False),
            ("CHUBU", "null", 1, None, None),
            ("TEPCO", "dup", 2, None, None), ("TEPCO", "dup", 99, 1, True)]


def test_completeness_labels_ignore_row_order():
    """IWA-139: shuffling the table's rows gives the same labels as today, every time."""
    rows = _pinned_rows() + _other_rows()
    want = S.completeness_map(rows)
    assert {k: want[k] for k in S.FROZEN_COMPLETENESS} == {
        k: label for k, (label, _) in S.FROZEN_COMPLETENESS.items()}
    assert want[("KANSAI", "彩都")] is False and want[("KANSAI", "三田")] is True  # cjk-ok: data
    assert want[("KANSAI", "one")] is True
    assert want[("CHUBU", "two")] is False and want[("CHUBU", "null")] is False
    rng = np.random.default_rng(139)
    for _ in range(200):
        shuffled = [rows[i] for i in rng.permutation(len(rows))]
        assert S.completeness_map(shuffled) == want


def test_completeness_stops_when_a_pinned_key_changes():
    rows = [r for r in _pinned_rows() if not (r[1] == "彩都" and r[4] is False)]  # cjk-ok: data
    with pytest.raises(RuntimeError, match="彩都"):  # cjk-ok: data
        S.completeness_map(rows + _other_rows())


def test_completeness_stops_when_a_pinned_key_gains_a_row():
    """An added row changes what the label rests on, even when the label would survive."""
    for extra in [("KANSAI", "三田", 1, 1, True), ("KANSAI", "三田", 1, 4, False),  # cjk-ok: data
                  ("KANSAI", "彩都", 1, None, None)]:  # cjk-ok: data
        rows = _pinned_rows() + _other_rows() + [extra]
        with pytest.raises(RuntimeError, match=extra[1]):
            S.completeness_map(rows)


def test_completeness_stops_when_a_pinned_key_is_gone():
    rows = [r for r in _pinned_rows() if r[1] != "長野"]  # cjk-ok: data
    with pytest.raises(RuntimeError, match="no longer in the table"):
        S.completeness_map(rows + _other_rows())


def test_completeness_stops_on_an_unpinned_disagreement():
    rows = _pinned_rows() + _other_rows() + [("KANSAI", "new", 1, 2, False),
                                              ("KANSAI", "new", 1, 1, True)]
    with pytest.raises(RuntimeError, match="not pinned"):
        S.completeness_map(rows)


def test_completeness_disagreement_is_harmless_where_the_label_is_not_read():
    got = S.completeness_map(_pinned_rows() + _other_rows())
    assert got[("TEPCO", "dup")] is None
    assert S.measurement_quality("TEPCO", "dup", got) == "station"


def test_completeness_row_parsing_reads_every_form_of_null():
    for null in (None, "", float("nan")):
        assert S._parse_completeness_row("A", "k", "3", null, null) == ("A", "k", 3, None, None)
    assert S._parse_completeness_row("A", "k", "1", "2", "t") == ("A", "k", 1, 2, True)
    assert S._parse_completeness_row("A", "k", "1", "2", "f") == ("A", "k", 1, 2, False)


def test_measurement_quality_rules():
    comp = {("KANSAI", "x"): True}
    assert S.measurement_quality("TEPCO", "y", {}) == "station"
    assert S.measurement_quality("KYUSHU", "x", {("KYUSHU", "x"): True}) == "partial"
    assert S.measurement_quality("KANSAI", "x", comp) == "station"
    assert S.measurement_quality("KANSAI", "z", comp) == "partial"


def test_completeness_key_is_normalised_like_the_truth_side():
    """Hokuriku's keys carry a voltage annotation; the truth side's keys never do."""
    annotated = ("HOKURIKU", "宇出津66/22kV")  # cjk-ok: data
    got = S.completeness_map(_pinned_rows() + _other_rows() + [(*annotated, 1, None, None)])
    assert ("HOKURIKU", "宇出津") in got and annotated not in got  # cjk-ok: data
    # NULL still means partial, so the live labels do not move
    assert S.measurement_quality("HOKURIKU", "宇出津", got) == "partial"  # cjk-ok: data
    # the label an annotated key could never reach before
    complete = S.completeness_map(_pinned_rows() + _other_rows() + [(*annotated, 3, 3, True)])
    assert S.measurement_quality("HOKURIKU", "宇出津", complete) == "station"  # cjk-ok: data


def test_normalising_the_key_touches_no_other_area():
    """The same map whichever spelling the keys arrive in, and no other area is touched.

    The first assertion of this test used to compare the map with the map of a rebuild of its
    own input, which cannot fail (review of Zetrach-Solution/power-grid-dt-history#133). It now feeds the same fixture twice, once
    with Hokuriku's keys annotated as the table stores them and once stripped, which is the
    property the normalisation claims and which breaks if it is removed.

    Measured 2026-10-06 on the live table: 16 of 1,851 keys change under norm2, all Hokuriku,
    and 0 of the 1,678 scored rows change label.
    """
    from dt.core.naming import norm2
    annotations = {"宇出津": "宇出津66/22kV", "大浦": "大浦77/22kV", "山中": "山中77/33kV"}  # cjk-ok: data
    stripped = _pinned_rows() + _other_rows() + [("HOKURIKU", "宇出津", 1, 3, False),  # cjk-ok: data
                                                 ("HOKURIKU", "大浦", 1, 4, False),  # cjk-ok: data
                                                 ("HOKURIKU", "山中", 2, 2, True)]  # cjk-ok: data
    annotated = [(u, annotations.get(k, k), *rest) for u, k, *rest in stripped]
    assert annotated != stripped                  # the two spellings really do differ
    assert S.completeness_map(annotated) == S.completeness_map(stripped)
    for _, k, *_ in _pinned_rows() + _other_rows():
        assert norm2(k) == k                      # already-stripped keys are untouched
