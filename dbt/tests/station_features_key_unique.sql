-- (node_id, product) is the key, with fiscal_year (one year per build): the primary key migrate_006 declared on the table this model replaced. A
-- materialized view holds no key of its own, so this test is the key; any row returned is a duplicate.
select node_id, product, count(*) as n
from {{ ref('station_features') }}
group by node_id, product
having count(*) > 1
