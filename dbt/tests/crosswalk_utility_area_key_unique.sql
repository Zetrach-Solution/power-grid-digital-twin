-- mesh_code is the primary key the hand-built table declares; any row returned is a cell with more than one utility area.
select mesh_code, count(*) as n
from {{ ref('crosswalk_utility_area') }}
group by mesh_code
having count(*) > 1
