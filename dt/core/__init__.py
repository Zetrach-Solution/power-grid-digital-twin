"""Pure functions: no database, no filesystem, no configuration.

Everything here is deterministic given its arguments, which is why it is the only
part of the codebase with unit tests. These rules decide which stations exist and
what they are called, so a quiet change here moves every number downstream.
"""

from dt.core.bands import (
    BAND_HIGH,
    BAND_LOW,
    capture_pct,
    distance_from_band,
    in_band,
    summarise,
    within_tolerance,
)
from dt.core.naming import TRT, norm2, norm2_blend
from dt.core.purify import UPPER_KV, is_out_of_scope, resolve_collisions

__all__ = [
    "norm2",
    "norm2_blend",
    "TRT",
    "is_out_of_scope",
    "resolve_collisions",
    "UPPER_KV",
    "capture_pct",
    "in_band",
    "within_tolerance",
    "distance_from_band",
    "summarise",
    "BAND_LOW",
    "BAND_HIGH",
]
