-- singular: a pin of the relation's content (its row count, point count and an md5 of the polygon); no generic test hashes a relation.
-- canonical.japan_land is a pinned input, not a transform (the Lead's ruling of 2026-11-19, Zetrach-Solution/power-grid-dt-history#1585): the recipe that made it (dissolve and simplify the
-- administrative boundaries) is not repeatable on one server, so a dbt model of it would differ from itself between runs. This test pins the stored polygon.
-- Encoding: md5 of the lowercase hexadecimal text of ST_AsBinary(geom) (OGC well-known binary, little-endian), which is deterministic for a stored geometry.
-- Returns a row when the table does not have exactly one row, 650,896 points and that md5. If it fails, a person decides (the polygon was rebuilt or replaced).
select count(*) as n_rows, max(st_npoints(geom)) as n_points, md5(max(st_asbinary(geom)::text)) as content_md5
from {{ source('canonical_geometry', 'japan_land') }}
having count(*) <> 1
    or max(st_npoints(geom)) <> 650896
    or md5(max(st_asbinary(geom)::text)) <> 'bc700d4d7e3bfc01ac3e97b1e255ae82'
