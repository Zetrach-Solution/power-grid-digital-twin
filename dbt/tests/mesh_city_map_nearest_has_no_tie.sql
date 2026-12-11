-- singular: a spatial nearest-neighbour search per cell over a second relation (a lateral join); no generic test expresses it.
-- A coastal cell takes the nearest city; if two cities were at the same distance, which one it took would depend on the plan, and a rebuild could move the cell.
-- Any row returned is such a cell: the two nearest cities (the index-assisted order of the model's own search) are at the same distance. Measured at the time of
-- writing: none of the 17,503 coastal cells.
select m.mesh_1km
from {{ ref('mesh_city_map') }} m
join {{ source('canonical_geometry', 'mesh_grid') }} g using (mesh_1km)
cross join lateral (
    select count(distinct d) as distinct_distances, count(*) as n
    from (
        select a.geom <-> ST_Centroid(g.geom) as d
        from {{ source('public_data_inputs', 'admin_boundaries') }} a
        where a.city_name is not null
        order by a.geom <-> ST_Centroid(g.geom)
        limit 2
    ) two
) t
where m.method = 'nearest' and t.n = 2 and t.distinct_distances = 1
