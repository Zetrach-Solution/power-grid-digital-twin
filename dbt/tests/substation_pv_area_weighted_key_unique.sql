-- (utility, station_id) is the primary key the hand-built table declares; any row returned is a duplicate.
select utility, station_id, count(*) as n
from {{ ref('substation_pv_area_weighted') }}
group by utility, station_id
having count(*) > 1
