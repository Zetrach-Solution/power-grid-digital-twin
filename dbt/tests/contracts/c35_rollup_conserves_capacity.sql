-- Contract C35 (governance/check_contracts.py), _roll_ok: the normalised roll-up to the service areas conserves a cell's value. The capacity on the
-- cells, recomputed from grid.pv_capacity_cell, less the cells no service area touches (grid.pv_rollup_report, item uncovered_cells) equals the
-- capacity rolled up, recomputed from grid.substation_pv_area_weighted. Residential and commercial apart, with C35's own tolerance (_close): 1e-6 of
-- the larger side, and of 1 kW at least. A missing total returns its side, as it sets _roll_ok false in C35. PENDING until migrate_031
-- (macros/contract_gates.sql).
{% call pgdt_pending_until('031', pgdt_migrate_031_relations()) %}
with cells as (
    select coalesce(sum(pv_res_kw), 0) as res, coalesce(sum(pv_com_kw), 0) as com
    from {{ source('grid', 'pv_capacity_cell') }}
),
uncovered as (
    select max(pv_res_kw) filter (where item = 'uncovered_cells') as res,
           max(pv_com_kw) filter (where item = 'uncovered_cells') as com
    from {{ source('grid', 'pv_rollup_report') }}
),
rolled as (
    select coalesce(sum(pv_res_kw), 0) as res, coalesce(sum(pv_com_kw), 0) as com
    from {{ source('grid', 'substation_pv_area_weighted') }}
),
sides as (
    select 'residential' as side, cells.res - uncovered.res as covered, rolled.res as rolled_up from cells, uncovered, rolled
    union all
    select 'commercial', cells.com - uncovered.com, rolled.com from cells, uncovered, rolled
)
select side, covered, rolled_up
from sides
where covered is null
   or abs(covered - rolled_up) > 1e-6 * greatest(abs(covered), abs(rolled_up), 1)
{% endcall %}
