-- item is the primary key the hand-built table declares; any row returned is a total recorded more than once.
select item, count(*) as n
from {{ ref('pv_rollup_report') }}
group by item
having count(*) > 1
