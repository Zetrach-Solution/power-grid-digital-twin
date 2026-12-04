"""Allocate each 1 km mesh to a distribution substation of its own utility area, within reach (Zetrach-Solution/power-grid-dt-history#1240).

The rule, the same in all ten areas (the Validator's ruling of 2026-11-10, PGDT_state/validator/ruling_island_allocation_2026-11-10.md):

* Area. A mesh may go only to a station of a utility that serves the mesh's prefecture. Who serves which prefecture is read from
  served_prefectures.csv beside this file. It holds one row per (prefecture, utility) and cites each utility's wheeling terms in force
  from 2026-11-01. The data engineer compiled it on 2026-11-10; its README is PGDT_state/data_engineer/served_area_2026-11-10/README.md.
  A prefecture named by more than one utility, even as "a part", gives a set; inside a set the nearest station wins. That is the
  project's own border between two utilities (GLOSSARY, "utility-area border"). No public line exists to check it against, and C42
  says so in its message. A mesh's prefecture is that of the municipality covering most of its area (grid.crosswalk_municipality,
  ties to the lower code).
* Reach. A station reaches only the meshes connected to its own mesh through land meshes of canonical.mesh_grid, as 8-neighbours.
  There is no distance in the rule; its only scale is the mesh. Canals and reclaimed land join their city. An island separated by at
  least one whole sea mesh is on its own. Two other criteria were measured and refused before any score was looked at
  (PGDT_state/estimation_scientist/proposal_area_allocation_2026-11-10.md):
    - the same part of canonical.japan_land, because canals split cities;
    - "within the area's largest on-land distance", because the outcome is decided by one empty mountain mesh: in four areas an
      inhabited island sits within 40 m of it.
* Inside the eligible stations, the nearest by planar distance in degrees from the mesh's centre wins. That is today's builder's
  ranking (`geom <-> ST_Centroid(mesh)`), with ties broken by (utility, station_id) in codepoint order.
* A mesh with no eligible station is unallocated. It is not dropped: it goes to the residual table with a reason, so that per
  prefecture allocated + unallocated = every mesh of the grid, and the census totals follow.

Pure functions only. The builders (build_mesh_allocation_v2.py, p4_hokuriku_repair.py) read the database and call these, and C42
(governance/check_contracts.py) calls check() and self_test().
"""

import csv
import hashlib
import pathlib

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

UTILITIES = (
    "HOKKAIDO",
    "TOHOKU",
    "TEPCO",
    "CHUBU",
    "HOKURIKU",
    "KANSAI",
    "CHUGOKU",
    "SHIKOKU",
    "KYUSHU",
    "OKINAWA",
)
SERVED_FILE = pathlib.Path(__file__).resolve().with_name("served_prefectures.csv")
SERVED_SHA256 = "8a1a3755874e27287795c610bc0642bbd5db5f408046309791e5f091879961ff"  # the file as delivered (CRLF) and accepted by the Validator (2026-11-10,
# Addendum 6), hashed on CRLF line endings so an LF checkout reads the same
# What the label is, row by row (Addendum 6). It is never called "sourced" as a whole.
SERVED_STATUS_COUNTS = {"sourced": 18, "exempt": 15, "inferred": 22}
SPLIT_PREFECTURES = 7  # Fukui, Gifu, Shizuoka, Mie, Hyogo, Kagawa, Ehime: only the exempt prefectures have more than one utility
LABEL_STATEMENT = "33 of 55 rows of the served-prefecture label come from the utilities' own terms, 22 by elimination"
REASON_NO_PREFECTURE = "no municipality covers the mesh"
REASON_NOT_CONNECTED = "no station of its area connected through the land grid"
REASONS = (
    REASON_NO_PREFECTURE,
    REASON_NOT_CONNECTED,
)  # a closed list: a new reason is a change to this module and to C42
TIE_DEPTH = 8  # how many nearest stations are compared for an exact tie; more tied than this stops the build


def served_label(path=SERVED_FILE, sha256=SERVED_SHA256):
    """({prefecture code: frozenset of utilities}, {status: rows}) from the served-prefecture file.

    Refuses a file that is not the pinned one, a prefecture with no utility, an unknown utility, status counts other than
    SERVED_STATUS_COUNTS, a split prefecture that is not exempt, or a split count other than SPLIT_PREFECTURES. A changed row changes
    the hash and is a class 1 change (Addendum 6)."""
    raw = pathlib.Path(path).read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    got = hashlib.sha256(raw).hexdigest()
    if sha256 is not None and got != sha256:
        raise ValueError(
            f"{path}: sha256 {got}, expected {sha256}; the served-prefecture file changed without its pin"
        )
    served, status, exempt = {}, {}, set()
    for row in csv.DictReader(raw.decode("utf-8").splitlines()):
        if row["utility"] not in UTILITIES:
            raise ValueError(f"{path}: unknown utility {row['utility']!r}")
        served.setdefault(row["pref_code"], set()).add(row["utility"])
        kind = row["status"].split(":")[0].split(" ")[0]
        status[kind] = status.get(kind, 0) + 1
        if kind == "exempt":
            exempt.add(row["pref_code"])
    missing = [f"{p:02d}" for p in range(1, 48) if f"{p:02d}" not in served]
    if missing:
        raise ValueError(f"{path}: no utility for prefectures {missing}")
    if sha256 is not None and status != SERVED_STATUS_COUNTS:
        raise ValueError(f"{path}: row status counts {status}, expected {SERVED_STATUS_COUNTS}")
    split = sorted(p for p, u in served.items() if len(u) > 1)
    if sorted(exempt) != split:
        raise ValueError(
            f"{path}: the split prefectures {split} are not exactly the exempt ones {sorted(exempt)}"
        )
    if sha256 is not None and len(split) != SPLIT_PREFECTURES:
        raise ValueError(
            f"{path}: {len(split)} split prefectures {split}, expected {SPLIT_PREFECTURES}"
        )
    return {p: frozenset(u) for p, u in served.items()}, status


def load_served(path=SERVED_FILE, sha256=SERVED_SHA256):
    """{prefecture code: frozenset of utilities}: served_label() without the counts."""
    return served_label(path, sha256)[0]


def mesh_rowcol(codes):
    """(row, col) of 1 km meshes on one national lattice: row in 1/120 degree of latitude, col in 1/80 degree of longitude."""
    s = pd.Series(list(codes), dtype=str)
    row = (s.str[:2].astype(int) * 8 + s.str[4].astype(int)) * 10 + s.str[6].astype(int)
    col = (s.str[2:4].astype(int) * 8 + s.str[5].astype(int)) * 10 + s.str[7].astype(int)
    return row.to_numpy(), col.to_numpy()


def mesh_from_rowcol(row, col):
    """The 1 km mesh code at a lattice position (the inverse of mesh_rowcol)."""
    return f"{row // 80:02d}{col // 80:02d}{(row % 80) // 10}{(col % 80) // 10}{row % 10}{col % 10}"


def mesh_center(codes):
    """(lat, lon) of each mesh's centre, the centroid of its square."""
    row, col = mesh_rowcol(codes)
    return (row + 0.5) / 120.0, (col + 0.5) / 80.0 + 100.0


def mesh_of_point(lat, lon):
    """The 1 km mesh code (JIS X 0410, 8 digits) containing a point."""
    return mesh_from_rowcol(int(np.floor(lat * 120.0)), int(np.floor((lon - 100.0) * 80.0)))


NEIGHBOURS = {8: ((0, 1), (1, -1), (1, 0), (1, 1)), 4: ((0, 1), (1, 0))}


def components(codes, neighbours=8):
    """{mesh code: component}. A component is a set of meshes joined through neighbours, labelled by its smallest code.

    8 (sides and corners) is the rule. 4 (sides only) is reported beside it, because a strait one to two cells wide is joined or not
    depending on where the cell edges fall (Addendum 5, 1a). Connectivity is a statement about the 1 km grid, not about the network."""
    codes = sorted(set(codes))
    row, col = mesh_rowcol(codes)
    at = {(r, c): i for i, (r, c) in enumerate(zip(row.tolist(), col.tolist(), strict=True))}
    parent = list(range(len(codes)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, (r, c) in enumerate(zip(row.tolist(), col.tolist(), strict=True)):
        for dr, dc in NEIGHBOURS[neighbours]:
            j = at.get((r + dr, c + dc))
            if j is not None:
                a, b = find(i), find(j)
                if a != b:
                    parent[max(a, b)] = min(
                        a, b
                    )  # the smaller index is the smaller code, since codes are sorted
    return {code: codes[find(i)] for i, code in enumerate(codes)}


def station_components(stations, comp):
    """The stations frame with own_mesh and component (None when the station's own mesh is not a land mesh of the grid)."""
    st = stations.copy()
    st["own_mesh"] = [
        mesh_of_point(float(y), float(x)) for y, x in zip(st.lat, st.lon, strict=True)
    ]
    st["component"] = st.own_mesh.map(comp)
    return st


def allocate(meshes, stations, served, comp=None):
    """Allocate meshes to stations by the rule above.

    meshes:   DataFrame with mesh_code and pref (None where no municipality covers the mesh); every land mesh of the grid.
    stations: DataFrame with utility, station_id, lat, lon; every register station that has a point.
    served:   load_served().
    Returns (allocated, unallocated).
    - allocated: mesh_code, utility, station_id.
    - unallocated: mesh_code, pref, utilities, nearest_utility, nearest_station, reason.
    The nearest station of the mesh's own set, wherever it is, is recorded for the reader only. It is never used to allocate.
    """
    m = (
        meshes[["mesh_code", "pref"]]
        .sort_values("mesh_code", kind="mergesort")
        .reset_index(drop=True)
    )
    comp = comp if comp is not None else components(m.mesh_code)
    m["component"] = m.mesh_code.map(comp)
    m["utilities"] = [
        ",".join(sorted(served[p])) if isinstance(p, str) and p in served else "" for p in m.pref
    ]
    lat, lon = mesh_center(m.mesh_code)
    st = (
        station_components(stations, comp)
        .sort_values(["utility", "station_id"], kind="mergesort")
        .reset_index(drop=True)
    )
    out_u = np.full(len(m), None, dtype=object)
    out_s, near_u, near_s = out_u.copy(), out_u.copy(), out_u.copy()

    def nearest(cand, idx):
        """For meshes idx, the position in cand of the nearest station by planar degrees. An exact tie (twin points, such as Morishita and
        Gunma, or a mesh centre equidistant from two stations) goes to the first in (utility, station_id) order: cand is sorted that way,
        and among every station at the nearest distance the smallest position wins, whatever order the tree returns them in."""
        tree = cKDTree(np.c_[cand.lat.to_numpy(float), cand.lon.to_numpy(float)])
        k = min(TIE_DEPTH, len(cand))
        d, j = tree.query(np.c_[lat[idx], lon[idx]], k=k)
        d, j = np.atleast_2d(d.T).T if k == 1 else d, np.atleast_2d(j.T).T if k == 1 else j
        tied = d == d[:, :1]
        if k < len(cand) and tied[:, -1].any():
            raise ValueError(
                f"more than {TIE_DEPTH - 1} stations tie at the nearest distance for some mesh; raise TIE_DEPTH"
            )
        return np.where(tied, j, len(cand)).min(axis=1)

    for (uset, cid), grp in m[m.utilities != ""].groupby(["utilities", "component"], sort=True):
        idx = grp.index.to_numpy()
        inset = st[st.utility.isin(uset.split(","))].reset_index(drop=True)
        if len(inset):
            j = nearest(inset, idx)
            near_u[idx], near_s[idx] = inset.utility.to_numpy()[j], inset.station_id.to_numpy()[j]
        cand = inset[inset.component == cid].reset_index(drop=True)
        if len(cand):
            j = nearest(cand, idx)
            out_u[idx], out_s[idx] = cand.utility.to_numpy()[j], cand.station_id.to_numpy()[j]
    m["utility"], m["station_id"], m["nearest_utility"], m["nearest_station"] = (
        out_u,
        out_s,
        near_u,
        near_s,
    )
    done = m.station_id.notna()
    allocated = m.loc[done, ["mesh_code", "utility", "station_id"]].reset_index(drop=True)
    un = m.loc[
        ~done, ["mesh_code", "pref", "utilities", "nearest_utility", "nearest_station"]
    ].reset_index(drop=True)
    un["reason"] = np.where(un.utilities == "", REASON_NO_PREFECTURE, REASON_NOT_CONNECTED)
    return allocated, un


def check(allocated, unallocated, meshes, stations, served, comp=None, census=None):
    """The invariants C42 holds the allocation to. A list of problems, empty when sound.

    1. every allocation row's station is of a utility that serves the mesh's prefecture;
    2. every allocation row's station is connected to its mesh through the land grid;
    3. no mesh is allocated twice, or both allocated and unallocated;
    4. allocated + unallocated is every mesh of the grid, and nothing else;
    5. every unallocated mesh carries a reason from the closed list REASONS, and a mesh unallocated as "not connected" truly has no
       station of its area connected to it;
    6. with census (mesh_code, households, employees, read from the census tables, never from the allocation): the residual's
       households and employees are the census's, and allocated + unallocated = the census total exactly, per prefecture, per area of
       a single-utility prefecture or set of a split one, and nationally (identities()).
    """
    problems = []
    m = meshes[["mesh_code", "pref"]].drop_duplicates("mesh_code")
    comp = comp if comp is not None else components(m.mesh_code)
    pref = dict(zip(m.mesh_code, m.pref, strict=True))
    st = station_components(stations, comp)
    st_comp = dict(zip(zip(st.utility, st.station_id, strict=True), st.component, strict=True))
    a = allocated
    dup = a.mesh_code[a.mesh_code.duplicated()]
    if len(dup):
        problems.append(
            f"{dup.nunique()} meshes allocated more than once, e.g. {sorted(dup.unique())[:3]}"
        )
    both = sorted(set(a.mesh_code) & set(unallocated.mesh_code))
    if both:
        problems.append(f"{len(both)} meshes both allocated and unallocated, e.g. {both[:3]}")
    foreign = [
        (c, u, s)
        for c, u, s in zip(a.mesh_code, a.utility, a.station_id, strict=True)
        if not (isinstance(pref.get(c), str) and u in served.get(pref[c], ()))
    ]
    if foreign:
        problems.append(
            f"{len(foreign)} allocations to a utility that does not serve the mesh's prefecture, e.g. {foreign[:3]}"
        )
    apart = [
        (c, u, s)
        for c, u, s in zip(a.mesh_code, a.utility, a.station_id, strict=True)
        if st_comp.get((u, s)) is None or st_comp[(u, s)] != comp.get(c)
    ]
    if apart:
        problems.append(
            f"{len(apart)} allocations to a station not connected to the mesh through the land grid, e.g. {apart[:3]}"
        )
    stray = sorted((set(a.mesh_code) | set(unallocated.mesh_code)) - set(m.mesh_code))
    if stray:
        problems.append(f"{len(stray)} rows for meshes not in the grid, e.g. {stray[:3]}")
    lost = m[~m.mesh_code.isin(set(a.mesh_code) | set(unallocated.mesh_code))]
    if len(lost):
        problems.append(
            f"{len(lost)} meshes of the grid neither allocated nor unallocated (by prefecture {lost.pref.fillna('none').value_counts().sort_index().to_dict()})"
        )
    bad_reason = unallocated[~unallocated.reason.isin(REASONS)]
    if len(bad_reason):
        problems.append(
            f"{len(bad_reason)} unallocated meshes with a reason outside the closed list, e.g. {sorted(set(bad_reason.reason))[:3]}"
        )
    reach = {}
    for (u, _s), cid in st_comp.items():
        if isinstance(cid, str):
            reach.setdefault(cid, set()).add(u)
    wrongly = [
        c
        for c, r in zip(unallocated.mesh_code, unallocated.reason, strict=True)
        if r == REASON_NOT_CONNECTED
        and isinstance(pref.get(c), str)
        and reach.get(comp.get(c), set()) & served.get(pref[c], frozenset())
    ]
    if wrongly:
        problems.append(
            f"{len(wrongly)} meshes unallocated as 'not connected' although a station of their area is connected, e.g. {wrongly[:3]}"
        )
    if census is not None:
        problems += identities(allocated, unallocated, meshes, served, census)
    return problems


def identities(allocated, unallocated, meshes, served, census):
    """Problems with allocated + unallocated = the census, exactly, per prefecture, per area or set, and nationally.

    census: mesh_code, households, employees from the census tables (a mesh missing there counts zero). Households and employees are
    integers, so the comparisons are exact."""
    problems = []
    if not {"households", "employees"} <= set(unallocated.columns):
        return ["the residual table carries no households and employees"]
    c = (
        meshes[["mesh_code", "pref"]]
        .drop_duplicates("mesh_code")
        .merge(census[["mesh_code", "households", "employees"]], on="mesh_code", how="left")
    )
    c[["households", "employees"]] = c[["households", "employees"]].fillna(0).astype("int64")
    c["set"] = [
        ",".join(sorted(served[p])) if isinstance(p, str) and p in served else "(no municipality)"
        for p in c.pref
    ]
    c["pref"] = c.pref.fillna("(no municipality)")
    c = c.set_index("mesh_code")
    u = unallocated.drop_duplicates("mesh_code").set_index("mesh_code")
    u = u[u.index.isin(c.index)]
    stored = u[["households", "employees"]].astype(float)
    off = (stored.to_numpy() != c.loc[u.index, ["households", "employees"]].to_numpy()).any(axis=1)
    if off.any():
        problems.append(
            f"{int(off.sum())} residual rows whose households or employees differ from the census, e.g. {list(u.index[off][:3])}"
        )
    al = c[c.index.isin(set(allocated.mesh_code))]
    un_by = stored.join(c[["pref", "set"]])
    for col in ("households", "employees"):
        for key in ("pref", "set"):
            total = c.groupby(key)[col].sum()
            got = al.groupby(key)[col].sum().reindex(total.index, fill_value=0) + un_by.groupby(
                key
            )[col].sum().reindex(total.index, fill_value=0)
            bad = total[got != total]
            if len(bad):
                problems.append(
                    f"{col}: allocated + unallocated differs from the census in {len(bad)} groups by {key}, e.g. {bad.index[:3].tolist()}"
                )
        nat = al[col].sum() + un_by[col].sum()
        if nat != c[col].sum():
            problems.append(
                f"{col}: allocated + unallocated = {nat:.0f} nationally, the census {c[col].sum()}"
            )
    return problems


PENDING_ENDS = (
    "C42 is PENDING until build_mesh_allocation_v2.py writes canonical.mesh_allocation_unallocated (a release decision); it fails "
    "if that rebuild is logged without the table, if the table cannot be read, or if an estimate-* release tag carrying C42 exists while it is "
    "PENDING. grid-* and data-platform-* tags carrying C42 while it is PENDING are named here, not failed: they ship the map and the platform "
    "on today's allocation, as every release before them did, and failing them would tie each of them to the rebuild decision"
)
RELEASE_FAMILIES = {"estimate-*": "fail", "grid-*": "name", "data-platform-*": "name"}


def pending_problems(residual_exists, rebuild_logged, release_tags, residual_readable=True):
    """Why C42 may not stay PENDING (or report FINAL on a table it cannot read). Empty means the state is honest.
    residual_exists: canonical.mesh_allocation_unallocated is there; rebuild_logged: canonical.correction_log records a rebuild by
    build_mesh_allocation_v2.py; release_tags: estimate-* tags whose tree carries C42."""
    p = []
    if residual_exists and not residual_readable:
        p.append("canonical.mesh_allocation_unallocated exists but could not be read")
    if not residual_exists and rebuild_logged:
        p.append(
            "a rebuild by build_mesh_allocation_v2.py is logged in canonical.correction_log, but canonical.mesh_allocation_unallocated is absent"
        )
    if not residual_exists and release_tags:
        p.append(
            f"estimate release tag(s) {sorted(release_tags)} carry C42 while it is PENDING: a release without the rebuild"
        )
    return p


def pending_named(other_tags):
    """The grid-* and data-platform-* tags carrying C42 while it is PENDING, for the PENDING line. They do not fail (PENDING_ENDS says why)."""
    return (
        f"releases on today's allocation while PENDING: {', '.join(sorted(other_tags))}"
        if other_tags
        else "no release carries C42 while PENDING"
    )


def self_test():
    """Prove check() bites. On a small synthetic country it must pass clean, then fail on each planted fault. Returns (ok, lines)."""
    r0, c0 = (int(v[0]) for v in mesh_rowcol(["53394600"]))
    west = [
        mesh_from_rowcol(r0 + r, c0 + c) for r in range(3) for c in range(3)
    ]  # an island with a TEPCO station
    east = [
        mesh_from_rowcol(r0 + r, c0 + c) for r in range(3) for c in range(4, 6)
    ]  # a sea mesh away: no station
    far = [
        mesh_from_rowcol(r0 + r, c0 + c) for r in range(2) for c in range(8, 10)
    ]  # another prefecture, CHUBU's
    meshes = pd.DataFrame(
        {
            "mesh_code": west + east + far,
            "pref": ["13"] * (len(west) + len(east)) + ["14"] * len(far),
        }
    )
    lat, lon = mesh_center([west[4], far[0]])
    stations = pd.DataFrame(
        {"utility": ["TEPCO", "CHUBU"], "station_id": ["w", "f"], "lat": lat, "lon": lon}
    )
    served = {"13": frozenset({"TEPCO"}), "14": frozenset({"CHUBU"})}
    census = pd.DataFrame(
        {
            "mesh_code": meshes.mesh_code,
            "households": np.arange(len(meshes)),
            "employees": 2 * np.arange(len(meshes)),
        }
    )
    alloc, un = allocate(meshes, stations, served)
    un = un.merge(census, on="mesh_code", how="left")
    clean = check(alloc, un, meshes, stations, served, census=census)
    shape = set(alloc.mesh_code) == set(west + far) and set(un.mesh_code) == set(east)
    ok = not clean and shape
    lines = [
        f"clean synthetic allocation: {'passes' if ok else 'FAILED ' + str(clean or 'unexpected shape')}"
    ]
    planted = {
        "a crossing (a CHUBU-prefecture mesh given to the TEPCO station)": (
            pd.concat(
                [
                    alloc[alloc.mesh_code != far[1]],
                    pd.DataFrame(
                        {"mesh_code": [far[1]], "utility": ["TEPCO"], "station_id": ["w"]}
                    ),
                ]
            ),
            un,
        ),
        "a disconnected allocation (an east-island mesh given to the west island's station)": (
            pd.concat(
                [
                    alloc,
                    pd.DataFrame(
                        {"mesh_code": [east[0]], "utility": ["TEPCO"], "station_id": ["w"]}
                    ),
                ]
            ),
            un[un.mesh_code != east[0]],
        ),
        "a dropped mesh (one west mesh in neither table)": (alloc[alloc.mesh_code != west[0]], un),
        "a reason outside the closed list": (
            alloc,
            un.assign(reason=["supplied by another utility"] + list(un.reason[1:])),
        ),
        "a mesh both allocated and unallocated": (
            alloc,
            pd.concat(
                [
                    un,
                    un.iloc[:1].assign(
                        mesh_code=west[0],
                        pref="13",
                        utilities="TEPCO",
                        households=census.households[0],
                        employees=census.employees[0],
                    ),
                ]
            ),
        ),
        "a residual row whose households differ from the census": (
            alloc,
            un.assign(households=un.households + 1),
        ),
    }
    for name, (a2, u2) in planted.items():
        got = check(
            a2.reset_index(drop=True),
            u2.reset_index(drop=True),
            meshes,
            stations,
            served,
            census=census,
        )
        lines.append(f"{name}: {'bites' if got else 'FAILED to bite'}")
        ok &= bool(got)
    # PENDING must end by a machine check, not by memory: an honest PENDING passes clean, each way of staying PENDING wrongly bites.
    honest = not pending_problems(False, False, []) and not pending_problems(
        True, True, ["estimate-9.9.9"]
    )
    ok &= honest
    lines.append(f"an honest PENDING and an honest final state: {'pass' if honest else 'FAILED'}")
    for name, args in {
        "PENDING after a logged rebuild with no residual table": (False, True, []),
        "PENDING while a release tag carries C42": (False, False, ["estimate-9.9.9"]),
        "a residual table that exists but cannot be read": (True, True, [], False),
    }.items():
        got = pending_problems(*args)
        lines.append(f"{name}: {'bites' if got else 'FAILED to bite'}")
        ok &= bool(got)
    return ok, lines
