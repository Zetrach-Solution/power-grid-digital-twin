#!/usr/bin/env python3
"""Factorised PV generation: area series x station share (decision 0013, 0019; IWA-154 step b1).

Pure functions on pandas frames: no database. They are the independent reference the SQL of migrate_033 is proved
against on the throwaway, the same arrangement as `rollup.py` for migrate_031.

What is factorised, and the one caveat that goes with every number
------------------------------------------------------------------
The owner's integrated pv1 method gives, per utility area, an hourly series `totalgen_lowhi_mw` (low- and
high-voltage PV output, fitted to OCCTO figures), and a station table whose `dc_lowhi_mw` shares the area's DC
capacity among its stations. The owner's allocation already assumes **every station in an area has the same hourly
shape**: station output = area output x the station's share of the area's DC. Factorising the series is therefore
not a new assumption; it is the owner's own, written down. It is carried in every stored row as
`shape_assumption = 'area_uniform'`.

Two weight bases, so they can be compared:

- `w_pv1`: the owner's share, `dc_lowhi_mw / sum over the area's stations`.
- `w_grid`: this project's share from the 500 m grid, `pv_total_kw / sum over the area's stations` using
  `grid.substation_pv_area_weighted` (public FIT capacity placed on cells, rolled up by overlap area).

Comparison only. Nothing here feeds an estimate: the owner's monthly k is fitted to OCCTO figures, so the series
and every table holding it are marked evaluation_only in the catalogue (see migrate_033). The headline is how far the two bases
agree on each station's share, and which stations are on one side only.
"""

import numpy as np
import pandas as pd

SHAPE_ASSUMPTION = "area_uniform"


def area_shares(df, area_col, key_cols, value_col):
    """Each row's share of its area's total. An area whose total is zero or missing has no defined share: NaN,
    never 0 and never an equal split (counted by `count_undefined`)."""
    d = df.copy()
    v = pd.to_numeric(d[value_col], errors="coerce")
    tot = v.groupby(d[area_col]).transform("sum")
    d["share"] = np.where(tot > 0, v / tot.where(tot > 0), np.nan)
    d.loc[v.isna(), "share"] = np.nan
    if d.duplicated([area_col] + list(key_cols)).any():
        raise ValueError("duplicate (area, key) rows: a share would be counted twice")
    return d


def cell_weights(cell_cap, area_col="utility_area", cell_col="mesh_code", cap_col="cap_kw"):
    """A cell's share of the PV capacity of the utility area it lies in. `cap_col` is the capacity of the cell
    inside the area (cell value x the area's share of the cell, normalised by the cell's covered share)."""
    return area_shares(cell_cap, area_col, [cell_col], cap_col).rename(columns={"share": "w_cell"})


def station_weights(stations, basis, value_col, area_col="utility", key_col="station_id"):
    """Station shares within the utility area on one basis ('pv1' or 'grid')."""
    if basis not in ("pv1", "grid"):
        raise ValueError(f"basis must be 'pv1' or 'grid', not {basis!r}")
    out = area_shares(stations, area_col, [key_col], value_col)
    out["basis"] = basis
    return out[[area_col, key_col, "share", "basis"]].rename(columns={"share": "w"})


def generation(
    area_series,
    weights,
    area_col="utility",
    ts_col="ts",
    series_col="totalgen_lowhi_mw",
    key_col="station_id",
):
    """Station-hour output = area-hour output x station share. A station with an undefined share gets NaN."""
    m = area_series[[area_col, ts_col, series_col]].merge(
        weights[[area_col, key_col, "w"]], on=area_col
    )
    m["mw"] = m[series_col] * m["w"]
    return m[[area_col, key_col, ts_col, "mw"]]


def conservation(area_series, gen, area_col="utility", ts_col="ts", series_col="totalgen_lowhi_mw"):
    """Per area-hour: the area series minus the sum of the station outputs. Zero where the shares cover the area."""
    s = gen.groupby([area_col, ts_col])["mw"].sum(min_count=1).rename("sum_mw").reset_index()
    m = area_series.merge(s, on=[area_col, ts_col], how="left")
    m["gap_mw"] = m[series_col] - m["sum_mw"]
    return m[[area_col, ts_col, "gap_mw"]]


def compare_shares(w_grid, w_pv1, area_col="utility", key_col="station_id"):
    """Station shares on the two bases, the stations on one side only, and the area-level agreement.

    Returns (per_station, per_area):
      per_station: outer join, with `side` in {'both', 'grid_only', 'pv1_only'}.
      per_area: stations on each side, the weight mass that is unmatched on each side, the total-variation
        distance between the two share vectors renormalised on the matched stations (0 = identical, 1 = disjoint),
        and the Pearson correlation of the matched shares. Reported, not bounded: the comparison is the finding.
    """
    g = w_grid[[area_col, key_col, "w"]].rename(columns={"w": "w_grid"})
    p = w_pv1[[area_col, key_col, "w"]].rename(columns={"w": "w_pv1"})
    m = g.merge(p, on=[area_col, key_col], how="outer", indicator=True)
    m["side"] = (
        m["_merge"]
        .map({"both": "both", "left_only": "grid_only", "right_only": "pv1_only"})
        .astype(str)
    )
    m = m.drop(columns="_merge")
    rows = []
    for a, d in m.groupby(area_col, sort=True):
        b = d[d.side == "both"]
        gs, ps = b.w_grid.sum(), b.w_pv1.sum()
        if len(b) and gs > 0 and ps > 0:
            tv = 0.5 * float((b.w_grid / gs - b.w_pv1 / ps).abs().sum())
            corr = (
                float(np.corrcoef(b.w_grid, b.w_pv1)[0, 1])
                if len(b) > 1 and b.w_grid.std() > 0 and b.w_pv1.std() > 0
                else np.nan
            )
        else:
            tv, corr = np.nan, np.nan
        rows.append(
            {
                area_col: a,
                "n_both": int(len(b)),
                "n_grid_only": int((d.side == "grid_only").sum()),
                "n_pv1_only": int((d.side == "pv1_only").sum()),
                "grid_mass_unmatched": float(d.loc[d.side == "grid_only", "w_grid"].sum()),
                "pv1_mass_unmatched": float(d.loc[d.side == "pv1_only", "w_pv1"].sum()),
                "tv_distance": tv,
                "pearson": corr,
            }
        )
    return m, pd.DataFrame(rows)


def count_undefined(df, col="w"):
    """Rows whose share is undefined (NaN): reported next to every result that used the shares."""
    return int(df[col].isna().sum())
