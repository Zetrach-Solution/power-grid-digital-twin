"""grid-0.2.0, slice 2: the arithmetic behind the hourly lead view, kept apart from the database so that it can be tested alone.

A station's hourly value is spread over the units of a level (municipality, 500 m cell) by shares that sum to 1 per station, so the sum over
units equals the sum over stations, hour by hour. Three rules are enforced here and stop the build when broken:
  * conservation: for every hour, the sum over units equals the sum over the covered stations, within `TOLERANCE_MW` (float64 accumulation);
  * no clipping: a value that float16 cannot hold (|v| above 65,504 MW) stops the build, it is never stored as infinity or clamped;
  * no silent NaN: a NaN in a station series or a share stops the build. A station with no series is left out of the rows by the caller
    and counted, never dropped without a trace.
Frames are hour-major: one frame is one contiguous run of `n_units` float16 values, so one slider step is one Range read.
"""

import numpy as np

HOURS = 8760
FLOAT16_MAX = 65504.0
TOLERANCE_MW = 1e-6


class LeadViewStop(SystemExit):
    pass


def stop(msg):
    raise LeadViewStop(f"stop: {msg}")


def shares(rows, n_stations):
    """rows: [(station_index, unit_index, overlap)] -> the same rows with each station's overlaps divided by its total, so they sum to 1.
    A negative, infinite or NaN overlap, or a station whose overlaps total zero, stops. Stations that do not appear are not covered."""
    total = np.zeros(n_stations)
    for s, _, w in rows:
        if not np.isfinite(w) or w < 0:
            stop(f"station {s} has an overlap of {w!r}")
        total[s] += w
    out = []
    for s, u, w in rows:
        if total[s] == 0:
            stop(f"station {s} overlaps its units by a total of zero")
        out.append((s, u, w / total[s]))
    return out


def allocate(station_values, rows, n_units):
    """station_values: (n_stations, HOURS) MW; rows: shares(...). -> (n_units, HOURS) float64. A NaN in a covered station stops."""
    v = np.asarray(station_values, dtype=np.float64)
    if v.ndim != 2:
        stop("station values must be a stations-by-hours matrix")
    out = np.zeros((n_units, v.shape[1]))
    for s, u, w in rows:
        if not np.isfinite(v[s]).all():
            stop(
                f"station {s} has a NaN or infinite hour; a station without a series must be left out of the rows, not passed with NaN"
            )
        out[u] += w * v[s]
    return out


def covered_stations(rows):
    return sorted({s for s, _, _ in rows})


def check_conservation(station_values, unit_values, rows, tolerance=TOLERANCE_MW):
    """The largest hourly gap (MW) between the units' sum and the covered stations' sum; stops above `tolerance`."""
    v = np.asarray(station_values, dtype=np.float64)
    covered = covered_stations(rows)
    gap = np.abs(np.asarray(unit_values).sum(axis=0) - v[covered].sum(axis=0)).max()
    if gap > tolerance:
        stop(
            f"the units do not add up to the stations: largest hourly gap {gap:.3g} MW (bound {tolerance:g})"
        )
    return float(gap)


def frames(unit_values):
    """(n_units, HOURS) -> hour-major little-endian float16 bytes. Stops on NaN or on a value float16 would clip to infinity.
    Values below zero are kept as they are (they are measured flow in the other direction, not an error)."""
    v = np.asarray(unit_values, dtype=np.float64)
    if np.isnan(v).any():
        stop(
            "a unit has a NaN hour; a unit with no data must be decided before the frames are written"
        )
    if (np.abs(v) > FLOAT16_MAX).any():
        stop(
            f"a value of {np.abs(v).max():.6g} MW does not fit float16 (limit {FLOAT16_MAX:g}); nothing is clipped"
        )
    return np.ascontiguousarray(v.T).astype("<f2").tobytes()


def frame_span(hour, n_units):
    """(offset, length) in bytes of one hour's frame in the file `frames` wrote."""
    if not 0 <= hour < HOURS:
        stop(f"hour {hour} is outside 0..{HOURS - 1}")
    n = n_units * 2
    return hour * n, n


def read_frame(data, hour, n_units):
    off, n = frame_span(hour, n_units)
    return np.frombuffer(data[off : off + n], dtype="<f2")
