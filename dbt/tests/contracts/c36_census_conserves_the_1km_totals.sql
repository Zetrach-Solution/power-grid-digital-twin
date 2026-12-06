-- Contract C36: the 500 m census conserves the 1 km totals. The population and the households summed over grid.feature_census_500m equal the same sums over
-- public_data.census_mesh_1km, restricted to the meshes with a child in grid.cell_500m (left(mesh_code, 8)). Recomputed here, not read from the loader's report.
-- A row is returned per measure whose two sums differ by more than 1e-6 of the 1 km sum, and of 1 at least. PENDING until migrate_032 is applied and the loader has run
-- (macros/contract_gates.sql).
{% call pgdt_pending_until('032', pgdt_migrate_032_relations(), pgdt_migrate_032_ready()) %}
with cells as (
    select coalesce(sum(population), 0) as population, coalesce(sum(households), 0) as households
    from {{ source('grid_features', 'feature_census_500m') }}
),
meshes as (
    select coalesce(sum(c.population), 0) as population, coalesce(sum(c.households), 0) as households
    from {{ source('public_data_fit_census', 'census_mesh_1km') }} c
    where exists (select 1 from {{ source('grid', 'cell_500m') }} g where left(g.mesh_code, 8) = c.mesh_1km)
),
measures as (
    select 'population' as measure, cells.population as sum_500m, meshes.population as sum_1km from cells, meshes
    union all
    select 'households', cells.households, meshes.households from cells, meshes
)
select measure, sum_500m, sum_1km
from measures
where abs(sum_500m - sum_1km) > 1e-6 * greatest(sum_1km, 1)
{% endcall %}
