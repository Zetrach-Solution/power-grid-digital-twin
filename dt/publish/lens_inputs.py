#!/usr/bin/env python3
"""The allocation inputs of the lens build, from the development database, read-only: which meshes each station holds in each municipality, and the public weights of those meshes.

    DT_DB_CONTAINER=pgdt-db python dt/publish/lens_inputs.py --out <lens_inputs.json> --geometry-out <lens_geometry.json>

What it reads (nothing else, and nothing from proprietary, validation, raw_data, an examiner statistic or the owner's fitted pv1 tables):
  canonical.mesh_substation_allocation   each 1 km mesh goes to one station: today the nearest register station nationally (the within-utility-area rule of Zetrach-Solution/power-grid-dt-history#1240 is not applied while C42 is PENDING)
  canonical.mesh_city_map                each 1 km mesh belongs to one municipality (the whole designated city is one unit; its wards share the unit's key)
  public_data.census_mesh_1km            households (e-Stat, 2020 population census, 1 km mesh)
  public_data.econ_census_mesh_1km       employees (e-Stat, economic census of activity, 1 km mesh)
  public_data.pv_mesh_1km, pv_com_mesh_1km   PV capacity: FIT under 10 kW spread by detached households, and FIT 10 kW and over geocoded to the mesh (public FIT lists)
With --geometry-out it also reads the polygons the lens draws (canonical.admin_city_simplified: 47 prefectures, 1,750 municipality polygons, and canonical.admin_pref_simplified), keyed by the
same municipality key (prefecture name + city name) and by prefecture name; the names of the units are public geography.
The weight of a mesh for demand is households plus employees; for PV it is the residential plus the commercial FIT capacity in kW. The file holds, for each (station, municipality) pair, the
number of meshes and the two summed weights, and the municipality list with its prefecture; its sha256 is recorded with the build.
"""

import argparse
import hashlib
import json
import pathlib
import sys

from dt import db  # noqa: E402

PAIRS = """SET default_transaction_read_only = on;
WITH w AS (
  SELECT a.utility || '/' || a.station_id AS station_key, m.city_key,
         coalesce(h.households, 0) + coalesce(e.emp_total, 0) AS w_demand,
         coalesce(pr.pv_res_kw, 0) + coalesce(pc.pv_com_kw, 0) AS w_pv
    FROM canonical.mesh_substation_allocation a
    JOIN canonical.mesh_city_map m ON m.mesh_1km = a.mesh_code
    LEFT JOIN public_data.census_mesh_1km h ON h.mesh_1km = a.mesh_code
    LEFT JOIN public_data.econ_census_mesh_1km e ON e.mesh_1km = a.mesh_code
    LEFT JOIN public_data.pv_mesh_1km pr ON pr.mesh_1km = a.mesh_code
    LEFT JOIN public_data.pv_com_mesh_1km pc ON pc.mesh_1km = a.mesh_code)
SELECT station_key, city_key, count(*), round(sum(w_demand)::numeric, 3), round(sum(w_pv)::numeric, 3)
  FROM w GROUP BY station_key, city_key ORDER BY station_key COLLATE "C", city_key COLLATE "C\""""
UNITS = """SET default_transaction_read_only = on;
SELECT city_key, substr(min(city_code), 1, 2), count(DISTINCT city_code), count(*)
  FROM canonical.mesh_city_map GROUP BY city_key ORDER BY city_key COLLATE "C\""""
POLYGONS = """SET default_transaction_read_only = on;
SELECT 'm', pref_name || city_name, ST_AsGeoJSON(geom, 4) FROM canonical.admin_city_simplified ORDER BY pref_name COLLATE "C", city_name COLLATE "C\""""
PREFECTURES = """SET default_transaction_read_only = on;
SELECT pref_name, ST_AsGeoJSON(geom, 4) FROM canonical.admin_pref_simplified ORDER BY pref_name COLLATE "C\""""
MESH_COUNTS = """SET default_transaction_read_only = on;
SELECT (SELECT count(*) FROM canonical.mesh_substation_allocation), (SELECT count(DISTINCT mesh_code) FROM canonical.mesh_substation_allocation),
       (SELECT count(*) FROM canonical.mesh_city_map), (SELECT count(DISTINCT mesh_1km) FROM canonical.mesh_city_map)"""


def stop(msg):
    raise SystemExit(f"stop: {msg}")


def parse(pair_rows, unit_rows, mesh_row):
    """The inputs document from the three queries' rows. A row that does not parse, a station or unit listed twice, a pair whose unit is not in the unit list, a negative weight, and a mesh
    count that differs between the allocation and the pairs stop the build; nothing is skipped quietly."""
    allocated, distinct, mapped, mapped_distinct = (int(x) for x in mesh_row)
    if allocated != distinct or mapped != mapped_distinct:
        stop(
            "a mesh appears twice in the allocation or in the city map: the shares would count it twice"
        )
    units = {}
    for r in unit_rows:
        if len(r) != 4:
            stop(f"a unit row has {len(r)} fields, expected 4")
        key, pref, n_codes, n_meshes = r
        if key in units:
            stop(f"municipality {key!r} appears twice")
        units[key] = {
            "key": key,
            "pref_code": pref,
            "city_codes": int(n_codes),
            "meshes": int(n_meshes),
        }  # a designated city is one unit; city_codes counts its wards
    if not units:
        stop("no municipalities")
    pairs, seen, meshes = [], set(), 0
    for r in pair_rows:
        if len(r) != 5:
            stop(f"a pair row has {len(r)} fields, expected 5")
        station, unit, n, w_demand, w_pv = r[0], r[1], int(r[2]), float(r[3]), float(r[4])
        if (station, unit) in seen:
            stop(f"pair {station!r}, {unit!r} appears twice")
        seen.add((station, unit))
        if unit not in units:
            stop(f"pair unit {unit!r} is not in the unit list")
        if n < 1 or w_demand < 0 or w_pv < 0:
            stop(f"pair {station!r}, {unit!r} has a count under one or a negative weight")
        meshes += n
        pairs.append([station, unit, n, w_demand, w_pv])
    if meshes != allocated:
        stop(
            f"the pairs hold {meshes} meshes and the allocation {allocated}: a mesh has no municipality or was counted twice"
        )
    return {
        "version": 1,
        "meshes": allocated,
        "units": [units[k] for k in sorted(units)],
        "pairs": pairs,
    }


def names(units, pref_rows):
    """Each unit's prefecture name and city name, and the prefecture list {code: name}: the key is the prefecture name followed by the city name, and the prefecture polygon file names the 47
    prefectures. A key that starts with no prefecture name, or two units of one prefecture code that start with different names, stops the build."""
    prefs = sorted((r[0] for r in pref_rows), key=len, reverse=True)
    by_code = {}
    out = {}
    for u in units:
        found = [p for p in prefs if u["key"].startswith(p)]
        if not found:
            stop(f"municipality key {u['key']!r} starts with no prefecture name")
        pref = found[0]
        if by_code.setdefault(u["pref_code"], pref) != pref:
            stop(
                f"prefecture code {u['pref_code']} is named {by_code[u['pref_code']]!r} and {pref!r}"
            )
        out[u["key"]] = u["key"][len(pref) :]
    return out, by_code


def polygons(polygon_rows, pref_rows, unit_keys):
    """({municipality key: GeoJSON}, {prefecture name: GeoJSON}). A polygon whose key is no unit is not an input of the lens and is dropped (counted by the caller); a polygon that does not parse stops."""
    muni = {}
    for r in polygon_rows:
        if len(r) != 3 or r[0] != "m":
            stop("a polygon row is not (m, key, geojson)")
        if r[1] in unit_keys:
            muni[r[1]] = json.loads(r[2])
    pref = {r[0]: json.loads(r[1]) for r in pref_rows}
    return muni, pref


def rows(sql):
    return [r for r in db.rows(sql) if r and r != ["SET"]]


def encode(doc):
    return json.dumps(doc, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode(
        "utf-8"
    )


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", required=True)
    ap.add_argument("--geometry-out")
    args = ap.parse_args(argv)
    out = pathlib.Path(args.out)
    geometry_out = pathlib.Path(args.geometry_out) if args.geometry_out else None
    for path in (out, geometry_out):
        if path is not None and path.exists():
            stop(f"{path} exists; remove it first, it is not overwritten")
    doc = parse(rows(PAIRS), rows(UNITS), rows(MESH_COUNTS)[0])
    pref_rows = rows(PREFECTURES)
    city_names, pref_names = names(doc["units"], pref_rows)
    for u in doc["units"]:
        u["name_ja"] = city_names[u["key"]]
    doc["prefectures"] = [{"code": c, "name_ja": n} for c, n in sorted(pref_names.items())]
    data = encode(doc)
    out.write_bytes(data)
    if geometry_out is not None:
        muni, pref = polygons(rows(POLYGONS), pref_rows, {u["key"] for u in doc["units"]})
        by_code = {n: c for c, n in pref_names.items()}
        geometry_out.write_bytes(
            encode(
                {
                    "version": 1,
                    "municipality": muni,
                    "prefecture": {by_code[n]: g for n, g in pref.items() if n in by_code},
                }
            )
        )
        print(
            f"wrote {geometry_out}: {len(muni)} municipality polygons for {len(doc['units'])} units, {len(pref)} prefecture polygons"
        )
    stations = len({p[0] for p in doc["pairs"]})
    print(
        f"wrote {out} ({len(data):,} bytes, sha256 {hashlib.sha256(data).hexdigest()[:16]}): {doc['meshes']:,} meshes, {stations} stations, {len(doc['units'])} municipalities, {len(doc['pairs']):,} pairs"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
