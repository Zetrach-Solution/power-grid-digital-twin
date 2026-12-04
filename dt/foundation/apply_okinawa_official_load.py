#!/usr/bin/env python3
"""Okinawa's level anchored on the utility's published loading (2026-07-18; the answer to the island reserve-margin problem).

Problem:  Okinawa's capture ratio was 126% (after the coverage fix). Capacity x structural load factor (carried over from
          TEPCO) overstates it, because island systems carry a high reserve margin.
Answer:   from the utility's okinawa_syscapa, the identity available capacity = operating capacity - expected peak load gives
          each station's peak = op - aki, and level = peak x the area load factor (published by OCCTO; mean/peak = 0.587).
The unifying principle, a ladder of level anchors: (1) calibration on ground truth (the calibration area, TEPCO, only);
  (2) published loading (areas that publish available capacity: Okinawa first; Kyushu's and Chugoku's PDFs were candidates);
  (3) capacity x structural load factor (everywhere else). An upgrade of the data, not a fork of the method.
Acceptance: sum 702 MW / EGC 691 = 1.016 (1.259 before); stations held in reserve with no load, such as Yone (op = aki = 19),
  fall to 0 by themselves.
Output:   updates Okinawa's rows of station_levels_v6.csv (other areas unchanged).

** RETIRED 2026-08-01: do not run **
  The load factor that converts a peak to a mean was taken from avg/max of `public_data.occto_supply_demand` (OCCTO's area
  supply-and-demand record, an examiner statistic). The published capacity okinawa_syscapa is itself a legitimate public
  source, but **the conversion factor was an examiner statistic from outside the calibration area**, which breaks
  discipline 1 ("outside the calibration area no examiner statistic enters the estimating formula"). Contract C17a caught
  it, and the professor ruled that Okinawa **takes the unanchored estimate as it is** (its capture ratio leaves the
  physical band, and that is as far as public data alone reaches).
  The detail and the condition for reviving it: docs/REJECTED.md, the entry on injecting validation data.
  The file stays as evidence of the history, not to be run (a rejection goes into the register; nothing is deleted).
"""

import pathlib
import sys

import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")

sys.exit(
    "[retired] This script was retired on 2026-08-01 as a breach of contract C17a.\n"
    "  It converts a peak to a mean with the load factor of OCCTO's area supply-and-demand record (an examiner statistic),\n"
    "  which puts an examiner statistic into the estimating formula outside the calibration area (discipline 1).\n"
    "  Okinawa takes the unanchored estimate as it is. Detail: docs/REJECTED.md\n"
    "  To revive it, first show that the load factor can come from a public source that is not an examiner statistic."
)

_R = pathlib.Path(__file__).resolve()
while not (_R / "pyproject.toml").exists():
    _R = _R.parent
from dt.engine.estimate.v6_5 import ROOT, norm2, qdf

P = f"{ROOT}/artifacts/out/station_levels_v6.csv"
lv = pd.read_csv(P)
sc = qdf(
    "SELECT station_name, coalesce(op_cap_mw,0), aki_mw FROM public_data.okinawa_syscapa",
    ["nm", "op", "aki"],
    ["op", "aki"],
)
sc["key"] = sc.nm.map(norm2)
sc = sc.dropna(subset=["aki"]).drop_duplicates("key").set_index("key")
sc["peak"] = (sc.op - sc.aki).clip(lower=0)
LF = float(
    qdf(
        """SELECT avg(demand_mw)/max(demand_mw) FROM public_data.occto_supply_demand
    WHERE area_code=10 AND ts>='2024-04-01' AND ts<'2025-04-01'""",
        ["v"],
        ["v"],
    ).v.iloc[0]
)
n = 0
old_sum = lv.loc[lv.utility == "OKINAWA", "level_v6"].sum()
for i in lv.index[lv.utility == "OKINAWA"]:
    k = lv.at[i, "key"]
    if k in sc.index:
        lv.at[i, "level_v6"] = round(float(sc.at[k, "peak"]) * LF, 4)
        n += 1
new_sum = lv.loc[lv.utility == "OKINAWA", "level_v6"].sum()
lv.to_csv(P, index=False, encoding="utf-8-sig")
print(
    f"Okinawa: {n} stations moved to the published-loading anchor (area LF={LF:.3f})  Σlevel {old_sum:.0f}→{new_sum:.0f}MW"
)
print("[output] station_levels_v6.csv (Okinawa rows only)")
