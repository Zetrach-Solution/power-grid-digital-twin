-- mesh_1km is the primary key the hand-built table declares; any row returned is a cell with more than one city, which the hand-built builder would have settled by insertion order.
select mesh_1km, count(*) as n
from {{ ref('mesh_city_map') }}
group by mesh_1km
having count(*) > 1
