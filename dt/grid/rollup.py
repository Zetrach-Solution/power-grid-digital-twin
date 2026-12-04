#!/usr/bin/env python3
"""Areal weighting of a grid variable onto the 500 m grid and onto a boundary (decision 0019 phase 1, IWA-154).

Pure functions on pandas frames: no database, no geometry. The geometry has already been done, once, by
`grid.crosswalk_*` (migrate_027: the area of the overlap between each 500 m cell and each boundary). What is
here is the arithmetic on top of it, so it can be tested on small synthetic frames, and so the SQL that will
do the same on the whole country (a later migration) has an independent reference to be proved against.

Two steps, each a standard piece of **areal interpolation** (the same operation as `tobler`'s
`area_interpolate`, or PostGIS `ST_Intersection` area weights):

1. `split_equal`: a value recorded on a 1 km mesh is divided equally among that mesh's 500 m children that
   exist in the registry. JIS codes are hierarchical (the 9-digit half-mesh code is its 8-digit parent plus
   a final digit 1 to 4), so the parent of a cell is read off its code, with no geometry. **The assumption,
   named: the variable is homogeneous inside the 1 km mesh.** A better split (dasymetric: by a 500 m
   ancillary variable) replaces `split_equal`, nothing else; it waits for 500 m ancillary data.
2. `rollup`: a cell value is distributed over the boundaries that cover the cell in proportion to the
   overlap. Two weightings are computed, because the difference is a finding, not a setting:
   - **normalised** (the one used): overlap divided by the cell's total covered area, so the shares of a
     cell sum to 1 and **the cell's value is conserved**. It assumes the value lies inside the covered
     part of a border cell.
   - **raw**: overlap divided by the cell's own area. A border cell only partly covered by service areas
     loses the uncovered share. Never used for a result; computed as a diagnostic so the loss stays
     visible (CLAUDE.md discipline 5: a derived quantity is computed and recorded, never configured).

And the check that a roll-up through the crosswalk can be trusted against an older allocation that gave
each 1 km mesh to one boundary: `straddling` (which meshes the crosswalk splits between boundaries) and
`decompose_movement` (how much of the value went to a different boundary than before, by class of mesh).
Nothing here chooses a threshold: it computes and returns the numbers.
"""

import re

import numpy as np
import pandas as pd

_CELL = re.compile(r"^[0-9]{9}$")
_PARENT = re.compile(r"^[0-9]{8}$")


def parent_of(mesh_code):
    """The 1 km (8-digit) parent of a 500 m (9-digit) JIS half-mesh code. ValueError for anything else."""
    if not isinstance(mesh_code, str) or not _CELL.match(mesh_code):
        raise ValueError(f"not a 9-digit JIS half-mesh code: {mesh_code!r}")
    return mesh_code[:8]


def children_of(parent):
    """The four 500 m children of a 1 km mesh: the parent code with 1 (SW), 2 (SE), 3 (NW), 4 (NE) appended."""
    if not isinstance(parent, str) or not _PARENT.match(parent):
        raise ValueError(f"not an 8-digit JIS 1 km mesh code: {parent!r}")
    return [parent + d for d in "1234"]


def _values(frame, columns):
    """The value columns as float, with a missing value counted as zero (and how many were missing)."""
    out = frame[list(columns)].astype(float)
    missing = {c: int(out[c].isna().sum()) for c in columns}
    return out.fillna(0.0), missing


def split_equal(parents, cells, columns, parent_col="mesh_1km"):
    """Divide each 1 km mesh's values equally among its children present in `cells`.

    `parents`: a frame with `parent_col` (8-digit code, one row per mesh) and the value `columns`.
    `cells`: the registry's 9-digit codes. Returns `(cell_values, report)`:
    - `cell_values`: a frame `mesh_code` + `columns`, one row per child of a mesh in `parents`;
    - `report`: what went in, what came out, and what could not be placed. A mesh with no child in the
      registry cannot be split: its value is **reported as lost**, never dropped silently."""
    codes = pd.Series(list(cells), dtype=str)
    bad = codes[~codes.str.fullmatch(r"[0-9]{9}")]
    if len(bad):
        raise ValueError(f"not 9-digit codes in the registry: {bad.head(3).tolist()}")
    if parents[parent_col].duplicated().any():
        raise ValueError(f"{parent_col} is not unique: a mesh would be counted twice")
    kids = pd.DataFrame({"mesh_code": codes.drop_duplicates()})
    kids[parent_col] = kids["mesh_code"].str[:8]
    n_kids = kids.groupby(parent_col).size().rename("n_kids")
    vals, missing = _values(parents, columns)
    vals[parent_col] = parents[parent_col].to_numpy()
    merged = vals.merge(n_kids, left_on=parent_col, right_index=True, how="left")
    orphan = merged["n_kids"].isna()
    lost = {c: float(merged.loc[orphan, c].sum()) for c in columns}
    placed = merged.loc[~orphan]
    out = kids.merge(placed, on=parent_col, how="inner")
    for c in columns:
        out[c] = out[c] / out["n_kids"]
    cell_values = out[["mesh_code", *columns]].reset_index(drop=True)
    total_in = {c: float(vals[c].sum()) for c in columns}
    total_out = {c: float(cell_values[c].sum()) for c in columns}
    report = {
        "parents": int(len(parents)),
        "parents_without_children": int(orphan.sum()),
        "cells": int(len(cell_values)),
        "missing_values_read_as_zero": missing,
        "total_in": total_in,
        "total_out": total_out,
        "lost": lost,
        "children_per_parent": {
            int(k): int(v)
            for k, v in placed["n_kids"].astype(int).value_counts().sort_index().items()
        },
    }
    return cell_values, report


def rollup(cell_values, crosswalk, cell_areas, keys, columns):
    """Distribute cell values over the boundaries that cover each cell, by overlap area.

    `cell_values`: frame `mesh_code` + `columns`. `crosswalk`: frame `mesh_code`, the `keys` columns and
    `overlap_area_m2`. `cell_areas`: a Series `mesh_code` -> `area_m2`. Returns `(normalised, raw, report)`:
    two frames of `keys` + `columns` (the normalised one is the result; the raw one is the diagnostic) and
    the report: totals in, out (both ways), the value of cells no boundary covers (`uncovered`), and the
    border loss of the raw weighting (computed from the data, not configured)."""
    keys, columns = list(keys), list(columns)
    cw = crosswalk[["mesh_code", *keys, "overlap_area_m2"]].copy()
    if (cw["overlap_area_m2"] <= 0).any():
        raise ValueError("the crosswalk has a non-positive overlap")
    cw["covered"] = cw.groupby("mesh_code")["overlap_area_m2"].transform("sum")
    cw["area"] = cw["mesh_code"].map(cell_areas)
    if cw["area"].isna().any():
        raise ValueError(
            "a crosswalk cell has no area in cell_areas: "
            f"{cw.loc[cw['area'].isna(), 'mesh_code'].head(3).tolist()}"
        )
    cw["w_norm"] = cw["overlap_area_m2"] / cw["covered"]
    cw["w_raw"] = cw["overlap_area_m2"] / cw["area"]
    vals, _ = _values(cell_values, columns)
    vals["mesh_code"] = cell_values["mesh_code"].to_numpy()
    if vals["mesh_code"].duplicated().any():
        raise ValueError("a cell appears twice in cell_values")
    joined = cw.merge(vals, on="mesh_code", how="inner")
    norm, raw = joined[keys].copy(), joined[keys].copy()
    for c in columns:
        norm[c] = joined[c] * joined["w_norm"]
        raw[c] = joined[c] * joined["w_raw"]
    normalised = norm.groupby(keys, as_index=False)[columns].sum()
    raw_out = raw.groupby(keys, as_index=False)[columns].sum()
    covered_cells = set(cw["mesh_code"])
    uncovered_mask = ~vals["mesh_code"].isin(covered_cells)
    total_in = {c: float(vals[c].sum()) for c in columns}
    uncovered = {c: float(vals.loc[uncovered_mask, c].sum()) for c in columns}
    norm_total = {c: float(normalised[c].sum()) for c in columns}
    raw_total = {c: float(raw_out[c].sum()) for c in columns}
    border_loss = {
        c: {
            "value": total_in[c] - uncovered[c] - raw_total[c],
            "share_of_total": (
                0.0
                if total_in[c] == 0
                else (total_in[c] - uncovered[c] - raw_total[c]) / total_in[c]
            ),
        }
        for c in columns
    }
    report = {
        "total_in": total_in,
        "uncovered": uncovered,
        "normalised_total": norm_total,
        "raw_total": raw_total,
        "border_loss": border_loss,
        "cells_in": int(len(vals)),
        "cells_uncovered": int(uncovered_mask.sum()),
        "max_cell_cover_share": float((cw["covered"] / cw["area"]).max()) if len(cw) else 0.0,
    }
    return normalised, raw_out, report


def main_keys(crosswalk, keys, parent_col="parent"):
    """For each 500 m cell, the boundary with the largest overlap (ties: the smallest key, so the answer is
    deterministic), and for each 1 km parent, how many distinct main boundaries its cells have.
    Returns `(per_cell, per_parent)`; a parent with `n_main > 1` is **straddling**: the crosswalk splits it."""
    keys = list(keys)
    cw = crosswalk[["mesh_code", *keys, "overlap_area_m2"]].copy()
    cw = cw.sort_values(
        ["mesh_code", "overlap_area_m2", *keys], ascending=[True, False] + [True] * len(keys)
    )
    per_cell = cw.drop_duplicates("mesh_code")[["mesh_code", *keys]].copy()
    per_cell[parent_col] = per_cell["mesh_code"].str[:8]
    per_cell["_key"] = list(zip(*[per_cell[k] for k in keys], strict=True))
    per_parent = per_cell.groupby(parent_col)["_key"].nunique().rename("n_main").reset_index()
    return per_cell.drop(columns="_key"), per_parent


def decompose_movement(
    parent_values, old_alloc, new_shares, per_parent, keys, columns, parent_col="mesh_1km"
):
    """How much of each 1 km mesh's value the grid roll-up put on a different boundary than `old_alloc` did.

    `parent_values`: frame `parent_col` + `columns`. `old_alloc`: frame `parent_col` + `keys` (the older
    one-mesh-one-boundary allocation). `new_shares`: frame `parent_col`, `keys` and `share` (the fraction of
    the mesh's value each boundary receives under the normalised roll-up; the shares of a mesh sum to 1).
    `per_parent`: from `main_keys` (its `parent` column and `n_main`). For every mesh, the moved value is
    `value - value * share_on_the_boundary_the_old_allocation_chose`. Returns a frame with one row per class
    (`straddling`, `not straddling`, `not in the old allocation`): meshes, value, moved value for each
    column. The classes sum to the whole, so the movement is accounted for, not just measured."""
    keys, columns = list(keys), list(columns)
    vals, _ = _values(parent_values, columns)
    vals[parent_col] = parent_values[parent_col].to_numpy()
    if old_alloc[parent_col].duplicated().any():
        raise ValueError(
            f"{parent_col} is not unique in old_alloc: which row counts would depend on row order"
        )
    old = old_alloc[[parent_col, *keys]]
    stay = new_shares.merge(old, on=[parent_col, *keys], how="inner")[[parent_col, "share"]]
    stay = (
        stay.groupby(parent_col, as_index=False)["share"]
        .sum()
        .rename(columns={"share": "stay_share"})
    )
    m = vals.merge(old[[parent_col]].assign(_old=True), on=parent_col, how="left").merge(
        stay, on=parent_col, how="left"
    )
    m["stay_share"] = m["stay_share"].fillna(0.0)
    straddle = per_parent[["parent", "n_main"]].rename(columns={"parent": parent_col})
    m = m.merge(straddle, on=parent_col, how="left")
    m["class"] = np.where(
        m["_old"].isna(),
        "not in the old allocation",
        np.where(m["n_main"].fillna(1) > 1, "straddling", "not straddling"),
    )
    rows = []
    for cls, g in m.groupby("class"):
        row = {"class": cls, "meshes": int(len(g))}
        for c in columns:
            row[f"{c}_value"] = float(g[c].sum())
            row[f"{c}_moved"] = float((g[c] * (1.0 - g["stay_share"])).sum())
        rows.append(row)
    return pd.DataFrame(rows)


def shares_by_parent(per_cell_share_frame, parent_col="mesh_1km"):
    """Fold per-cell shares (`mesh_code`, `keys`, `share`: each cell's normalised weights) into per-parent shares,
    averaging over the parent's cells present (the equal split gives each present child the same value).
    Returns `parent_col`, `keys`, `share`."""
    f = per_cell_share_frame.copy()
    f[parent_col] = f["mesh_code"].str[:8]
    keys = [c for c in f.columns if c not in ("mesh_code", "share", parent_col)]
    n_cells = f.groupby(parent_col)["mesh_code"].nunique().rename("n_cells")
    s = (
        f.groupby([parent_col, *keys], as_index=False)["share"]
        .sum()
        .merge(n_cells, left_on=parent_col, right_index=True)
    )
    s["share"] = s["share"] / s["n_cells"]
    return s[[parent_col, *keys, "share"]]
