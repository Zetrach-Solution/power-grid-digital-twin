#!/usr/bin/env python3
"""The register's municipality column: producer (read-only database step) and reader (the page build).

    DT_DB_CONTAINER=pgdt-db python dt/publish/register_municipality.py --out output/register_municipality.json      (read-only SELECT; needs an operator slot)

Rule (project lead, 2026-10-18): each register substation shows the one municipality whose area overlaps its estimated service area the most;
a tie goes to the lower municipality code. A name only (as N03 gives it): no share, no municipal total. A substation with no estimated service
area has no entry, and the page says so in words. The page build reads only the file this writes, so it stays database-free.

How the overlap is taken from the two crosswalks (migrate_027), cell by cell: a cell's share of a municipality is that municipality's overlap with the
cell divided by the cell's area; the substation's overlap with the municipality is the sum, over the cells, of the substation's overlap with the cell
times that share. The overlaps are rounded to a whole square metre before they are compared, so a tie is decided by the code, not by float noise.

The join to the register goes through validation.station_key_map (kind='master') on (utility, src_name = station_id): the register basis, never
the engine-id basis. The bridge is read for its keys only: no tier, no measured value, nothing from the validation data.
"""

import argparse
import datetime
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

SEP = "\x1f"
SQL = """
SELECT cs.utility || chr(31) || cs.station_id || chr(31) || cm.municipality_code || chr(31) || coalesce(ab.city_name, '') || chr(31)
       || round(sum(cs.overlap_area_m2 * cm.overlap_area_m2 / c.area_m2))::text
  FROM grid.crosswalk_substation cs
  JOIN grid.crosswalk_municipality cm ON cm.mesh_code = cs.mesh_code
  JOIN grid.cell_500m c ON c.mesh_code = cs.mesh_code
  JOIN public_data.admin_boundaries ab ON ab.city_code = cm.municipality_code
 WHERE EXISTS (SELECT 1 FROM validation.station_key_map k WHERE k.kind = 'master' AND k.utility = cs.utility AND k.src_name = cs.station_id)
 GROUP BY cs.utility, cs.station_id, cm.municipality_code, ab.city_name
 ORDER BY 1
"""


def pick(rows):
    """{"AREA/station id": {"code", "name"}} from (utility, station id, municipality code, name, overlap m2) rows: the largest overlap, ties to
    the lower code. Sorted before the choice, so the order the database returned the rows in does not matter."""
    best = {}
    for utility, sid, code, name, _overlap in sorted(
        rows, key=lambda r: (r[0], r[1], -float(r[4]), r[2])
    ):
        best.setdefault(f"{utility}/{sid}", {"code": code, "name": name})
    return best


def document(stations):
    return {
        "version": 1,
        "generated": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "rule": "largest overlap with the estimated service area, by area; a tie goes to the lower municipality code",
        "source": "grid.crosswalk_substation, grid.crosswalk_municipality, public_data.admin_boundaries (N03), through validation.station_key_map (kind='master')",
        "stations": stations,
    }


def load(path, register_keys):
    """{"AREA/id": municipality name} for the register rows that have one. Stops when the file is missing or unreadable, holds nothing, has a nameless
    entry, or shares no station with the register (another basis). Entries for stations outside the register are left out (the crosswalk covers
    substations the register does not). A register row with no entry has no estimated service area: the page says so in words."""
    p = pathlib.Path(path)
    if not p.is_file():
        raise SystemExit(
            f"stop: the municipality file {p} is missing; produce it with dt/publish/register_municipality.py (the page does not leave the column blank)"
        )
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
        stations = doc["stations"]
    except (ValueError, KeyError, TypeError) as e:
        raise SystemExit(
            f"stop: the municipality file {p} cannot be read ({type(e).__name__})"
        ) from e
    if not isinstance(stations, dict) or not stations:
        raise SystemExit(f"stop: the municipality file {p} holds no stations")
    names = {}
    for k, v in sorted(stations.items()):
        if k not in register_keys:
            continue
        if not isinstance(v, dict) or not str(v.get("name") or "").strip():
            raise SystemExit(f"stop: the municipality file has no name for {k}")
        names[k] = v["name"]
    if not names:
        raise SystemExit(
            "stop: no station of the municipality file is in the register; it was built on another basis"
        )
    return names


def load_codes(path, register_keys):
    """{"AREA/id": 5-digit municipality code} for the same rows `load` returns, after the same checks; a row whose code is not five digits stops.
    pub.station carries it beside the name (migrate_pub_010), so two towns with one name in different prefectures stay apart wherever a station unit is served."""
    names = load(path, register_keys)
    stations = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))["stations"]
    out = {}
    for k in names:
        code = str(stations[k].get("code") or "")
        if len(code) != 5 or not code.isdigit():
            raise SystemExit(f"stop: the municipality file has no 5-digit code for {k}: {code!r}")
        out[k] = code
    return out


def load_prefectures(path, register_keys):
    """{"AREA/id": prefecture code} (the first two digits of the municipality's 5-digit code) for the same rows `load` returns, after the same checks.
    The lead view's search groups by it: wards of one city share a prefecture and stay under one heading, while two towns with one name in
    different prefectures do not merge."""
    return {k: code[:2] for k, code in load_codes(path, register_keys).items()}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    from dt import db

    parsed = [
        tuple(r)
        for r in db.rows(
            SQL, sep=SEP, options="-c default_transaction_read_only=on -c statement_timeout=240000"
        )
    ]
    bad = [r for r in parsed if len(r) != 5]
    if bad or not parsed:
        raise SystemExit(
            f"stop: the crosswalk read returned {len(parsed)} rows, {len(bad)} of them not five fields"
        )
    doc = document(pick(parsed))
    out = pathlib.Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    print(
        f"wrote {out}: {len(doc['stations'])} stations with a municipality (crosswalk rows read: {len(parsed)})"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
