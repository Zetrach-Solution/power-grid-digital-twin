-- A model that built zero rows passes every not_null test, and the migration stops when the decomposition is empty (step 5 of
-- db/migrate_031_grid_pv_capacity.sql). This returns one row when the model is empty.
select 'pv_rollup_movement' as model
where not exists (select 1 from {{ ref('pv_rollup_movement') }})
