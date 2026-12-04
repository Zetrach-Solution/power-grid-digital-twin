#!/usr/bin/env python3
"""Re-sum the per-facility FIT data, with outliers handled as the reference R script 02_pv_assign.R handles them:
(1) DC/AC per facility; (2) the mean DC/AC overload ratio per tier = sum dc / sum ac over facilities with ratio < 2;
(3) DC missing or DC/AC >= 2 -> replaced with avg_kaseki x AC; (4) sum AC and sum DC (corrected) by area and tier.
(The original author's note, that the capacity data has errors and outliers must be excluded, and script 02's implementation,
applied nationally.)"""

import glob
import os
import re
import sys

import numpy as np
import openpyxl
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
ROOT = str(
    __import__("pathlib").Path(__file__).resolve().parents[2]
)  # clean room: relative to the repository (2026-07-28)
DLDIR = f"{ROOT}/data/fit_device_2024"
# cjk-ok-begin: data   (prefecture names: the downloaded file names)
PREF2U = {}
for prefs, u in [
    (["北海道"], "HOKKAIDO"),
    (["青森県", "岩手県", "宮城県", "秋田県", "山形県", "福島県", "新潟県"], "TOHOKU"),
    (["茨城県", "栃木県", "群馬県", "埼玉県", "千葉県", "東京都", "神奈川県", "山梨県"], "TEPCO"),
    (["長野県", "岐阜県", "愛知県", "三重県", "静岡県"], "CHUBU"),
    (["富山県", "石川県", "福井県"], "HOKURIKU"),
    (["滋賀県", "京都府", "大阪府", "兵庫県", "奈良県", "和歌山県"], "KANSAI"),
    (["鳥取県", "島根県", "岡山県", "広島県", "山口県"], "CHUGOKU"),
    (["徳島県", "香川県", "愛媛県", "高知県"], "SHIKOKU"),
    (["福岡県", "佐賀県", "長崎県", "熊本県", "大分県", "宮崎県", "鹿児島県"], "KYUSHU"),
    (["沖縄県"], "OKINAWA"),
]:
    for p in prefs:
        PREF2U[p] = u
# cjk-ok-end
CUT = pd.Timestamp(2024, 9, 30)


def parse_ym(x):
    m = re.search(r"(\d{4}).*?(\d{1,2})", str(x))
    return pd.Timestamp(int(m.group(1)), int(m.group(2)), 1) if m else pd.NaT


def tier_of(ac):
    return "lt10" if ac < 10 else ("t10_50" if ac < 50 else ("t50_2000" if ac < 2000 else "ge2000"))


def fnum(x):
    try:
        return float(re.sub(r"[^0-9.]", "", str(x)))
    except Exception:
        return np.nan


devs = []
for fp in sorted(glob.glob(f"{DLDIR}/*.xlsx")):
    pref = os.path.basename(fp).replace(".xlsx", "")
    u = PREF2U.get(pref)
    if not u:
        continue
    wb = openpyxl.load_workbook(fp, read_only=True)
    ws = wb["認定設備"]  # cjk-ok: data
    for r in ws.iter_rows(min_row=4, values_only=True):
        if not r or len(r) < 14 or r[1] is None:
            continue
        if str(r[6]).strip() != "太陽光":  # cjk-ok: data
            continue
        ym = parse_ym(r[13])
        if pd.isna(ym) or ym > CUT:
            continue
        ac = fnum(r[7])
        dc = fnum(r[10])
        if not np.isfinite(ac) or ac <= 0:
            continue
        devs.append((u, tier_of(ac), ac, dc))
    wb.close()
    print(f"  {pref} done", end="\r")
d = pd.DataFrame(devs, columns=["utility", "tier", "ac", "dc"])
print(f"\n[facilities] PV in operation by 2024-09: {len(d):,}")

# mean DC/AC overload ratio per tier (ratio < 2, valid DC only, per area). Script 02 applies < 2 per substation; here it is
# per facility (the same idea)
d["ratio"] = d["dc"] / d["ac"]
ok = d[np.isfinite(d["dc"]) & (d["dc"] > 0) & (d["ratio"] < 2)]
avg = ok.groupby(["utility", "tier"]).apply(lambda g: g["dc"].sum() / g["ac"].sum()).to_dict()


# correction
def dc_use(row):
    a = avg.get((row["utility"], row["tier"]), 1.28)
    dcv = row["dc"]
    if not np.isfinite(dcv) or dcv <= 0:
        return a * row["ac"]
    if row["ratio"] >= 2:
        return a * row["ac"]
    return dcv


d["dc_c"] = d.apply(dc_use, axis=1)
n_corr = ((~np.isfinite(d["dc"])) | (d["dc"] <= 0) | (d["ratio"] >= 2)).sum()
print(f"[correction] DC missing or ratio≥2 replaced: {n_corr:,} ({100 * n_corr / len(d):.1f}%)")

reg = (
    d.groupby(["utility", "tier"])
    .agg(ac_kw=("ac", "sum"), dc_kw=("dc_c", "sum"), n=("ac", "size"))
    .reset_index()
)
reg.to_csv(f"{ROOT}/artifacts/fit/fit_device_regional_2024.csv", index=False, encoding="utf-8-sig")
reg["r"] = reg["dc_kw"] / reg["ac_kw"]
print("\nDC/AC after correction (area x tier):")
print(reg.pivot_table(index="utility", columns="tier", values="r").round(3).to_string())
print(
    "\n(compare with script 02 on TEPCO after processing: 10-20=1.28 / 20-50=1.29 / HV=1.20 / EHV=1.28)"
)
