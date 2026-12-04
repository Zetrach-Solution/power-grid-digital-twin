-- A model that built zero rows passes every not_null test. This returns one row when the model is empty.
select 'mesh_city_map' as model
where not exists (select 1 from {{ ref('mesh_city_map') }})
