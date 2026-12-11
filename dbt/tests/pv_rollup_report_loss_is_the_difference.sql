-- singular: it compares one row with the difference of two other rows and fails when the row is missing; expression_is_true is row-wise.
-- The last total, raw_area_border_loss, is the normalised roll-up less the raw-area variant, residential and commercial apart, exactly: the model
-- subtracts the two rows it stores, as the migration subtracted its stored rows. Returns one row when the loss row is missing or is not exactly that
-- difference.
select 'raw_area_border_loss' as item
where not exists (
    select 1
    from {{ ref('pv_rollup_report') }} l
    join {{ ref('pv_rollup_report') }} n on n.item = 'normalised_rollup'
    join {{ ref('pv_rollup_report') }} r on r.item = 'raw_area_rollup'
    where l.item = 'raw_area_border_loss'
      and l.pv_res_kw = n.pv_res_kw - r.pv_res_kw
      and l.pv_com_kw = n.pv_com_kw - r.pv_com_kw
)
