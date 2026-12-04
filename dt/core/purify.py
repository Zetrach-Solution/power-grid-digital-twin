"""Deciding which roster rows represent a distribution substation, and which of
several colliding rows represents a key.

Both rules below shape the capacity denominator, and the capacity denominator sets
the level. A quiet change here moves every number in the product, which is why
they are pure functions with tests rather than a lambda buried in a loop.
"""

import re

# Transmission-side voltages. A secondary winding at any of these is not feeding a
# distribution network, so the row belongs to the upstream system, not to us.
UPPER_KV = ("500", "275", "220", "187", "154", "110", "77", "66")

# Distribution-side evidence. Needed because 22/33 kV is ambiguous: it is normally
# a special-high-voltage spot supply (outside our scope), unless the same row also
# shows a distribution winding, in which case the station does serve distribution.
_DIST_PAT = re.compile(r"6\.6|6kV|3\.3|3kV|低圧|以下")  # cjk-ok: data
_INTERMEDIATE_PAT = re.compile(r"中間|開閉")  # cjk-ok: data
_SPOT_PAT = re.compile(r"22|33")


def is_out_of_scope(name, sec_kv):
    """True when a roster row is not a distribution substation.

    Three exclusions, in the order they were learned:

    1. secondary winding at a transmission voltage -> upstream system
    2. name marks an intermediate or switching station -> not a demand point
    3. 22/33 kV only, with no distribution winding -> special-high-voltage spot

    The third is the subtle one. Dropping the `has_dist` escape would silently
    remove real distribution substations that happen to carry a 22 kV winding.
    """
    s = str(sec_kv)
    if any(v in s for v in UPPER_KV):
        return True
    if _INTERMEDIATE_PAT.search(str(name)):
        return True
    has_dist = bool(_DIST_PAT.search(s))
    if _SPOT_PAT.search(s) and not has_dist:
        return True
    return False


def resolve_collisions(df, key="key", cap="cap"):
    """Keep one row per key, choosing the largest capacity.

    Normalisation strips the "substation" suffix, so distinct real stations can land
    on the same key: 22 keys and 45 stations nationally, all in Kansai. "Kitano" is both an 85 MW
    77 kV station in Osaka and a 2 MW 22 kV station in Nara.

    Only one representative can exist, so the choice is which distortion to accept.
    Measured: keeping the largest loses 55 MW of regional capacity; keeping the
    smallest loses 974 MW. Eighteen times worse. Hence largest.

    What remains wrong: of the 45 colliding stations, 23 have no level of their own
    and inherit the representative's. The real fix is to make the key unique, but
    truth and covariates are matched on the same key, so that change reaches much
    further than this function.

    Sorting before dropping is required, not cosmetic — without it the survivor is
    whatever the query plan returned first, and the result stops being reproducible.
    A missing ORDER BY of exactly this kind produced a level that could not be
    reproduced later.
    """
    return df.sort_values([key, cap], ascending=[True, False]).drop_duplicates(key, keep="first")
