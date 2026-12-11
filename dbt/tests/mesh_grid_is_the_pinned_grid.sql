-- singular: a pin of the relation's content (its row count and an md5 over its rows); no generic test hashes a relation.
-- canonical.mesh_grid is a pinned input, not a transform (the Lead's ruling of 2026-11-20, Zetrach-Solution/power-grid-dt-history#1585): the recipe that made it (keep the 1 km cells that intersect a
-- simplified prefecture polygon) is not exactly repeatable on one server, and the allocation builder reads this table, so a model of it would move that builder's input.
-- Encoding: md5 of the string made by joining, in mesh_1km order, mesh_1km || ':' || md5 of the lowercase hexadecimal text of ST_AsBinary(geom)
-- (little-endian well-known binary), separated by commas. The same value is read on pgdt-db.
-- Returns a row when the table does not have 388,753 cells and that md5. If it fails, a person decides (the grid was rebuilt or replaced).
select count(*) as n_cells,
       md5(string_agg(mesh_1km || ':' || md5(st_asbinary(geom)::text), ',' order by mesh_1km)) as content_md5
from {{ source('canonical_geometry', 'mesh_grid') }}
having count(*) <> 388753
    or md5(string_agg(mesh_1km || ':' || md5(st_asbinary(geom)::text), ',' order by mesh_1km)) <> '99396306a475c6c2767350dfdcb99b07'
