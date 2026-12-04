#!/usr/bin/env python3
"""Load METI's FY2024 municipal tables: demand (table 6-1) and reverse flow (table 6-2). The raw xlsx files are already
downloaded to data/meti_demand/.

The caliber of the existing FY2023 rows was worked out from them and is followed exactly: 6-1 demand = the total
(column 5); 6-2 demand = the total reverse flow (column 12) and pv_reverse = solar (column 8).
municipality_name is '<prefecture> <municipality>', utility is 'JAPAN', municipality_code is ''.
Idempotent: only the FY2024 range (2024-04 to 2025-03) is deleted and inserted, so FY2023 is unchanged; a guard
against one fiscal year contaminating another."""

import csv
import io
import re
import sys

import openpyxl

sys.stdout.reconfigure(encoding="utf-8")
ROOT = str(__import__("pathlib").Path(__file__).resolve().parents[2])
from dt import db as _db

# cjk-ok-begin: data
PREF = {
    "北海道",
    "青森県",
    "岩手県",
    "宮城県",
    "秋田県",
    "山形県",
    "福島県",
    "茨城県",
    "栃木県",
    "群馬県",
    "埼玉県",
    "千葉県",
    "東京都",
    "神奈川県",
    "新潟県",
    "富山県",
    "石川県",
    "福井県",
    "山梨県",
    "長野県",
    "岐阜県",
    "静岡県",
    "愛知県",
    "三重県",
    "滋賀県",
    "京都府",
    "大阪府",
    "兵庫県",
    "奈良県",
    "和歌山県",
    "鳥取県",
    "島根県",
    "岡山県",
    "広島県",
    "山口県",
    "徳島県",
    "香川県",
    "愛媛県",
    "高知県",
    "福岡県",
    "佐賀県",
    "長崎県",
    "熊本県",
    "大分県",
    "宮崎県",
    "鹿児島県",
    "沖縄県",
}
# cjk-ok-end


def q(sql):
    return (
        _db.psql(["-tAc", sql], strict=True, capture_output=True)
        .stdout.decode("utf-8", "replace")
        .strip()
    )


def num(x):
    if x is None:
        return None
    m = re.search(r"-?\d+\.?\d*", str(x).replace(",", ""))
    return float(m.group()) if m else None


def ym_of(sheet):
    m = re.match(r"^(\d{4})\.(\d{1,2})$", sheet.strip())
    return f"{m.group(1)}-{int(m.group(2)):02d}-01" if m else None


rows = []


def main():
    """The load: everything this script did at import. Importing it now does none of it (Zetrach-Solution/power-grid-dt-history#979)."""
    for src, fp, dem_col, pv_col in [
        ("6-1", "6-1-2024.xlsx", 5, None),
        ("6-2", "6-2-2024.xlsx", 12, 8),
    ]:
        wb = openpyxl.load_workbook(f"{ROOT}/data/meti_demand/{fp}", read_only=True)
        for sh in wb.sheetnames:
            ym = ym_of(sh)
            if not ym or not (ym >= "2024-04-01" and ym <= "2025-03-01"):
                continue  # FY2024 only
            for r in wb[sh].iter_rows(values_only=True):
                if not r or len(r) <= dem_col:
                    continue
                pref = str(r[1]).strip() if r[1] else ""
                city = str(r[2]).strip() if len(r) > 2 and r[2] else ""
                if pref not in PREF or not city or "計" in city:  # cjk-ok: data
                    continue
                dem = num(r[dem_col])
                pv = num(r[pv_col]) if pv_col is not None else None
                if dem is None:
                    continue
                rows.append(
                    ("JAPAN", ym, "", f"{pref} {city}", dem, pv if pv is not None else "", src)
                )
        wb.close()
        print(f"[{src}] {fp}: {sum(1 for x in rows if x[6] == src):,} rows")
    # idempotent: DELETE (the FY2024 range only), then INSERT
    q(
        "DELETE FROM public_data.meti_demand_stats WHERE table_source IN ('6-1','6-2') AND year_month>='2024-04-01' AND year_month<='2025-03-01';"
    )
    buf = io.StringIO()
    w = csv.writer(buf)
    for r in rows:
        w.writerow(r)
    p = _db.psql(
        [
            "-c",
            "COPY public_data.meti_demand_stats(utility,year_month,municipality_code,municipality_name,demand_mwh,pv_reverse_mwh,table_source) FROM STDIN WITH (FORMAT csv)",
        ],
        input=buf.getvalue().encode(),
        capture_output=True,
    )
    if p.returncode:
        print("COPY err:", p.stderr.decode("utf-8", "replace")[:400])
        sys.exit(1)
    # check: totals by fiscal year (FY2023 against FY2024; the guard is an unchanged FY2023 row count)
    print("\n===== check =====")
    print("by table_source and fiscal year: rows / total demand GWh / total PV reverse flow GWh:")
    print(
        q("""SELECT table_source,
  CASE WHEN year_month<'2024-04-01' THEN 'FY2023' ELSE 'FY2024' END fy,
  count(*), round(sum(demand_mwh)/1000)::text, coalesce(round(sum(pv_reverse_mwh)/1000)::text,'-')
  FROM public_data.meti_demand_stats WHERE table_source IN ('6-1','6-2') GROUP BY 1,2 ORDER BY 1,2""")
    )


if __name__ == "__main__":
    main()
