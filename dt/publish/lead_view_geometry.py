"""Service-area polygons for the hourly lead view, keyed by the register's station key. Read-only.

    DT_DB_CONTAINER=pgdt-db python dt/publish/lead_view_geometry.py --out <service_areas.json>

The key is utility/station_id, which is the register's station key (the same key tier_notes.json uses), one polygon per station. The page keeps only
register stations that have a series, so a polygon with no register entry is dropped there, not here.
The file holds geometry and a label point only, no series and no tier. Nothing is written to the database.
"""

import argparse
import json
import pathlib
import sys

from dt import db

SQL = """SET default_transaction_read_only = on;
WITH s AS (
  SELECT v.utility || '/' || v.station_id AS key, ST_CollectionExtract(ST_MakeValid(ST_SnapToGrid(v.geom, 0.003)), 3) AS g
    FROM canonical.substation_voronoi v
   WHERE NOT ST_IsEmpty(v.geom)
)
SELECT key, ST_AsGeoJSON(ST_Multi(g), 4), round(ST_X(ST_PointOnSurface(g))::numeric, 4), round(ST_Y(ST_PointOnSurface(g))::numeric, 4)
  FROM s WHERE NOT ST_IsEmpty(g) ORDER BY key"""


def stop(msg):
    raise SystemExit(f"stop: {msg}")


def parse(rows):
    """[key, geojson, lon, lat] rows to {key: {"g": geometry, "c": [lon, lat]}}. A bad row stops; nothing is skipped quietly."""
    out = {}
    for r in rows:
        if len(r) == 1 and r[0] == "SET":
            continue
        if len(r) != 4:
            stop(f"a geometry row has {len(r)} fields, expected 4: {r[:1]}")
        key, gj, lon, lat = r
        if key in out:
            stop(f"register key {key!r} appears twice")
        g = json.loads(gj)
        if g.get("type") not in ("Polygon", "MultiPolygon") or not g.get("coordinates"):
            stop(f"{key!r} has no polygon geometry")
        out[key] = {"g": g, "c": [float(lon), float(lat)]}
    if not out:
        stop("the query returned no geometry")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    out = pathlib.Path(a.out)
    if out.exists():
        stop(f"{out} exists; remove it first, it is not overwritten")
    geo = parse(db.rows(SQL))
    out.write_text(
        json.dumps(geo, ensure_ascii=False, separators=(",", ":"), sort_keys=True), encoding="utf-8"
    )
    print(
        f"wrote {out} ({out.stat().st_size / 1e6:.1f} MB), {len(geo)} service-area polygons (internal count, never published)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
