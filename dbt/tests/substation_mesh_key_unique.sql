-- (utility, station_id) is the key: the primary key the hand-built table declared, which this model replaced (migrate_064). A materialized view
-- holds no key of its own, so this test is the key; any row returned is a duplicate.
select utility, station_id, count(*) as n
from {{ ref('substation_mesh') }}
group by utility, station_id
having count(*) > 1
