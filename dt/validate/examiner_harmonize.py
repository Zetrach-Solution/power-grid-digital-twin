#!/usr/bin/env python3
"""Examiner calendar harmonisation (A1): aligning the scale of the monthly macro readings. A reporting layer
that has no effect on the estimate.

The physics, shown on the data (2026-07-18):
  EGC monthly sales are on a meter-reading-month basis, roughly calendar-month consumption lagged by half a
  month. In all ten areas corr(EGC_m, a*OCCTO_{m-1} + (1-a)*OCCTO_m) jumps to 0.93-0.98 at a = 0.3-0.5.
  TEPCO ground-truth wedge: truth/EGC monthly CV = 0.094 (the examiner floor); est/truth residual CV = 0.015.
Method (firewall: a is fitted between the two examiner statistics, EGC and OCCTO, only; our estimate is what
gets transformed and takes no part in the fit):
  1) a_u = argmax corr(EGC(m), a*OCCTO(m-1) + (1-a)*OCCTO(m))  [FY2024, 12 months, OCCTO 2024-03 available]
  2) est_b(m) = a*est(m-1) + (1-a)*est(m)  [11 months without April: there is no est for 2024-03]
  3) reading: CV(est/EGC) against CV(est_b/EGC) over the same 11 months.
Output: out/examiner_harmonized_fy2024.csv (feeds the monthly readings of the explorer's demand reconciliation)
"""

import io
import sys

import numpy as np
import pandas as pd

# For the freeze and reproduction: the database container can be swapped by an environment variable (the default is the current development database).
#   A reproduction on the frozen baseline names its container in DT_DB_CONTAINER (the host setting PGDT_FROZEN_CONTAINER_NAME).
from dt import db as _db  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")

OCC = {
    "HOKKAIDO": 1,
    "TOHOKU": 2,
    "TEPCO": 3,
    "CHUBU": 4,
    "HOKURIKU": 5,
    "KANSAI": 6,
    "CHUGOKU": 7,
    "SHIKOKU": 8,
    "KYUSHU": 9,
    "OKINAWA": 10,
}
MONTHS = [
    "2024-04",
    "2024-05",
    "2024-06",
    "2024-07",
    "2024-08",
    "2024-09",
    "2024-10",
    "2024-11",
    "2024-12",
    "2025-01",
    "2025-02",
    "2025-03",
]
PREV = ["2024-03"] + MONTHS[:-1]


def q(sql):
    p = _db.psql(["-A", "-F", "|", "-t", "-c", sql], capture_output=True)
    err = p.stderr.decode("utf-8", "replace").strip()
    if err:
        print("ERR:", err[:300])
        sys.exit(1)
    return pd.read_csv(io.StringIO(p.stdout.decode("utf-8", "replace")), sep="|", header=None)


est = q("""SELECT utility, to_char(ts,'YYYY-MM'), round(sum(demand_net_mw)/count(DISTINCT ts))
FROM lab_data.estimated_demand WHERE fiscal_year = 2024 AND run_id LIKE 'stage2_pvaware_fy2024_%'
GROUP BY 1,2 ORDER BY 1,2""")
est.columns = ["u", "ym", "mw"]
ep = est.pivot(index="u", columns="ym", values="mw")

egc = q("""SELECT utility, to_char(year_month,'YYYY-MM'),
 round(sum(demand_gwh)*1000.0/max(extract(epoch FROM (year_month+interval '1 month')-year_month)/3600.0))
FROM public_data.area_demand_by_voltage
WHERE voltage_class IN ('high','low') AND year_month>='2024-04-01' AND year_month<'2025-04-01'
GROUP BY 1,2""")
egc.columns = ["u", "ym", "mw"]
gp = egc.pivot(index="u", columns="ym", values="mw")

occ = q("""SELECT area_code, to_char(ts,'YYYY-MM'), round(avg(demand_mw))
FROM public_data.occto_supply_demand WHERE ts>='2024-03-01' AND ts<'2025-04-01' GROUP BY 1,2""")
occ.columns = ["ac", "ym", "mw"]
inv = {v: k for k, v in OCC.items()}
occ["u"] = occ.ac.map(inv)
op = occ.pivot(index="u", columns="ym", values="mw")

rows = []
for u in OCC:
    g = gp.loc[u, MONTHS].values.astype(float)
    o = op.loc[u, MONTHS].values.astype(float)
    o_p = op.loc[u, PREV].values.astype(float)
    best = (0.0, -9.0)
    for a in np.arange(0, 1.001, 0.05):
        mix = a * o_p + (1 - a) * o
        c = np.corrcoef(g, mix)[0, 1]
        if c > best[1]:
            best = (round(float(a), 2), float(c))
    alpha, corr_h = best
    corr_0 = float(np.corrcoef(g, o)[0, 1])
    e = ep.loc[u, MONTHS].values.astype(float)
    r_raw = e / g
    e_b = alpha * e[:-1] + (1 - alpha) * e[1:]  # May..Mar (11 months)
    r_h = e_b / g[1:]
    # Sample standard deviation (n - 1), as everywhere else (decision 0004, point 2; IWA-81).
    cv = lambda x: float(np.std(x, ddof=1) / np.mean(x))
    rows.append(
        dict(
            utility=u,
            alpha=alpha,
            corr_same=round(corr_0, 3),
            corr_harm=round(corr_h, 3),
            cv_raw12=round(cv(r_raw), 3),
            cv_raw11=round(cv(r_raw[1:]), 3),
            cv_harm11=round(cv(r_h), 3),
            ratio_med=round(float(np.median(r_raw)), 3),
            **{f"rh_{m[2:]}": round(float(v), 3) for m, v in zip(MONTHS[1:], r_h, strict=False)},
        )
    )
df = pd.DataFrame(rows)
print(
    df[
        [
            "utility",
            "alpha",
            "corr_same",
            "corr_harm",
            "cv_raw12",
            "cv_raw11",
            "cv_harm11",
            "ratio_med",
        ]
    ].to_string(index=False)
)
# --out PATH writes elsewhere (the H0 re-score uses artifacts/validation/h0/); the
# default is unchanged, and so is every number (IWA-67).
_out = (
    sys.argv[sys.argv.index("--out") + 1]
    if "--out" in sys.argv
    else "artifacts/out/examiner_harmonized_fy2024.csv"
)
df.to_csv(_out, index=False, encoding="utf-8-sig")
print(f"\n[output] {_out}")
