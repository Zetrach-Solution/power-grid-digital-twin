"""The boundaries of the lens units: municipality and prefecture polygons as one hash-addressed resource each, with the build's checks. Nothing here touches a database.

`build(geo, units)` takes the polygons of the development database (`dt/publish/lens_inputs.py`: {unit key: GeoJSON}, the municipality and prefecture polygons already simplified without gaps by
mapshaper) and the unit keys in column order, and returns for each unit its geometry and a label point, plus the checks. The shapes are repaired and simplified in ONE topology-preserving pass
(`service_areas.simplify_coverage`, the pass and the 275 m parameter the service areas use), so neighbours still meet. A unit with no polygon has a null geometry and no label point (a
designated city or an island unit the polygon file does not carry): it still has its values, and the page shows it in the list and not on the map. Nothing is skipped quietly: the units
without a polygon are counted and listed in the build's report, and a polygon that belongs to no unit stops the build.
The unit's name is public geography. The content hash is that of the FeatureCollection served, so a cached copy is valid for exactly the geometry it names.
"""

import hashlib
import json

import numpy as np
import shapely
from shapely.geometry import shape

from dt.publish import service_areas as sa

TOLERANCE_M = sa.SIMPLIFY_PARAMETER_M
BUDGET_TOTAL = 200_000  # vertices over all units of a lens; the municipalities come to about 161,000 at the 275 m parameter (measured 2026-11-13)


class GeometryStop(SystemExit):
    """A check failed; raised before anything is sent to a database."""


def stop(msg):
    raise GeometryStop(f"stop: {msg}")


def build(geo, units, tolerance_m=TOLERANCE_M):
    """({unit: {"geometry": GeoJSON or None, "centre": [lon, lat] or None}}, report). `geo` is {unit key: GeoJSON geometry}; `units` the unit keys in column order."""
    extra = sorted(set(geo) - set(units))
    if extra:
        stop(
            f"{len(extra)} polygons belong to no unit (for example {extra[0]!r}); they are dropped by the input query, not here"
        )
    keys = [u for u in units if u in geo]
    shapes = []
    for u in keys:
        g = geo[u]
        if g.get("type") not in ("Polygon", "MultiPolygon") or not g.get("coordinates"):
            stop(f"{u!r} has no polygon geometry")
        shp, _, _ = sa.repair_shape(shape(g))
        if shp is None:
            stop(f"{u!r} has nothing with area after repair")
        shapes.append(shp)
    simplified = sa.simplify_coverage(shapes, tolerance_m)
    out = {u: {"geometry": None, "centre": None} for u in units}
    vertices = []
    for u, shp in zip(keys, simplified, strict=False):
        if shp is None or shp.is_empty or not shp.is_valid:
            stop(f"{u!r} is not a valid polygon after simplification")
        point = shp.representative_point()
        out[u] = {
            "geometry": sa.as_geojson(shp, multi=True),
            "centre": [round(float(point.x), 4), round(float(point.y), 4)],
        }
        vertices.append(int(shapely.get_num_coordinates(shp)))
    total = int(sum(vertices))
    if total > BUDGET_TOTAL:
        stop(f"the polygons hold {total} vertices, over the budget of {BUDGET_TOTAL}")
    report = {
        "units": len(units),
        "with_polygon": len(keys),
        "without_polygon": [u for u in units if u not in geo],
        "vertices_total": total,
        "vertices_max": max(vertices) if vertices else 0,
        "vertices_p99": int(np.percentile(vertices, 99)) if vertices else 0,
        "tolerance_m": tolerance_m,
    }
    return out, report


def collection(rows, definitions):
    """The API body: a FeatureCollection in unit order, `properties.i` the unit's column. A unit with no polygon is not a feature (its index is simply absent)."""
    features = [
        {
            "type": "Feature",
            "id": r["unit_index"],
            "properties": {"i": r["unit_index"]},
            "geometry": r["geometry"],
        }
        for r in sorted(rows, key=lambda r: r["unit_index"])
        if r["geometry"] is not None
    ]
    return {
        "type": "FeatureCollection",
        "features": features,
        "simplification": {
            "method": "coverage simplification of the municipality and prefecture polygons",
            "tolerance_m": float(definitions.get("tolerance_m", TOLERANCE_M)),
        },
    }


def content_hash(body):
    return hashlib.sha256(
        json.dumps(body, separators=(",", ":"), sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()[:12]
