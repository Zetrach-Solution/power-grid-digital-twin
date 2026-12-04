"""Station name normalisation.

Every join in this project runs on a key derived from a station's published name:
roster to truth, estimate to validation, mesh allocation to master. The names come
from ten utilities that each write them differently, so the normaliser carries a
decade of small exceptions. It is short, it is load-bearing, and until now it
existed twice.

Two rules deserve attention before you edit anything here:

*Normalisation loses information on purpose.* Stripping the "substation" suffix is what lets a
roster entry meet a truth record, and it is also what makes two genuinely
different stations collide — 22 keys and 45 stations nationally, all in Kansai.
The collision is handled in `purify.resolve_collisions`, not here. Do not "fix" a
collision by adding a rule to the normaliser; you will break a join somewhere
else.

*There are two variants and they disagree.* See `norm2_blend`.
"""

import re

import numpy as np

# Width and character folding applied before anything else. The small ke is folded here and
# again later because it also appears mid-name (as in -gaoka), not only as a suffix.
# cjk-ok-begin: data
TRT = str.maketrans("ヶッ⾧ＡＢＣＤＥＦ０１２３４５６７８９", "ケツ長ABCDEF0123456789")
# cjk-ok-end


def norm2(s):
    """Canonical key. This is the rule the estimation engine uses.

    Ordering matters more than it looks. The parenthesised-name rescue must run
    after the bare suffixes are stripped, so that "Iyo switching station (Saijo substation)" resolves
    to the substation inside the brackets rather than to the switching station in
    front of it.
    """
    if s is None or (isinstance(s, float) and np.isnan(s)):
        return ""
    s = str(s).translate(TRT)
    s = re.sub(r"[\s　'\"]", "", s)
    s = re.sub(r"^(\d+)", "", s)
    # Voltage annotation, e.g. "77/6kV". Hokuriku writes it into the name itself.
    s = re.sub(r"\d+(?:\.\d+)?/\d+(?:\.\d+)?kV", "", s)
    # cjk-ok-begin: data
    s = re.sub(r"(直配|直流)$", "", s)
    s = re.sub(r"(変電所|開閉所|開閉器柱|\(開B\)|（開B）|\(変\)|（変）|\(開\)|（開）)", "", s)
    m = re.search(r"[（(]([^（()）]*変電所[^（()）]*)[)）]", s)
    if m:
        s = m.group(1)
    s = re.sub(r"(変電所|配電塔|変換所|SS)$", "", s)
    s = s.replace("が", "ケ").replace("ヶ", "ケ").replace("ガ", "ケ")
    s = re.sub(r"(局配|中間)$", "", s)
    s = re.sub(r"局$", "", s)
    # Chugoku shortens "Mihara substation" to "Mihara-hen"
    s = re.sub(r"変$", "", s)
    return re.sub(r"配変\d*号?$", "", s)
    # cjk-ok-end


def norm2_blend(s):
    """The variant used by the blind monthly validation. **It is not `norm2`.**

    It lacks two rules the engine applies: the voltage annotation strip and the
    direct-feed suffix strip. On real data that is not academic — 29 names in
    `lab_data.substation_master` and 16 in `validation.station_key_map` normalise
    differently, all Hokuriku-style (a name such as "Shin-Terada 66/22kV" normalises to
    "Shin-Terada" in `norm2` but keeps its "66/22kV" here), so those stations cannot match
    across the two sides.

    It is kept, unchanged, because unifying it moves numbers, and moving numbers
    is not something a refactor is allowed to do quietly. Extracting both here is
    the point: a divergence that lived 250 lines apart in two files is now one
    file with a test pinning it (`tests/unit/test_naming.py`).

    Resolving it needs its own commit: unify, re-run, explain what moved, re-freeze
    the golden reference.
    """
    if s is None or (isinstance(s, float) and np.isnan(s)):
        return ""
    s = str(s).translate(TRT)
    s = re.sub(r"[\s　'\"]", "", s)
    s = re.sub(r"^(\d+)", "", s)
    # cjk-ok-begin: data
    s = re.sub(r"(変電所|開閉所|開閉器柱|\(開B\)|（開B）|\(変\)|（変）|\(開\)|（開）)", "", s)
    m = re.search(r"[（(]([^（()）]*変電所[^（()）]*)[)）]", s)
    if m:
        s = m.group(1)
    s = re.sub(r"(変電所|配電塔|変換所|SS)$", "", s)
    s = s.replace("が", "ケ").replace("ヶ", "ケ").replace("ガ", "ケ")
    s = re.sub(r"(局配|中間)$", "", s)
    s = re.sub(r"局$", "", s)
    s = re.sub(r"変$", "", s)
    return re.sub(r"配変\d*号?$", "", s)
    # cjk-ok-end
