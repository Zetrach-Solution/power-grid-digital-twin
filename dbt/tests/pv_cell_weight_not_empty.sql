-- A model that built zero rows passes every not_null test. This returns one row when the model is empty.
select 'pv_cell_weight' as model
where not exists (select 1 from {{ ref('pv_cell_weight') }})
