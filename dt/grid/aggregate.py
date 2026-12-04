#!/usr/bin/env python3
"""Grid features on the 500 m cell: nested sums where the source is finer, and an honest label where it is not
(decision 0019 phase 1, grid step 2, IWA-154).

Pure functions on pandas frames, like `dt/grid/rollup.py`: no database, no files. The census, dwelling and
land-use tables were each built by aggregating a FINER public source up to 1 km (dwellings from 250 m,
land use from 100 m). JIS meshes nest, so a 500 m cell is the exact sum of the finer cells inside it: going
to 500 m from the source is a sum, not an estimate, and needs no homogeneity assumption. For a variable whose
source is itself 1 km (climate normals, the economic census) the only way to a 500 m value is to split or
copy the 1 km value, and that is not an observation, so every derived row says which it is.

Two standard distinctions (areal interpolation, as in `tobler`'s extensive and intensive variables):

- **extensive**: a count or an area that adds up (population, households, dwellings, built-up 100 m cells).
  A finer source is summed; a 1 km source is divided equally among the 500 m children.
- **intensive**: a value that does not add up (a mean temperature, an irradiation, a rate). A finer source is
  averaged with a stated weight; a 1 km source is COPIED to each child, never divided.

Every output row carries two labels, and a contract checks both are present:

- `native_resolution`: the resolution of the data the value came from, `100m`, `250m`, `500m` or `1km`.
  Anything but a source at or below 500 m is not an observation at 500 m.
- `derivation`: `nested_sum` (extensive from a finer source), `nested_mean` (intensive from a finer source),
  `equal_split` (extensive from 1 km), `replicated` (intensive from 1 km) or `undefined_zero_weight` (a weighted
  mean whose valued rows all have zero weight: the value is NaN, never quietly replaced by the plain mean;
  `count_undefined` counts such rows, so a contract can fail above a stated bound).

Codes. A 500 m cell is a 9-digit JIS code: the 8-digit 1 km mesh plus a digit 1..4 (1 south-west, 2 south-east,
3 north-west, 4 north-east; `dt/grid/jis_mesh.py`). Two finer grids appear in the sources, and both are 10 digits
so the scheme must be named, never guessed from the length:

- `quarter` (250 m): the 9-digit half-mesh code plus a digit 1..4 in the same order. Its 500 m parent is the
  first 9 digits.
- `tenth` (100 m): the 8-digit 1 km code plus two digits, the row then the column, each 0..9, row counted from
  the south and column from the west. The 500 m cell covers rows 0-4 or 5-9 and columns 0-4 or 5-9, so the
  parent digit is 1 + 2 * (row >= 5) + (column >= 5). That row-then-column order is the standard's; the real
  land-use files must be checked against it by cell geometry before this is used on them. A re-sum to 1 km
  cannot do that (a swap leaves every 1 km total unchanged); the builder's --check compares each source cell's
  geometry with its code.
"""

import re

import numpy as np
import pandas as pd

from dt.grid import jis_mesh

SCHEMES = ("half", "quarter", "tenth")
_LENGTH = {"half": 9, "quarter": 10, "tenth": 10}
_NATIVE = {"half": "500m", "quarter": "250m", "tenth": "100m"}
_CODE = re.compile(r"^[0-9]+$")


def native_resolution(scheme):
    """The label for values summed from a source in this scheme: `500m`, `250m` or `100m`."""
    if scheme not in _NATIVE:
        raise ValueError(f"unknown scheme {scheme!r}; one of {SCHEMES}")
    return _NATIVE[scheme]


def half_code(code, scheme):
    """The 9-digit 500 m code containing this finer cell. ValueError for a code that is not valid in the scheme."""
    if scheme not in _LENGTH:
        raise ValueError(f"unknown scheme {scheme!r}; one of {SCHEMES}")
    if not isinstance(code, str) or not _CODE.match(code) or len(code) != _LENGTH[scheme]:
        raise ValueError(f"not a {_LENGTH[scheme]}-digit {scheme} code: {code!r}")
    if scheme == "half":
        if code[8] not in "1234":
            raise ValueError(f"a half-mesh code ends in 1..4: {code!r}")
        return code
    if scheme == "quarter":
        if code[8] not in "1234" or code[9] not in "1234":
            raise ValueError(f"a quarter-mesh code has two final digits in 1..4: {code!r}")
        return code[:9]
    row, col = int(code[8]), int(code[9])
    return code[:8] + str(1 + 2 * (row >= 5) + (col >= 5))


def _weighted_mean(values, weights, key):
    """Weighted mean per group over the rows that HAVE a value: a row without one carries no weight.

    Dividing by the weights of missing values too understated the mean ([10, NaN] with weights [1, 1] gave 5.0,
    not 10.0). Returns `(mean, weight_sum)`; the mean is NaN where no row has both a value and a positive weight."""
    w = weights.fillna(0.0).where(values.notna(), 0.0)
    num = (values * w).groupby(key).sum(min_count=1)
    den = w.groupby(key).sum()
    return num / den.where(den > 0), den


def _halves(codes, scheme):
    return pd.Series(
        [half_code(c, scheme) for c in codes], index=getattr(codes, "index", None), dtype=str
    )


def fold_nested(frame, code_col, scheme, extensive=(), intensive=(), weight_col=None):
    """Aggregate a finer grid to 500 m cells.

    `extensive` columns are summed. `intensive` columns are averaged, weighted by `weight_col` when given. A
    cell with no value in a column has NaN there, never zero. When a weight is given and the cell's valued rows
    all have zero weight, the mean is undefined: the value is NaN and the row's `derivation` is
    `undefined_zero_weight`. It is not replaced by the plain mean, which would be a different quantity under the
    same label. Returns a frame `mesh_code`, the columns, `n_source_cells`, `native_resolution` and
    `derivation` (`nested_sum` when only extensive columns, `nested_mean` when only intensive; both kinds in one
    call are refused, because one label cannot describe both)."""
    extensive, intensive = list(extensive), list(intensive)
    if extensive and intensive:
        raise ValueError(
            "fold extensive and intensive columns in separate calls: one derivation label per row"
        )
    if not (extensive or intensive):
        raise ValueError("no column to fold")
    f = frame.copy()
    if f[code_col].duplicated().any():
        raise ValueError(f"{code_col} is not unique: a finer cell would be counted twice")
    f["mesh_code"] = _halves(f[code_col], scheme).to_numpy()
    g = f.groupby("mesh_code")
    out = g.size().rename("n_source_cells").to_frame()
    for c in extensive:
        out[c] = g[c].sum(min_count=1)
    undefined = pd.Series(False, index=out.index)
    for c in intensive:
        if weight_col is None:
            out[c] = g[c].mean()
        else:
            out[c], _ = _weighted_mean(f[c], f[weight_col], f["mesh_code"])
            undefined |= out[c].isna() & (
                g[c].count() > 0
            )  # valued rows exist, but none has weight
    out = out.reset_index(drop=False)
    undefined = undefined.reset_index(drop=True)
    out["native_resolution"] = native_resolution(scheme)
    out["derivation"] = "nested_sum" if extensive else "nested_mean"
    out.loc[undefined, "derivation"] = "undefined_zero_weight"
    return out[
        ["mesh_code", *extensive, *intensive, "n_source_cells", "native_resolution", "derivation"]
    ]


def count_undefined(frame):
    """How many rows have an undefined weighted mean (`derivation` = `undefined_zero_weight`)."""
    return int((frame["derivation"] == "undefined_zero_weight").sum())


def from_1km(frame, mesh_col, cells, extensive=(), intensive=()):
    """A 1 km source on the 500 m cells: extensive divided equally among the registry children, intensive copied.

    `cells` are the registry's 9-digit codes. A 1 km mesh with no child in `cells` is returned in the
    second value, never dropped silently. The output says `native_resolution` = `1km` and
    `derivation` = `equal_split` or `replicated` on every row. Returns `(frame, parents_without_children)`."""
    extensive, intensive = list(extensive), list(intensive)
    if extensive and intensive:
        raise ValueError("split extensive and replicate intensive columns in separate calls")
    if not (extensive or intensive):
        raise ValueError("no column to place")
    if frame[mesh_col].duplicated().any():
        raise ValueError(f"{mesh_col} is not unique: a mesh would be counted twice")
    if not frame[mesh_col].map(lambda v: isinstance(v, str)).all():
        raise ValueError(
            f"{mesh_col} must hold text codes: an integer code matches no 9-digit cell (and would lose a leading zero)"
        )
    codes = pd.Series(list(cells), dtype=str).drop_duplicates()
    if not codes.str.fullmatch(r"[0-9]{8}[1-4]").all():
        raise ValueError("cells must be 9-digit half-mesh codes")
    kids = pd.DataFrame({"mesh_code": codes, mesh_col: codes.str[:8]})
    n = kids.groupby(mesh_col).size().rename("n_kids")
    joined = frame.merge(n, left_on=mesh_col, right_index=True, how="left")
    orphans = sorted(joined.loc[joined["n_kids"].isna(), mesh_col].astype(str))
    placed = joined.loc[joined["n_kids"].notna()]
    out = kids.merge(placed, on=mesh_col, how="inner")
    if extensive:
        for c in extensive:
            out[c] = out[c] / out["n_kids"]
        out["derivation"] = "equal_split"
    else:
        out["derivation"] = "replicated"
    out["native_resolution"] = "1km"
    cols = extensive or intensive
    return out[["mesh_code", *cols, "native_resolution", "derivation"]].reset_index(
        drop=True
    ), orphans


def resum_to_1km(frame, extensive=(), intensive=(), weight_col=None):
    """The 500 m frame folded back to its 1 km parents (the first 8 digits), for the faithfulness check.

    Extensive columns are summed; intensive ones are averaged (weighted when `weight_col` is given). For a
    frame built by `fold_nested` from a finer source, this equals the 1 km table the same source produced: that
    equality is the proof that the 1 km TOTALS are the source's own. It is NOT a proof of placement: a swapped
    row and column moves value between the south-east and north-west cells of the same mesh and leaves every 1 km
    total unchanged. Placement is checked against the source files' own cell geometry (the builder's --check)."""
    f = frame.copy()
    f["mesh_1km"] = f["mesh_code"].str[:8]
    g = f.groupby("mesh_1km")
    out = pd.DataFrame(index=g.size().index)
    for c in extensive:
        out[c] = g[c].sum(min_count=1)
    for c in intensive:
        if weight_col is None:
            out[c] = g[c].mean()
        else:
            out[c], _ = _weighted_mean(f[c], f[weight_col], f["mesh_1km"])
    return out.reset_index()


def ratio_summary(rebuilt, stored, key, columns):
    """What a failing comparison looks like in ratio: stored / rebuilt over the values that differ.

    Returns `{pairs, min, median, max, exactly_median}` (None when nothing differs or no rebuilt value is positive).
    A table that is exactly twice its source shows min = median = max = 2.0, a different defect from a scatter of
    small disagreements, and the report says which."""
    m = rebuilt[[key, *columns]].merge(stored[[key, *columns]], on=key, suffixes=("_new", "_old"))
    ratios = []
    for c in columns:
        a, b = m[f"{c}_new"].astype(float), m[f"{c}_old"].astype(float)
        keep = (a > 0) & b.notna() & ((a - b).abs() > 0)
        ratios += list((b[keep] / a[keep]).to_numpy())
    if not ratios:
        return None
    r = np.asarray(ratios)
    med = float(np.median(r))
    return {
        "pairs": int(len(r)),
        "min": float(r.min()),
        "median": med,
        "max": float(r.max()),
        "exactly_median": int((np.abs(r - med) < 1e-12).sum()),
    }


def compare(rebuilt, stored, key, columns, rel_tol=0.0, abs_tol=0.0):
    """Key-by-key comparison of two frames: `(only_in_rebuilt, only_in_stored, differing)`.

    A missing value on both sides is equal. Counts are expected to match exactly (the default tolerance is
    zero); a mean may need a tolerance for float summation order, and the caller states it."""
    m = rebuilt[[key, *columns]].merge(
        stored[[key, *columns]], on=key, how="outer", suffixes=("_new", "_old"), indicator=True
    )
    only_new = sorted(m.loc[m["_merge"] == "left_only", key].astype(str))
    only_old = sorted(m.loc[m["_merge"] == "right_only", key].astype(str))
    both = m[m["_merge"] == "both"]
    differing = []
    for c in columns:
        a, b = both[f"{c}_new"].astype(float), both[f"{c}_old"].astype(float)
        same = (a.isna() & b.isna()) | (
            (a - b).abs() <= np.maximum(abs_tol, rel_tol * np.maximum(a.abs(), b.abs()))
        )
        differing += [
            (str(k), c, x, y)
            for k, x, y in zip(both.loc[~same, key], a[~same], b[~same], strict=False)
        ]
    return only_new, only_old, differing


def tenth_cell_center(code):
    """(lat, lon) of the centre of a 100 m cell, from its 10-digit code, by the row-then-column order.

    The 1 km mesh is divided 10 by 10; the row (digit 9) counts from the south and the column (digit 10) from the
    west. The expected centre is what the cell's own geometry must agree with."""
    if not isinstance(code, str) or not re.fullmatch(r"[0-9]{10}", code):
        raise ValueError(f"not a 10-digit 100 m code: {code!r}")
    lat_min, lat_max, lon_min, lon_max = jis_mesh.mesh_bounds(code[:8])
    row, col = int(code[8]), int(code[9])
    return (
        lat_min + (row + 0.5) * (lat_max - lat_min) / 10,
        lon_min + (col + 0.5) * (lon_max - lon_min) / 10,
    )


def check_tenth_geometry(codes, lats, lons, tolerance=0.25):
    """Do 100 m cells' own geometry agree with their codes? A hard test of the row-then-column order.

    `lats` and `lons` are the centroids of each cell's polygon, in degrees. A cell agrees when its centroid is
    within `tolerance` of a cell size (3" of latitude, 4.5" of longitude) of the centre its code implies.
    Returns `{checked, mismatched, swapped_would_agree, examples}`: `swapped_would_agree` counts the mismatches
    that WOULD agree if row and column were the other way round, which is the failure a re-sum to 1 km cannot
    see. Any mismatch means the order assumed in `half_code` is wrong for these files, and nothing built from
    them may be used."""
    codes = list(codes)
    lats, lons = np.asarray(lats, dtype=float), np.asarray(lons, dtype=float)
    if not (len(codes) == len(lats) == len(lons)):
        raise ValueError("codes, lats and lons must have the same length")
    mismatched, swapped, examples = 0, 0, []
    for code, lat, lon in zip(codes, lats, lons, strict=False):
        elat, elon = tenth_cell_center(code)
        lat_min, lat_max, lon_min, lon_max = jis_mesh.mesh_bounds(code[:8])
        dlat, dlon = (lat_max - lat_min) / 10, (lon_max - lon_min) / 10
        if abs(lat - elat) <= tolerance * dlat and abs(lon - elon) <= tolerance * dlon:
            continue
        mismatched += 1
        slat = lat_min + (int(code[9]) + 0.5) * dlat
        slon = lon_min + (int(code[8]) + 0.5) * dlon
        if abs(lat - slat) <= tolerance * dlat and abs(lon - slon) <= tolerance * dlon:
            swapped += 1
        if len(examples) < 5:
            examples.append((code, float(lat), float(lon), float(elat), float(elon)))
    return {
        "checked": len(codes),
        "mismatched": mismatched,
        "swapped_would_agree": swapped,
        "examples": examples,
    }
