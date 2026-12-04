#!/usr/bin/env python3
"""TEPCO A matrix, step 2: KCL over the full topology. Far-end contributions give unmeasured stations a measured R.

R_full(S) = sum over lines measured at S of flow  +  sum over lines measured elsewhere with far end S of (-flow)
  (sign convention: flow into the measuring point is positive, so -flow is the inflow at the far end)
No line is counted twice: step 1 found 0 lines measured at both ends.
Check: against ground truth, how many stations newly enter the gate [0.6, 1.4] or z1s (1.4, 4], and how accurate they are.
"""

import pathlib
import re
import sys

import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
_R = pathlib.Path(__file__).resolve()
while not (_R / "pyproject.toml").exists():
    _R = _R.parent
from dt.engine.estimate.v6_5 import IDX, ROOT, norm2, qdf, roster_levels

# ── 0) check colidx alignment (this script's parse against ingestion's equipment_id) ──
print("=== 0) colidx alignment check ===", flush=True)
ed = pd.read_csv(f"{ROOT}/artifacts/out/tepco_edges_raw.csv")
chk = qdf(
    """SELECT equipment_id, equipment_name FROM (
  SELECT DISTINCT equipment_id, equipment_name FROM public_data.flow_estimation_input
  WHERE utility='TEPCO' AND fiscal_year=2024 AND equipment_type='line'
    AND equipment_id LIKE '66kV/jisseki_saitama01%') x LIMIT 8""",
    ["eid", "nm"],
)
ok = 0
for _, r in chk.iterrows():
    ci = int(r.eid.split("#")[1])
    mine = ed[(ed.stem == "jisseki_saitama01") & (ed.colidx == ci)]
    if len(mine) and norm2(str(mine.iloc[0].meas)) == norm2(str(r.nm)):
        ok += 1
print(f"  saitama01 sample: {ok}/{len(chk)} match")
if ok < len(chk) * 0.8:
    print("  ★alignment failed -> stop")
    sys.exit(1)

# ── 1) load the flows (every TEPCO line, through the shielding view) ──
print("=== 1) load the flows ===", flush=True)
ln = qdf(
    """SELECT equipment_id, to_char(ts,'YYYY-MM-DD HH24:00'), flow_mw
            FROM public_data.flow_estimation_input
            WHERE utility='TEPCO' AND fiscal_year=2024 AND equipment_type='line'""",
    ["eid", "ts", "mw"],
    ["mw"],
)
wide = ln.pivot_table(index="ts", columns="eid", values="mw", aggfunc="first")
wide.index = pd.to_datetime(wide.index)
wide = wide.reindex(IDX).fillna(0.0)
print(f"  {wide.shape[1]} lines x {wide.shape[0]} h")

# ── 2) build R_full ──
print("=== 2) KCL over the full topology ===", flush=True)
GEN = re.compile(r"水力|火力|原子力|地熱|風力|発電|変換所|太陽光|ソーラー|需要家")  # cjk-ok: data
TIE = re.compile(r"連絡|連系")  # cjk-ok: data
ed = ed[ed.is_line.astype(str) == "True"].copy()
ed["eid"] = ed.dirn + "/" + ed.stem + "_line#" + ed.colidx.astype(str)
ed["meas_key"] = ed.meas.map(norm2)
contrib = {}  # key -> [(eid, sign)]
for _, r in ed.iterrows():
    if r.eid not in wide.columns:
        continue
    if GEN.search(str(r.raw)) or TIE.search(str(r.raw)):
        continue
    if r.meas_key:
        contrib.setdefault(r.meas_key, []).append((r.eid, +1.0))
    fh = str(r.far_hit) == "True"
    if fh and isinstance(r.far, str) and r.far and r.far != r.meas_key:
        contrib.setdefault(r.far, []).append((r.eid, -1.0))
R = {}
for k, lst in contrib.items():
    s = sum(sgn * wide[e] for e, sgn in lst)
    R[k] = s
R = pd.DataFrame(R)
mu = R.mean()
flip = mu < -0.5
R.loc[:, flip] = -R.loc[:, flip]
R = R.loc[:, R.mean() > 0.5]
print(f"  R_full net-demand nodes {R.shape[1]} stations  (the former own_all: about 106)")

# ── 3) gate classes and the check against ground truth ──
print("=== 3) gate classes x ruling against ground truth ===", flush=True)
lev = roster_levels("TEPCO")
tru = qdf(
    "SELECT station_norm, to_char(ts,'YYYY-MM-DD HH24:00'), flow_mw FROM validation.tepco_bank_fy2024_full",
    ["nm", "ts", "mw"],
    ["mw"],
)
tru["key"] = tru.nm.map(norm2)
tw = tru.pivot_table(index="ts", columns="key", values="mw", aggfunc="sum")
tw.index = pd.to_datetime(tw.index)
tw = tw.reindex(IDX)
res = []
for k in R.columns:
    if k not in lev.index:
        continue
    l = float(lev.loc[k])
    rm = float(R[k].mean())
    if l <= 0:
        continue
    q = rm / l
    tier = "z1" if 0.6 <= q <= 1.4 else ("z1s" if 1.4 < q <= 4.0 else "out")
    m1 = dict(key=k, ratio=round(q, 2), tier=tier, has_truth=k in tw.columns)
    if k in tw.columns:
        t = tw[k].values
        m = np.isfinite(t)
        if m.sum() >= 4000 and np.nanmean(t) > 0.5:
            e = R[k].values if tier == "z1" else l * (R[k].values / rm)
            mt, me = float(t[m].mean()), float(e[m].mean())
            m1["ape"] = round(abs(me - mt) / mt * 100, 1)
            m1["r"] = (
                round(float(np.corrcoef(e[m], t[m])[0, 1]), 3) if np.std(e[m]) > 1e-9 else np.nan
            )
    res.append(m1)
d = pd.DataFrame(res)
if d.empty:
    print("  nothing matched -> stop")
    sys.exit(1)
print(
    f"  matched to a level {len(d)} stations: z1 candidates {int((d.tier == 'z1').sum())} / z1s candidates {int((d.tier == 'z1s').sum())} / outside the gate {int((d.tier == 'out').sum())}"
)
print(f"  (current v4: z1=39 / z1s=~700 (TEPCO's share of 741 nationally))")
for tier in ("z1", "z1s"):
    g = d[(d.tier == tier) & d.ape.notna()]
    if len(g):
        print(
            f"  {tier}: checked against ground truth {len(g)} stations  median APE {g.ape.median():.1f}%  median corr {g.r.median():.3f}  corr>=0.8: {(g.r >= 0.8).mean() * 100:.0f}%"
        )
d.to_csv(f"{ROOT}/artifacts/out/tepco_amatrix_kcl.csv", index=False, encoding="utf-8-sig")
print("[output] tepco_amatrix_kcl.csv")
