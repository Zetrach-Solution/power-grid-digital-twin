-- Contract C35 (governance/check_contracts.py), _mov_ok: the movement classes are the whole. Every 1 km mesh with a 500 m child is in exactly one
-- class of grid.pv_rollup_movement, so the capacity over all classes equals the capacity on the cells, recomputed from grid.pv_capacity_cell.
-- Residential and commercial apart, with C35's own tolerance (_close): 1e-6 of the larger side, and of 1 kW at least. PENDING until migrate_031
-- (macros/contract_gates.sql).
{% call pgdt_pending_until('031', pgdt_migrate_031_relations()) %}
with cells as (
    select coalesce(sum(pv_res_kw), 0) as res, coalesce(sum(pv_com_kw), 0) as com
    from {{ source('grid', 'pv_capacity_cell') }}
),
classes as (
    select coalesce(sum(pv_res_kw), 0) as res, coalesce(sum(pv_com_kw), 0) as com
    from {{ source('grid', 'pv_rollup_movement') }}
),
sides as (
    select 'residential' as side, cells.res as on_cells, classes.res as over_classes from cells, classes
    union all
    select 'commercial', cells.com, classes.com from cells, classes
)
select side, on_cells, over_classes
from sides
where abs(on_cells - over_classes) > 1e-6 * greatest(abs(on_cells), abs(over_classes), 1)
{% endcall %}
