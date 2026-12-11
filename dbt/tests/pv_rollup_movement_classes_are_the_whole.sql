-- singular: a conservation sum over two relations with a tolerance of 1e-6 relative; no generic test sums across relations.
-- The classes sum to the whole: every 1 km mesh with a 500 m child is in exactly one class, so the capacity over all classes is the capacity placed on
-- the cells (the dbt-built pv_capacity_cell), residential and commercial apart. The check contract C35 makes of grid.pv_rollup_movement
-- (tests/contracts/c35_movement_classes_are_the_whole.sql), with its tolerance of 1e-6 relative (of 1 kW at least). Returns a row for each
-- side that does not add up, with both totals.
with mv as (
    select coalesce(sum(pv_res_kw), 0) as res, coalesce(sum(pv_com_kw), 0) as com from {{ ref('pv_rollup_movement') }}
),
cells as (
    select coalesce(sum(pv_res_kw), 0) as res, coalesce(sum(pv_com_kw), 0) as com from {{ ref('pv_capacity_cell') }}
)
select 'residential' as side, mv.res as classes, cells.res as cells
from mv, cells where abs(mv.res - cells.res) > 1e-6 * greatest(abs(mv.res), abs(cells.res), 1)
union all
select 'commercial', mv.com, cells.com
from mv, cells where abs(mv.com - cells.com) > 1e-6 * greatest(abs(mv.com), abs(cells.com), 1)
