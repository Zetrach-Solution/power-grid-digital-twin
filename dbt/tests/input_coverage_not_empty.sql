-- An empty model would still clear every not_null test, so this returns one row when the model is empty.
select 'input_coverage' as model
where not exists (select 1 from {{ ref('input_coverage') }})
