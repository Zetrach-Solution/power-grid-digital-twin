-- A model that built zero rows passes every not_null test. This returns a row for each product the model has no rows for, so an empty build fails.
-- It was needed once: the role could read a granted table whose row-level security showed it no rows, and the model built empty without an error.
-- Kept singular, where every other model carries dbt_utils.at_least_one in models/schema.yml: that test fails only when the whole model is
-- empty, and this one fails when either product is.
select p.product
from (values ('v5_blind'), ('v5r_reconciled')) as p(product)
left join (select product, count(*) as n from {{ ref('station_features') }} group by product) f on f.product = p.product
where coalesce(f.n, 0) = 0
