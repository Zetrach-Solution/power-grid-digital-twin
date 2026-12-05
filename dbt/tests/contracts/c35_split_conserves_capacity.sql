-- Contract C35 (governance/check_contracts.py), _split_ok: the equal split of each 1 km mesh over its 500 m children conserves the capacity. The input
-- less the mass with no registry child (grid.pv_rollup_report, items mesh_1km_total and no_registry_child) equals the capacity on the cells, recomputed
-- from grid.pv_capacity_cell, so a report that disagrees with the cells cannot pass. Residential and commercial apart, with C35's own tolerance (_close):
-- 1e-6 of the larger side, and of 1 kW at least. A missing total returns its side, as it sets _split_ok false in C35. PENDING until migrate_031
-- (macros/contract_gates.sql).
{% call pgdt_pending_until('031', pgdt_migrate_031_relations()) %}
with report as (
    select max(pv_res_kw) filter (where item = 'mesh_1km_total') - max(pv_res_kw) filter (where item = 'no_registry_child') as res,
           max(pv_com_kw) filter (where item = 'mesh_1km_total') - max(pv_com_kw) filter (where item = 'no_registry_child') as com
    from {{ source('grid', 'pv_rollup_report') }}
),
cells as (
    select coalesce(sum(pv_res_kw), 0) as res, coalesce(sum(pv_com_kw), 0) as com
    from {{ source('grid', 'pv_capacity_cell') }}
),
sides as (
    select 'residential' as side, report.res as input_less_childless, cells.res as on_cells from report, cells
    union all
    select 'commercial', report.com, cells.com from report, cells
)
select side, input_less_childless, on_cells
from sides
where input_less_childless is null
   or abs(input_less_childless - on_cells) > 1e-6 * greatest(abs(input_less_childless), abs(on_cells), 1)
{% endcall %}
