-- singular: tolerance comparisons (1e-6 relative) between sums of different rows of the model; expression_is_true is row-wise.
-- The first two guards of step 5 of db/migrate_031_grid_pv_capacity.sql, on the model's own totals, with the migration's tolerance of 1e-6 relative:
-- the equal split conserves the capacity (the input less the meshes with no 500 m child is what lands on the cells), and the normalised roll-up conserves
-- a cell's value (what lands on the cells less the cells no service area touches is what is rolled up). Any row returned is a check that does not hold,
-- with both sides, residential and commercial apart. A missing total is has_every_total's finding, not this one's.
with t as (
    select item, pv_res_kw, pv_com_kw from {{ ref('pv_rollup_report') }}
),
checks as (
    select 'the equal split conserves the capacity, residential' as check_name,
           i.pv_res_kw - l.pv_res_kw as expected, c.pv_res_kw as found, i.pv_res_kw as scale
    from t i, t l, t c where i.item = 'mesh_1km_total' and l.item = 'no_registry_child' and c.item = 'on_cells'
    union all
    select 'the equal split conserves the capacity, commercial', i.pv_com_kw - l.pv_com_kw, c.pv_com_kw, i.pv_com_kw
    from t i, t l, t c where i.item = 'mesh_1km_total' and l.item = 'no_registry_child' and c.item = 'on_cells'
    union all
    select 'the normalised roll-up conserves a cell''s value, residential', c.pv_res_kw - u.pv_res_kw, n.pv_res_kw, c.pv_res_kw
    from t c, t u, t n where c.item = 'on_cells' and u.item = 'uncovered_cells' and n.item = 'normalised_rollup'
    union all
    select 'the normalised roll-up conserves a cell''s value, commercial', c.pv_com_kw - u.pv_com_kw, n.pv_com_kw, c.pv_com_kw
    from t c, t u, t n where c.item = 'on_cells' and u.item = 'uncovered_cells' and n.item = 'normalised_rollup'
)
select check_name, expected, found
from checks
where abs(expected - found) > 1e-6 * scale
