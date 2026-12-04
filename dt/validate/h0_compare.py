#!/usr/bin/env python3
"""H0: compare the re-score with what is published, stratum by stratum (IWA-67).

Run after `h0_rescore.py` and `examiner_harmonize.py --out
artifacts/validation/h0/examiner_harmonized_fy2024.csv`. Reads only; moves nothing.
Writes to `artifacts/validation/h0/`:

  diff_monthly_blind.csv  registry metrics of the ten published runs vs the re-score
  diff_harmonized.csv     artifacts/out/examiner_harmonized_fy2024.csv vs regenerated
  diff_station.csv        artifacts/out/micro_accuracy_v62.csv vs regenerated, by area
                          and measurement quality; rows_identical counts rows equal
                          in every column (the files carry no station key)
  diff_counts.csv         the published counts that rest on these files:
                          validation_entries, the T1 key set, annual capture

Usage:  DT_DB_CONTAINER=pgdt-db python dt/validate/h0_compare.py
"""

import collections
import json
import pathlib
import sys

import pandas as pd

_R = pathlib.Path(__file__).resolve()
while not (_R / "pyproject.toml").exists():
    if _R.parent == _R:
        raise RuntimeError("repository root (pyproject.toml) not found above " + __file__)
    _R = _R.parent
sys.stdout.reconfigure(encoding="utf-8")

from dt.engine.estimate.v6_5 import REGIONS, ROOT, norm2, qdf  # noqa: E402

ROOT = pathlib.Path(ROOT)
H0 = ROOT / "artifacts" / "validation" / "h0"
PUB = ROOT / "artifacts" / "out"
MICRO_COLS = ["reg", "mq", "ape", "r", "pk", "spk", "wpk", "pkm", "em"]


def _delta(a, b, nd=3):
    return None if pd.isna(a) or pd.isna(b) else round(float(b) - float(a), nd)


def monthly():
    reg = qdf(
        """SELECT utility, metrics->>'monthly_blind_ratio_med', metrics->>'monthly_blind_cv',
                        metrics->>'monthly_blind_min', metrics->>'monthly_blind_max'
                 FROM lab_data.estimation_run
                 WHERE is_published AND run_id LIKE 'stage2_pvaware_fy2024_%' ORDER BY 1""",
        ["utility", "ratio_med", "month_cv", "ratio_min", "ratio_max"],
        ["ratio_med", "month_cv", "ratio_min", "ratio_max"],
    ).set_index("utility")
    old = pd.read_csv(PUB / "stage2_monthly_blind.csv", encoding="utf-8-sig").set_index("utility")
    new = pd.read_csv(H0 / "monthly_blind.csv", encoding="utf-8-sig").set_index("utility")
    rows = []
    for u in REGIONS:
        for mtr in ("month_cv", "ratio_med", "ratio_min", "ratio_max"):
            rows.append(
                dict(
                    area=u,
                    metric=mtr,
                    published=reg.at[u, mtr],
                    regenerated=new.at[u, mtr],
                    delta=_delta(reg.at[u, mtr], new.at[u, mtr]),
                    n_months_regenerated=int(new.at[u, "n_months"]),
                    n_stations_published_file=int(old.at[u, "n_stations"]),
                    n_stations_run=int(new.at[u, "n_stations"]),
                )
            )
    return pd.DataFrame(rows)


def harmonized():
    old = pd.read_csv(PUB / "examiner_harmonized_fy2024.csv", encoding="utf-8-sig").set_index(
        "utility"
    )
    new = pd.read_csv(H0 / "examiner_harmonized_fy2024.csv", encoding="utf-8-sig").set_index(
        "utility"
    )
    rows = []
    for u in REGIONS:
        for mtr in ("cv_harm11", "cv_raw11", "cv_raw12", "ratio_med", "alpha"):
            rows.append(
                dict(
                    area=u,
                    metric=mtr,
                    published=old.at[u, mtr],
                    regenerated=new.at[u, mtr],
                    delta=_delta(old.at[u, mtr], new.at[u, mtr]),
                )
            )
    cols_same = list(old.columns) == list(new.columns)
    return pd.DataFrame(rows), cols_same


def _row_keys(df):
    x = df[MICRO_COLS].copy()
    for c in MICRO_COLS[2:]:
        x[c] = pd.to_numeric(x[c], errors="coerce").round(3)
    return [tuple("" if pd.isna(v) else v for v in r) for r in x.itertuples(index=False)]


def station():
    old = pd.read_csv(PUB / "micro_accuracy_v62.csv", encoding="utf-8-sig")
    new = pd.read_csv(H0 / "micro_accuracy.csv", encoding="utf-8-sig")
    rows = []
    groups = [(u, q) for q in ("station", "partial") for u in REGIONS] + [
        ("ALL", "station"),
        ("ALL", "partial"),
    ]
    for u, q in groups:
        o = old[(old.mq == q) & ((old.reg == u) | (u == "ALL"))]
        n = new[(new.mq == q) & ((new.reg == u) | (u == "ALL"))]
        if o.empty and n.empty:
            continue
        same = sum((collections.Counter(_row_keys(o)) & collections.Counter(_row_keys(n))).values())
        rows.append(
            dict(
                area=u,
                mq=q,
                n_published=len(o),
                n_regenerated=len(n),
                rows_identical=same,
                ape_median_published=round(o.ape.median(), 1),
                ape_median_regenerated=round(n.ape.median(), 1),
                r_median_published=round(o.r.median(), 3),
                r_median_regenerated=round(n.r.median(), 3),
                pk_median_published=round(o.pk.median(), 1),
                pk_median_regenerated=round(n.pk.median(), 1),
            )
        )
    return pd.DataFrame(rows)


def counts():
    kn = json.loads((ROOT / "docs" / "key_numbers.json").read_text(encoding="utf-8"))
    micro_new = pd.read_csv(H0 / "micro_accuracy.csv", encoding="utf-8-sig")
    sc = pd.read_csv(H0 / "station_scores.csv", encoding="utf-8-sig")
    rows = [
        dict(
            item="validation_entries",
            rung="engine id (6,270)",
            published=kn["validation_entries"],
            regenerated=len(micro_new),
        )
    ]
    # The T1 set sync_canonical derives: mq == 'station' in the map's validation file.
    vd = json.loads(
        (ROOT / "output" / "validation" / "val_daily_fy2024.json").read_text(encoding="utf-8")
    )
    t1_pub = {(v["reg"], norm2(v["bid"])) for v in vd.values() if v.get("mq") == "station"}
    t1_new = {
        (a, norm2(k))
        for a, k in sc[sc.mq == "station"][["area", "station_key"]].itertuples(index=False)
    }
    rows.append(
        dict(
            item="T1 keys (mq=station)",
            rung="engine id (6,270)",
            published=len(t1_pub),
            regenerated=len(t1_new),
            note=f"added {len(t1_new - t1_pub)}, removed {len(t1_pub - t1_new)}",
        )
    )
    rows.append(
        dict(
            item="valid_tiers.T1_measured",
            rung="decision layer (5,964)",
            published=kn["valid_tiers"]["T1_measured"],
            regenerated=kn["valid_tiers"]["T1_measured"] if t1_new == t1_pub else None,
            note="derived from the T1 key set; unchanged when that set is unchanged",
        )
    )
    # Annual capture: the chain coverage_reconcile -> registry t2_capture_pct -> key_numbers.
    from dt.validate import coverage_reconcile as cr

    for u in REGIONS:
        rows.append(
            dict(
                item=f"capture_fy2024.{u}",
                rung="engine id (6,270), denominator EGC high+low",
                published=kn["capture_fy2024"]["by_region"][u],
                regenerated=int(cr.out["areas"][u]["capture_pct"]),
            )
        )
    return pd.DataFrame(rows)


def main():
    for f in (
        "monthly_blind.csv",
        "micro_accuracy.csv",
        "station_scores.csv",
        "examiner_harmonized_fy2024.csv",
    ):
        if not (H0 / f).exists():
            sys.exit(f"[h0] missing {f}: run h0_rescore.py and examiner_harmonize.py --out first")
    mb = monthly()
    hz, cols_same = harmonized()
    stn = station()
    cnt = counts()
    mb.to_csv(H0 / "diff_monthly_blind.csv", index=False, encoding="utf-8-sig")
    hz.to_csv(H0 / "diff_harmonized.csv", index=False, encoding="utf-8-sig")
    stn.to_csv(H0 / "diff_station.csv", index=False, encoding="utf-8-sig")
    cnt.to_csv(H0 / "diff_counts.csv", index=False, encoding="utf-8-sig")
    pd.set_option("display.width", 200)
    print("== monthly blind CV (registry vs re-score) ==")
    print(mb[mb.metric == "month_cv"].to_string(index=False))
    print(f"\n== harmonised caliber ==  (column layout identical: {cols_same})")
    print(hz[hz.metric.isin(["cv_harm11", "cv_raw12"])].to_string(index=False))
    print("\n== station level (micro_accuracy_v62 vs re-score) ==")
    print(stn.to_string(index=False))
    print("\n== counts ==")
    print(cnt.to_string(index=False))


if __name__ == "__main__":
    main()
