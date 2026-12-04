-- A model that built zero rows passes every not_null test. This returns one row when the model is empty.
select 'crosswalk_utility_area' as model
where not exists (select 1 from {{ ref('crosswalk_utility_area') }})
