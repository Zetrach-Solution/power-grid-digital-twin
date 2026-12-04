-- A model that built zero rows passes every not_null test. This returns one row when the model is empty.
select 'substation_pv_area_weighted' as model
where not exists (select 1 from {{ ref('substation_pv_area_weighted') }})
