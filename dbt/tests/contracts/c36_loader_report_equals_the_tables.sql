-- Contract C36: what the loader recorded is what the tables hold. grid.feature_report has a row rows_dwelling, rows_landuse, rows_census and rows_climate, and its value,
-- truncated to an integer, equals the row count of the table. A row is returned per table whose report row is missing or unequal. PENDING until migrate_032 is applied
-- and the loader has run (macros/contract_gates.sql).
{% call pgdt_pending_until('032', pgdt_migrate_032_relations(), pgdt_migrate_032_ready()) %}
with tables as (
    select 'dwelling' as kind, count(*) as n_rows from {{ source('grid_features', 'feature_dwelling_500m') }}
    union all
    select 'landuse', count(*) from {{ source('grid_features', 'feature_landuse_500m') }}
    union all
    select 'census', count(*) from {{ source('grid_features', 'feature_census_500m') }}
    union all
    select 'climate', count(*) from {{ source('grid_features', 'feature_climate_500m') }}
),
reported as (
    select item, max(value) as value
    from {{ source('grid_features', 'feature_report') }}
    group by item
)
select t.kind, t.n_rows, r.value as reported
from tables t
left join reported r on r.item = 'rows_' || t.kind
where r.item is null
   or trunc(r.value) <> t.n_rows
{% endcall %}
