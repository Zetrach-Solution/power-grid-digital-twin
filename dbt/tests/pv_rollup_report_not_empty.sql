-- A model that built zero rows passes every not_null test. This returns one row when the model is empty.
select 'pv_rollup_report' as model
where not exists (select 1 from {{ ref('pv_rollup_report') }})
