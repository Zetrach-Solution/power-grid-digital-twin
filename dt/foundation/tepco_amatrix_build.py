#!/usr/bin/env python3
"""TEPCO A matrix, step 1: build the edge table (the topology) from the raw column headers.

Found on 2026-07-18: a column of TEPCO's raw CSVs is named "<measuring station>(<type>) - <line name><circuits>L".
  Example (cjk-ok: data): 浦和(変) - 岸町線1･2L
  is the Kishimachi line (circuits 1 and 2 bundled) measured at Urawa substation. The line name encodes the far-end
  station (the Kishimachi line leads to Kishimachi substation). The database's equipment_name keeps only the measuring
  station prefix (ingestion dropped the line-name suffix), so the raw headers have to be parsed again.
Sign convention (observed in the measurements): flow into the measuring point is positive (Urawa's Omiya line at -8
  is power sent to Omiya).

This script parses every line column of 66kV, 154kV and kikan -> (file, colidx, measuring station, line name,
  far-end candidate), matches each far end to a roster or master station name -> the edge table and a match-rate report.
"""

import glob
import os
import pathlib
import re
import sys

import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
_R = pathlib.Path(__file__).resolve()
while not (_R / "pyproject.toml").exists():
    _R = _R.parent
from dt.engine.estimate.v6_5 import ROOT, norm2, qdf

# ── 1) parse the headers ──
print("=== 1) parse the raw column headers ===", flush=True)
rows = []
for d in ("66kV", "154kV", "kikan"):
    for f in sorted(glob.glob(f"{ROOT}/data/flow_fy2024/{d}/*.csv")):
        stem = os.path.splitext(os.path.basename(f))[0]
        head = open(f, "rb").read(120000).decode("cp932", errors="replace")
        cols = head.split("\n", 1)[0].rstrip("\r").split(",")
        for ci, c in enumerate(cols):
            c = c.strip().strip('"').strip()  # strip leftover CSV quotes
            if ci == 0 or not c:
                continue
            m = re.match(r"^(.*?)(?:[（(](変|開|発|局)[）)])?\s*[-−]\s*(.+)$", c)  # cjk-ok: data
            if m and m.group(3):
                st, typ, dev = m.group(1).strip(), m.group(2) or "", m.group(3).strip()
            else:
                st, typ, dev = "", "", c
            rows.append(dict(dirn=d, stem=stem, colidx=ci, raw=c, meas=st, meas_typ=typ, dev=dev))
h = pd.DataFrame(rows)
h["is_bank"] = h.dev.str.match(r"^[０-９0-9･・,、]+B$")  # cjk-ok: data
h["is_line"] = h.dev.str.contains("線")  # cjk-ok: data
print(
    f"  columns {len(h)} (bank {h.is_bank.sum()} / line {h.is_line.sum()} / other {(~h.is_bank & ~h.is_line).sum()})"
)

# ── 2) far-end name matching ──
print("=== 2) match line names to far-end stations ===", flush=True)
ros = qdf("SELECT name FROM canonical.haihen_roster WHERE utility='TEPCO'", ["nm"])
ms = qdf(
    "SELECT coalesce(station_name,station_id) FROM lab_data.substation_master WHERE utility='TEPCO'",
    ["nm"],
)
keys = {norm2(x) for x in pd.concat([ros.nm, ms.nm]) if x} - {""}
# The measuring stations join the station name space too (154 kV primary substations included)
meas_keys = {norm2(x) for x in h.meas if x} - {""}
allkeys = keys | meas_keys


def line_base(dev):
    """The stem of a line name: strips the line number, circuit count, the circuit suffix L and any branch.
    Examples (cjk-ok: data): 岸町線1･2L -> 岸町, 北富士線 -> 北富士"""
    s = re.sub(r"[０-９0-9･・,、]+L$", "", dev.strip())  # cjk-ok: data
    s = re.sub(r"(第?[０-９0-9]+号?)?線.*$", "", s)  # cjk-ok: data
    s = re.sub(r"分岐.*$", "", s)  # cjk-ok: data
    return norm2(s)


ln = h[h.is_line].copy()
ln["far"] = ln.dev.map(line_base)
ln["far_hit"] = ln.far.isin(allkeys)
ln["meas_key"] = ln.meas.map(norm2)
print(
    f"  line columns {len(ln)}: far end matched {ln.far_hit.sum()} ({ln.far_hit.mean() * 100:.0f}%)"
)
print(
    f"  measuring station matched {ln.meas_key.isin(allkeys).sum()} ({ln.meas_key.isin(allkeys).mean() * 100:.0f}%)"
)
print("\n  [unmatched far ends, most frequent first]")
miss = ln[~ln.far_hit].groupby("far").size().sort_values(ascending=False)
print("  " + " / ".join(f"{k}({v})" for k, v in miss.head(15).items()))
# Find lines measured from both ends (one physical line measured at each end): needed to dedup far-end contributions
ln["edge"] = [tuple(sorted([a, b])) for a, b in zip(ln.meas_key, ln.far, strict=True)]
both = (
    ln[ln.far_hit]
    .groupby("edge")
    .agg(n_meas=("colidx", "size"), stations=("meas_key", lambda s: len(set(s))))
)
n_both = int((both.stations >= 2).sum())
print(
    f"\n  edges (far end matched, circuits bundled) {len(both)} / measured at both ends {n_both} ({n_both / len(both) * 100:.0f}%)"
)
ln.to_csv(f"{ROOT}/artifacts/out/tepco_edges_raw.csv", index=False, encoding="utf-8-sig")
print("[output] tepco_edges_raw.csv")
