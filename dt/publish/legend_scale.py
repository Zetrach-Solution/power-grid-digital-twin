"""The fixed colour scale of the map's net-flow view: one rule, so a colour means one number across the whole view (contract: Bundle.legendScale).

The rule is the web fixture's `cap95`, adopted by the Lead on 2026-11-03: the 95th percentile of the absolute net flow over every ranking-eligible station and every hour,
read as the order statistic at index floor(0.95 n) of the ascending values (no interpolation), and at least FLOOR_MW. It is derived from the run's own series and recorded with
the run as the build definition `legend_scale_mw`; it is never typed and never recomputed per request.
"""

import math

import numpy as np

NAME = "legend_scale_mw"
PERCENTILE = 95
FLOOR_MW = 1.0


def legend_scale(arrays):
    """The scale in MW, as text with four decimals, from an iterable of float16 or float32 net arrays (one per ranking-eligible station). Stops on no value at all and on a
    non-finite one: a station that is eligible has a finite series, and a scale built over a gap would be a number nobody can reproduce."""
    parts = [np.abs(np.asarray(a, dtype=np.float32)).ravel() for a in arrays]
    pooled = np.concatenate(parts) if parts else np.empty(0, dtype=np.float32)
    if pooled.size == 0:
        raise ValueError("the legend scale needs at least one eligible station with a series")
    if not np.isfinite(pooled).all():
        raise ValueError("the legend scale was asked over a series with a non-finite value")
    k = min(pooled.size - 1, math.floor(pooled.size * PERCENTILE / 100))
    value = float(np.partition(pooled, k)[k])
    return f"{max(FLOOR_MW, value):.4f}"
