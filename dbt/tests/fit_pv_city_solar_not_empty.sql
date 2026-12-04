-- A model that built zero rows passes every not_null test. This returns one row when the model is empty.
select 'fit_pv_city_solar' as model
where not exists (select 1 from {{ ref('fit_pv_city_solar') }})
