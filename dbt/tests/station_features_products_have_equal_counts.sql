-- singular: it compares the products' row counts with each other and requires both; no generic test compares the counts of groups.
-- The station features of FY2024 hold the two products, blind and reconciled, and nothing else, with as many rows each (formerly contract C6; migrate_063 asserts
-- the same rule when it swaps the view). The test runs where the model was built, so in the DAG pgdt_dbt it reads what canonical.station_features shows.
-- Returns each product that is missing or not expected, and every product when the counts differ.
with n as (
    select product, count(*) as n_rows
    from {{ ref('station_features') }}
    where fiscal_year = 2024
    group by product
),
expected as (
    select product from (values ('v5_blind'), ('v5r_reconciled')) as p(product)
)
select coalesce(n.product, e.product) as product, coalesce(n.n_rows, 0) as n_rows
from n
full join expected e on e.product = n.product
where e.product is null
   or n.product is null
   or (select count(distinct n_rows) from n) <> 1
