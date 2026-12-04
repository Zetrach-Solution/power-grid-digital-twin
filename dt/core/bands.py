"""The physical band, and how coverage is judged against it.

Aggregate estimated distribution demand, divided by the utility's published
distribution sales, should land slightly above 100%: what a substation sends out
is larger than what is billed, by the distribution losses in between. That gap is
the only external yardstick available in areas where no station-level truth is
published, so the band it defines is used as an acceptance test, never as an input.

Keeping this in one place matters because the band appears in the map, the method
document and the contracts, and those three had drifted into stating it separately.
"""

# Distribution losses put the ratio in this range. Sixteen places in the codebase
# spell these numbers out; they should all end up here.
BAND_LOW = 102.0
BAND_HIGH = 108.0

# Wider bound used for the headline claim "within 10%". Kept separate on purpose:
# being inside 10% is a weaker statement than being inside the physical band, and
# conflating them overstates the result.
TOLERANCE_LOW = 90.0
TOLERANCE_HIGH = 110.0


def capture_pct(estimated_mw, reference_mw):
    """Coverage as a percentage. Returns None when the reference is absent.

    Returning None rather than 0 is deliberate: a region with no published
    reference is unmeasured, and averaging it in as zero would quietly flatter
    every summary that includes it.
    """
    if not reference_mw:
        return None
    return estimated_mw / reference_mw * 100.0


def in_band(pct):
    """Inside the physically expected range."""
    return pct is not None and BAND_LOW <= pct <= BAND_HIGH


def within_tolerance(pct):
    """Inside the weaker +/-10% claim."""
    return pct is not None and TOLERANCE_LOW <= pct <= TOLERANCE_HIGH


def distance_from_band(pct):
    """How far outside the band, in percentage points. Zero when inside.

    Counting regions in the band is a coarse measure: a region at 101.9% and one at
    60% both count as out, though one is a rounding away and the other is broken.
    Summed distance is the finer signal, and the two together are how a change is
    judged — a change that pulls one region in while pushing three further out is
    not an improvement.
    """
    if pct is None:
        return None
    if pct > BAND_HIGH:
        return pct - BAND_HIGH
    if pct < BAND_LOW:
        return BAND_LOW - pct
    return 0.0


def summarise(captures):
    """Scoreboard for a {region: pct} mapping, ignoring unmeasured regions."""
    measured = {k: v for k, v in captures.items() if v is not None}
    return {
        "regions": len(measured),
        "in_band": sum(1 for v in measured.values() if in_band(v)),
        "within_tolerance": sum(1 for v in measured.values() if within_tolerance(v)),
        "total_distance": round(sum(distance_from_band(v) for v in measured.values()), 2),
    }
