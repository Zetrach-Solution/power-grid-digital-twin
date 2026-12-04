-- class is the primary key the hand-built table declares; any row returned is a class recorded more than once.
select class, count(*) as n
from {{ ref('pv_rollup_movement') }}
group by class
having count(*) > 1
