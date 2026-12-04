#!/usr/bin/env python3
"""FIT table B (end of September 2024; capacity in operation = new B2-1 + transferred B2-2) -> PV capacity by municipality and
size tier -> summed to each utility area.
Tiers: <10kW / 10-50 / 50-2000 (high voltage) / 2000+ (extra-high voltage).
Municipality to utility follows the utility column of METI's electric power survey statistics, table 6-2 (names matched with
blanks removed).
DC estimate = AC x TEPCO's measured DC/AC overload ratio (per tier, from capacity_summary; applying it nationally is a stated
assumption)."""

import csv
import sys
import unicodedata

import numpy as np
import openpyxl

sys.stdout.reconfigure(encoding="utf-8")
XLSX = "fitb_202409.xlsx"
# TEPCO per-plant DC/AC overload ratio: measured, from capacity_summary
OVERLOAD = {"lt10": 1.080, "t10_50": 1.285, "t50_2000": 1.196, "ge2000": 1.281}


def norm(s):
    return unicodedata.normalize("NFKC", str(s or "")).replace(" ", "").replace("　", "").strip()


# ── The PV columns of B2-1 and B2-2 (0: municipality name, 1: under 10 kW, 2: of which co-located, 3: 10 kW and over in total,
#    4: of which under 50, 5: 50-500, 6: 500-1000, 7: 1000-2000, 8: 2000 and over) ──
def read_sheet(ws):
    d = {}
    rows = ws.iter_rows(values_only=True)
    for row in rows:
        if row[0] is None:
            continue
        name = norm(row[0])
        # cjk-ok-begin: data
        if not name or name.startswith("【") or name in ("市町村名", "合計", "全国計"):
            continue
        # cjk-ok-end
        try:
            v10 = float(row[1] or 0)
            lt50 = float(row[4] or 0)
            m50_2000 = float(row[5] or 0) + float(row[6] or 0) + float(row[7] or 0)
            ge2000 = float(row[8] or 0)
        except (TypeError, ValueError):
            continue
        if name in d:
            a = d[name]
            d[name] = (a[0] + v10, a[1] + lt50, a[2] + m50_2000, a[3] + ge2000)
        else:
            d[name] = (v10, lt50, m50_2000, ge2000)
    return d


wb = openpyxl.load_workbook(XLSX, read_only=True)
tot = {}
for sn in ["表B②－１", "表B②－２"]:  # cjk-ok: data
    for name, v in read_sheet(wb[sn]).items():
        if name in tot:
            a = tot[name]
            tot[name] = tuple(x + y for x, y in zip(a, v, strict=False))
        else:
            tot[name] = v
print(
    f"[table B] municipalities={len(tot)}  national PV AC: <10kW={sum(v[0] for v in tot.values()) / 1e6:.2f}GW "
    f"10-50={sum(v[1] for v in tot.values()) / 1e6:.2f}GW 50-2000={sum(v[2] for v in tot.values()) / 1e6:.2f}GW "
    f"2000+={sum(v[3] for v in tot.values()) / 1e6:.2f}GW"
)

# ── Municipality to utility: a fixed prefecture-to-area map, plus municipality-level exceptions in prefectures split between areas ──
# cjk-ok-begin: data   (prefecture and municipality names, matched against the FIT table)
PREF2U = {}
for prefs, u in [
    (["北海道"], "HOKKAIDO"),
    (["青森県", "岩手県", "宮城県", "秋田県", "山形県", "福島県", "新潟県"], "TOHOKU"),
    (["茨城県", "栃木県", "群馬県", "埼玉県", "千葉県", "東京都", "神奈川県", "山梨県"], "TEPCO"),
    (["長野県", "岐阜県", "愛知県", "三重県"], "CHUBU"),
    (["静岡県"], "CHUBU"),  # default Chubu; the TEPCO part is in the exception table
    (["富山県", "石川県", "福井県"], "HOKURIKU"),
    (["滋賀県", "京都府", "大阪府", "兵庫県", "奈良県", "和歌山県"], "KANSAI"),
    (["鳥取県", "島根県", "岡山県", "広島県", "山口県"], "CHUGOKU"),
    (["徳島県", "香川県", "愛媛県", "高知県"], "SHIKOKU"),
    (["福岡県", "佐賀県", "長崎県", "熊本県", "大分県", "宮崎県", "鹿児島県"], "KYUSHU"),
    (["沖縄県"], "OKINAWA"),
]:
    for p in prefs:
        PREF2U[p] = u
# Exceptions (power geography, by municipality): Shizuoka east of the Fuji River = TEPCO / Shirakawa village in Gifu = Hokuriku /
# the Kumano-nada coast of Mie = Kansai
EXC = {}
for city in [
    "熱海市",
    "伊東市",
    "伊豆市",
    "伊豆の国市",
    "下田市",
    "三島市",
    "沼津市",
    "裾野市",
    "御殿場市",
    "富士市",
    "富士宮市",
    "東伊豆町",
    "河津町",
    "南伊豆町",
    "松崎町",
    "西伊豆町",
    "函南町",
    "清水町",
    "長泉町",
    "小山町",
]:
    EXC["静岡県" + city] = "TEPCO"
EXC["岐阜県白川村"] = "HOKURIKU"
for city in ["熊野市", "尾鷲市", "紀北町", "御浜町", "紀宝町"]:
    EXC["三重県" + city] = "KANSAI"
# cjk-ok-end

import re


def muni2u(name):
    m = re.match(r"(北海道|東京都|京都府|大阪府|.{2,3}県)(.*)", name)  # cjk-ok: data
    if not m:
        return None
    pref, rest = m.group(1), m.group(2)
    # cjk-ok-begin: data
    rest_nogun = re.sub(
        r"^.{1,6}?郡", "", rest
    )  # strip the district (gun) before matching the exceptions
    # cjk-ok-end
    for key in (pref + rest, pref + rest_nogun):
        if key in EXC:
            return EXC[key]
    return PREF2U.get(pref)


# ── Matching and area totals ──
from collections import defaultdict

reg = defaultdict(lambda: np.zeros(4))
unmatched = []
for name, v in tot.items():
    u = muni2u(name)
    if u is None:
        unmatched.append((name, sum(v)))
        continue
    reg[u] += np.array(v)
um_cap = sum(c for _, c in unmatched)
all_cap = sum(sum(v) for v in tot.values())
print(
    f"[match] unmatched={len(unmatched)} municipalities, capacity={um_cap / 1e6:.3f}GW ({100 * um_cap / all_cap:.2f}%), largest: "
    + ", ".join(f"{n}({c / 1e3:.0f}MW)" for n, c in sorted(unmatched, key=lambda x: -x[1])[:6])
)

print(f"\n[installed PV capacity by area, AC (MW), end of September 2024, FIT+FIP]")
print(
    f"  {'utility':10} {'<10kW':>8} {'10-50':>8} {'50-2000':>9} {'2000+':>8} {'total':>9} {'EHV %':>7}"
)
out = []
for u in sorted(reg, key=lambda x: -reg[x].sum()):
    v = reg[u] / 1000
    print(
        f"  {u:10} {v[0]:8.0f} {v[1]:8.0f} {v[2]:9.0f} {v[3]:8.0f} {v.sum():9.0f} {100 * v[3] / v.sum():6.1f}%"
    )
    out.append([u] + [round(x, 1) for x in v] + [round(v.sum(), 1)])
with open("fit_regional_capacity_202409.csv", "w", encoding="utf-8-sig", newline="") as f:
    w = csv.writer(f)
    w.writerow(
        ["utility", "ac_lt10_mw", "ac_10_50_mw", "ac_50_2000_mw", "ac_ge2000_mw", "ac_total_mw"]
    )
    w.writerows(out)
print("\n[output] fit_regional_capacity_202409.csv")

# municipality-level detail (kW, for the calculation engine)
with open("fit_muni_capacity_202409.csv", "w", encoding="utf-8-sig", newline="") as f:
    w = csv.writer(f)
    w.writerow(["muni", "utility", "ac_lt10_kw", "ac_10_50_kw", "ac_50_2000_kw", "ac_ge2000_kw"])
    for name, v in sorted(tot.items()):
        u = muni2u(name)
        if u:
            w.writerow([name, u] + [round(x, 1) for x in v])
print("[output] fit_muni_capacity_202409.csv (municipality level)")
