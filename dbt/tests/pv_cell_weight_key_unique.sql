-- (utility_area, mesh_code) is the primary key the hand-built table declares; any row returned is a duplicate.
select utility_area, mesh_code, count(*) as n
from {{ ref('pv_cell_weight') }}
group by utility_area, mesh_code
having count(*) > 1
