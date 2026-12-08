-- Contract C36: every row of a grid feature table says where its value came from, and each table holds the pair its source implies: dwellings from 250 m and land
-- use from 100 m are nested sums, census is an equal split of 1 km values, climate a copy of 1 km values. A row is returned per table that is empty or holds a row of
-- another (native_resolution, derivation) pair. PENDING until migrate_032 is applied and the loader has run (macros/contract_gates.sql).
{% call pgdt_pending_until('032', pgdt_migrate_032_relations(), pgdt_migrate_032_ready()) %}
with tables as (
    select 'feature_dwelling_500m' as relation, count(*) as n_rows,
           count(*) filter (where native_resolution <> '250m' or derivation <> 'nested_sum') as n_other_pair
    from {{ source('grid_features', 'feature_dwelling_500m') }}
    union all
    select 'feature_landuse_500m', count(*),
           count(*) filter (where native_resolution <> '100m' or derivation <> 'nested_sum')
    from {{ source('grid_features', 'feature_landuse_500m') }}
    union all
    select 'feature_census_500m', count(*),
           count(*) filter (where native_resolution <> '1km' or derivation <> 'equal_split')
    from {{ source('grid_features', 'feature_census_500m') }}
    union all
    select 'feature_climate_500m', count(*),
           count(*) filter (where native_resolution <> '1km' or derivation <> 'replicated')
    from {{ source('grid_features', 'feature_climate_500m') }}
)
select relation, n_rows, n_other_pair
from tables
where n_other_pair > 0
   or n_rows = 0
{% endcall %}
