-- singular: per-area aggregates (a sum within 1e-9 of one, counts of shares out of range or mislabelled); expression_is_true is row-wise and does not group.
-- The shares are the cells' parts of their area's capacity, so in every area that has any capacity they add up to 1, each lies in [0, 1], and the label
-- says the share is defined. In an area with none, no share is defined and the label says so. The 1e-9 is the tolerance the migration's own guard gives
-- the station shares built beside these (db/migrate_033_pv_weights.sql, step 5). Any row returned is an area that breaks one of the three.
select utility_area,
       sum(w_cell) as sum_w_cell,
       count(*) filter (where w_cell < 0 or w_cell > 1) as out_of_range,
       count(*) filter (where (w_cell is null) <> (derivation = 'undefined_zero_weight')) as label_disagrees
from {{ ref('pv_cell_weight') }}
group by utility_area
having (sum(w_cell) is not null and abs(sum(w_cell) - 1) > 1e-9)
    or (sum(w_cell) is null and sum(cap_kw) > 0)
    or count(*) filter (where w_cell < 0 or w_cell > 1) > 0
    or count(*) filter (where (w_cell is null) <> (derivation = 'undefined_zero_weight')) > 0
