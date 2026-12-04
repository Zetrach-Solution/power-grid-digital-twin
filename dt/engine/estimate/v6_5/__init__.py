"""Method v6.5 — the published engine.

`compute_region` is the definition of record. Everything else here supports it.
"""

from dt.engine.estimate.v6_5.engine import (
    IDX,
    REGIONS,
    ROOT,
    Z1_GATE,
    _v5,
    compute_region,
    covariates,
    norm2,
    pv_profile,
    qdf,
    roster_levels,
)

__all__ = [
    "compute_region",
    "REGIONS",
    "IDX",
    "Z1_GATE",
    "ROOT",
    "qdf",
    "norm2",
    "covariates",
    "pv_profile",
    "roster_levels",
    "_v5",
]
