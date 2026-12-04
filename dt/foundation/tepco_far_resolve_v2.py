#!/usr/bin/env python3
"""TEPCO A matrix, step 1.5: far-end name matching, second pass. Splits compound line names "A+B" systematically.

Scope: the 988 edges with far_hit=False (432 distinct names). A line name that joins the names of the stations at its
  two ends, as in the example (cjk-ok: data) 東葛高柳線 (the 北鳩 pattern).
Method (internal evidence only; the PDFs are kept for matching what remains):
  1) Try every split point of far = A+B and keep a split where both A and B exist in the station name space (roster,
     master and measuring stations).
  2) If the measuring station equals A or B, the true far end is the other one. A split that matches neither is a
     transit between hubs and is not used.
  3) Gates: (a) the split is unique (several splits giving different far ends -> abstain);
            (b) geographic gate: measuring station to far end <= 40 km (a missing coordinate -> abstain).
  4) Promote to far_hit=True and replace far with the true far end (compatible with the engine; the far_res column
     records the method).
Output: updates tepco_edges_raw.csv (backup tepco_edges_raw_v1.csv) and prints a resolution report.
"""

import os
import pathlib
import re
import shutil
import sys

import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
_R = pathlib.Path(__file__).resolve()
while not (_R / "pyproject.toml").exists():
    _R = _R.parent
from dt.engine.estimate.v6_5 import ROOT, norm2, qdf

P = f"{ROOT}/artifacts/out/tepco_edges_raw.csv"
B = f"{ROOT}/artifacts/out/tepco_edges_raw_v1.csv"
if not os.path.exists(B):
    shutil.copy(P, B)
d = pd.read_csv(B)  # always rebuilt from v1, so idempotent

ros = qdf("SELECT name FROM canonical.haihen_roster WHERE utility='TEPCO'", ["nm"])
ms = qdf(
    "SELECT coalesce(station_name,station_id), lat, lon FROM lab_data.substation_master WHERE utility='TEPCO'",
    ["nm", "lat", "lon"],
    ["lat", "lon"],
)
keys = {norm2(x) for x in pd.concat([ros.nm, ms.nm]) if x} - {""}
meas_keys = {norm2(str(x)) for x in d.meas if pd.notna(x)} - {""}
allkeys = keys | meas_keys
coord = {}
for _, r in ms.iterrows():
    k = norm2(r.nm)
    if k and np.isfinite(r.lat):
        coord.setdefault(k, (float(r.lat), float(r.lon)))


def dist_km(a, b):
    if a not in coord or b not in coord:
        return None
    (la1, lo1), (la2, lo2) = coord[a], coord[b]
    return float(np.hypot((la1 - la2) * 111.0, (lo1 - lo2) * 91.0))


n_try = n_amb = n_geo = n_transit = n_ok = 0
res_method = []
far_new = []
hit_new = []
for _, r in d.iterrows():
    if not r.is_line or str(r.far_hit) == "True" or not isinstance(r.far, str) or len(r.far) < 3:
        far_new.append(r.far)
        hit_new.append(r.far_hit)
        res_method.append("")
        continue
    f = norm2(r.far)
    mk = norm2(str(r.meas)) if pd.notna(r.meas) else ""
    n_try += 1
    cands = set()
    for i in range(2, len(f) - 1):
        A, B = f[:i], f[i:]
        if A in allkeys and B in allkeys:
            if mk and A == mk:
                cands.add(B)
            elif mk and B == mk:
                cands.add(A)
            else:
                cands.add(("TRANSIT", A, B))
    fe = {c for c in cands if isinstance(c, str)}
    if len(fe) > 1:
        n_amb += 1
        far_new.append(r.far)
        hit_new.append(False)
        res_method.append("ambiguous")
        continue
    if len(fe) == 1:
        far2 = fe.pop()
        dk = dist_km(mk, far2)
        if dk is None or dk > 40:
            n_geo += 1
            far_new.append(r.far)
            hit_new.append(False)
            res_method.append(f"geo_fail({dk and round(dk)}km)")
            continue
        n_ok += 1
        far_new.append(far2)
        hit_new.append(True)
        res_method.append(f"AB_split({round(dk, 1)}km)")
        continue
    if cands:
        n_transit += 1
        far_new.append(r.far)
        hit_new.append(False)
        res_method.append("transit_pair")
        continue
    far_new.append(r.far)
    hit_new.append(False)
    res_method.append("")
d["far"] = far_new
d["far_hit"] = hit_new
d["far_res"] = res_method

# ── Dedup lines measured at both ends: when the new split shows one physical line measured at each end, the far-end
#    booking is removed.
#   (The engine's R_full adds own and far, so such a line would be counted twice. In v1 the compound names were not
#    split, so no both-end pairs arose. Evidence: Kuramae fell from z1 APE 4.6 to z2 53% because the Uenokuramae line
#    was counted twice. Only lines measured at one end earn a far-end credit.)
ab = d[d.far_res.str.startswith("AB_split", na=False)]
for i, r in ab.iterrows():
    mk = norm2(str(r.meas))
    fk = str(r.far)
    dev_base = re.sub(r"[０-９0-9･・,、]+L$", "", str(r.dev).strip())  # cjk-ok: data
    # cjk-ok-begin: data
    other = d[
        (d.is_line)
        & (d.meas.map(lambda x: norm2(str(x))) == fk)
        & (
            d.dev.astype(str).str.replace(r"[０-９0-9･・,、]+L$", "", regex=True).str.strip()
            == dev_base
        )
    ]
    # cjk-ok-end
    if len(other):
        d.at[i, "far_hit"] = False
        d.at[i, "far_res"] = "AB_split_bothend_dedup"

ln = d[d.is_line]
print(
    f"of the 988 unresolved edges, split tried {n_try}: adopted {n_ok} / ambiguous, abstained {n_amb} / geographic gate, abstained {n_geo} / transit between hubs {n_transit}"
)
print(
    f"far_hit: {int(ln.far_hit.astype(str).eq('True').sum())}/{len(ln)} ({ln.far_hit.astype(str).eq('True').mean() * 100:.0f}%)  [v1=973 (50%)]"
)
print("\n[adopted, examples]")
ok = d[d.far_res.str.startswith("AB_split")]
print(ok[["raw", "meas", "far", "far_res"]].head(12).to_string(index=False))
d.to_csv(P, index=False, encoding="utf-8-sig")
print(f"\n[output] tepco_edges_raw.csv updated (backup=tepco_edges_raw_v1.csv)")
