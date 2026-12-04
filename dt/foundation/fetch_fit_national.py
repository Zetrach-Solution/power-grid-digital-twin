#!/usr/bin/env python3
"""Fetch the national per-facility FIT certification data (47 prefectures) from fit-portal and sum it to capacity by area and tier.
The capacity input of pv1's national rollout. Facility-level values (AC = generation output, DC = total PV module output) are
summed prefecture -> area -> tier.
- PV only, in operation by September 2024 (mid FY2024; the same caliber as the physical formula's FIT table B of 2024-09)
- tiers: <10kW / 10-50 / 50-2000 (high voltage) / 2000+ (extra-high voltage), by AC
- a missing DC ("-") is filled with AC x DC/AC overload ratio (<10 = 1.08, others = 1.28, provisional)
- the count of <10 kW facilities is summed too, for self-consumption
Output: data/fit_device_2024/*.xlsx, artifacts/fit/fit_device_regional_2024.csv"""

import os
import re
import subprocess
import sys

import numpy as np
import openpyxl
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
ROOT = str(
    __import__("pathlib").Path(__file__).resolve().parents[2]
)  # clean room: relative to the repository (2026-07-28)
DLDIR = f"{ROOT}/data/fit_device_2024"
os.makedirs(DLDIR, exist_ok=True)
# cjk-ok-begin: data   (prefecture names: the download file names and the keys of the area map)
FID = {  # 47 prefectures -> fit-portal file ID (read off the browser, 2026-07-16)
    "北海道": "00PJ200000MYH8aMAH",
    "青森県": "00PJ200000MYH8kMAH",
    "岩手県": "00PJ200000MYH8pMAH",
    "宮城県": "00PJ200000MYH8uMAH",
    "秋田県": "00PJ200000MYH8zMAH",
    "山形県": "00PJ200000MYH99MAH",
    "福島県": "00PJ200000MYH9EMAX",
    "茨城県": "00PJ200000MYH9OMAX",
    "栃木県": "00PJ200000MYH9TMAX",
    "群馬県": "00PJ200000MYH9YMAX",
    "埼玉県": "00PJ200000MYH9dMAH",
    "千葉県": "00PJ200000MYH9nMAH",
    "東京都": "00PJ200000MYH9sMAH",
    "神奈川県": "00PJ200000MYH9xMAH",
    "山梨県": "00PJ200000MYGKZMA5",
    "長野県": "00PJ200000MYHAMMA5",
    "新潟県": "00PJ200000MYH9ZMAX",
    "静岡県": "00PJ200000MYHANMA5",
    "富山県": "00PJ200000MYH9FMAX",
    "石川県": "00PJ200000MYHA7MAP",
    "岐阜県": "00PJ200000MYFLyMAP",
    "愛知県": "00PJ200000MYHAgMAP",
    "三重県": "00PJ200000MYHAlMAP",
    "福井県": "00PJ200000MYHACMA5",
    "滋賀県": "00PJ200000MYHAqMAP",
    "京都府": "00PJ200000MYHAvMAP",
    "大阪府": "00PJ200000MYHB5MAP",
    "兵庫県": "00PJ200000MYG25MAH",
    "奈良県": "00PJ200000MYHBKMA5",
    "和歌山県": "00PJ200000MYHBPMA5",
    "鳥取県": "00PJ200000MYHBUMA5",
    "島根県": "00PJ200000MYHBjMAP",
    "岡山県": "00PJ200000MYHBoMAP",
    "広島県": "00PJ200000MYHByMAP",
    "山口県": "00PJ200000MYHC3MAP",
    "徳島県": "00PJ200000MYHCIMA5",
    "香川県": "00PJ200000MYHCSMA5",
    "愛媛県": "00PJ200000MYHCXMA5",
    "高知県": "00PJ200000MYHCcMAP",
    "福岡県": "00PJ200000MYHCmMAP",
    "佐賀県": "00PJ200000MYHCwMAP",
    "長崎県": "00PJ200000MYHD1MAP",
    "熊本県": "00PJ200000MYHDBMA5",
    "大分県": "00PJ200000MYHDQMA5",
    "宮崎県": "00PJ200000MYHDVMA5",
    "鹿児島県": "00PJ200000MYHDaMAP",
    "沖縄県": "00PJ200000MYHDfMAP",
}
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


def dl(pref, fid):
    fp = f"{DLDIR}/{pref}.xlsx"
    if os.path.exists(fp) and os.path.getsize(fp) > 10000:
        return fp
    url = f"https://www.fit-portal.go.jp/servlet/servlet.FileDownload?retURL=%2Fapex%2FPublicInfo&file={fid}"
    subprocess.run(["curl", "-sL", url, "-o", fp], capture_output=True)
    return fp if os.path.exists(fp) and os.path.getsize(fp) > 10000 else None


def parse_ym(x):
    m = re.search(r"(\d{4}).*?(\d{1,2})", str(x))
    return pd.Timestamp(int(m.group(1)), int(m.group(2)), 1) if m else pd.NaT


def tier_of(ac):
    return "lt10" if ac < 10 else ("t10_50" if ac < 50 else ("t50_2000" if ac < 2000 else "ge2000"))


CUT = pd.Timestamp(2024, 9, 30)
rows = []
fails = []
for i, (pref, fid) in enumerate(FID.items(), 1):
    fp = dl(pref, fid)
    if not fp:
        fails.append(pref)
        print(f"  [{i}/47] {pref} download failed")
        continue
    try:
        wb = openpyxl.load_workbook(fp, read_only=True)
        ws = wb["認定設備"]  # cjk-ok: data
        acc = {t: [0.0, 0.0, 0] for t in ["lt10", "t10_50", "t50_2000", "ge2000"]}
        for r in ws.iter_rows(min_row=4, values_only=True):
            if not r or len(r) < 14 or r[1] is None:
                continue
            if str(r[6]).strip() != "太陽光":  # cjk-ok: data
                continue
            ym = parse_ym(r[13])
            if pd.isna(ym) or ym > CUT:
                continue
            try:
                ac = float(re.sub(r"[^0-9.]", "", str(r[7])))
            except Exception:
                continue
            if ac <= 0:
                continue
            try:
                dc = float(re.sub(r"[^0-9.]", "", str(r[10])))
            except Exception:
                dc = np.nan
            if not np.isfinite(dc) or dc <= 0:
                dc = ac * (1.08 if ac < 10 else 1.28)
            t = tier_of(ac)
            acc[t][0] += ac
            acc[t][1] += dc
            acc[t][2] += 1
        wb.close()
        u = PREF2U[pref]
        for t, (a, d, n) in acc.items():
            rows.append((u, pref, t, a, d, n))
        tot = sum(a for a, _, _ in acc.values())
        print(f"  [{i}/47] {pref}→{u}: PV AC={tot / 1000:.0f}MW <10kW facilities={acc['lt10'][2]}")
    except Exception as e:
        fails.append(pref)
        print(f"  [{i}/47] {pref} parse failed: {e}")

df = pd.DataFrame(rows, columns=["utility", "pref", "tier", "ac_kw", "dc_kw", "n"])
reg = (
    df.groupby(["utility", "tier"])
    .agg(ac_kw=("ac_kw", "sum"), dc_kw=("dc_kw", "sum"), n=("n", "sum"))
    .reset_index()
)
reg.to_csv(f"{ROOT}/artifacts/fit/fit_device_regional_2024.csv", index=False, encoding="utf-8-sig")
# facilities for self-consumption (the count of <10 kW facilities per area)
jika = df[df.tier == "lt10"].groupby("utility")["n"].sum()
jika.to_csv(f"{ROOT}/artifacts/fit/fit_jika_kensu_2024.csv", encoding="utf-8-sig")
print(f"\n===== PV capacity by area and tier (FIT per facility, in operation by 2024-09) =====")
pv = reg.pivot_table(index="utility", columns="tier", values="ac_kw", fill_value=0) / 1000
for u in pv.index:
    r = pv.loc[u]
    tot = r.sum()
    print(
        f"  {u:9} <10={r.get('lt10', 0):6.0f} 10-50={r.get('t10_50', 0):6.0f} HV={r.get('t50_2000', 0):6.0f} EHV={r.get('ge2000', 0):6.0f} total={tot:6.0f}MW EHV share={100 * r.get('ge2000', 0) / tot:.0f}% <10 count={int(jika.get(u, 0)):,}"
    )
print(
    f"\n[done] failed={fails if fails else 'none'}  output: fit_device_regional_2024.csv / fit_jika_kensu_2024.csv"
)
