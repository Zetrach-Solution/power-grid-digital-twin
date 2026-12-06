-- Contract C36: no weighted mean of a grid feature table is undefined above the stated bound. The rows with derivation undefined_zero_weight, counted over the four
-- feature tables, may not exceed 0. One row is returned when they do. PENDING until migrate_032 is applied and the loader has run (macros/contract_gates.sql).
{% call pgdt_pending_until('032', pgdt_migrate_032_relations(), pgdt_migrate_032_ready()) %}
with undefined as (
    select (select count(*) from {{ source('grid_features', 'feature_dwelling_500m') }} where derivation = 'undefined_zero_weight')
         + (select count(*) from {{ source('grid_features', 'feature_landuse_500m') }} where derivation = 'undefined_zero_weight')
         + (select count(*) from {{ source('grid_features', 'feature_census_500m') }} where derivation = 'undefined_zero_weight')
         + (select count(*) from {{ source('grid_features', 'feature_climate_500m') }} where derivation = 'undefined_zero_weight') as n_undefined,
           0 as bound
)
select n_undefined, bound
from undefined
where n_undefined > bound
{% endcall %}
