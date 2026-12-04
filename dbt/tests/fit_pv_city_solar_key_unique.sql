-- city_key is the key of the hand-built totals; any row returned is a duplicate.
select city_key, count(*) as n
from {{ ref('fit_pv_city_solar') }}
group by city_key
having count(*) > 1
