-- mesh_1km is the primary key of the served table; any row returned is a duplicate.
select mesh_1km, count(*) as n
from {{ ref('pv_mesh_1km') }}
group by mesh_1km
having count(*) > 1
