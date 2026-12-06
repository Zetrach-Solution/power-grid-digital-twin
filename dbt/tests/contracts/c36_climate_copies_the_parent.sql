-- Contract C36: a 500 m climate value is exactly its 1 km parent's (an intensive value is copied, never divided). A row is returned per 500 m cell, joined to its parent
-- by left(mesh_code, 8), whose any of the five values is distinct from the parent's cast to float8. PENDING until migrate_032 is applied and the loader has run
-- (macros/contract_gates.sql).
{% call pgdt_pending_until('032', pgdt_migrate_032_relations(), pgdt_migrate_032_ready()) %}
select f.mesh_code, c.mesh_1km
from {{ source('grid_features', 'feature_climate_500m') }} f
join {{ source('public_data_climate', 'climate_mesh_1km') }} c on c.mesh_1km = left(f.mesh_code, 8)
where f.solar_annual_mj is distinct from c.solar_annual_mj::float8
   or f.temp_annual_c is distinct from c.temp_annual_c::float8
   or f.temp_aug_c is distinct from c.temp_aug_c::float8
   or f.temp_jan_c is distinct from c.temp_jan_c::float8
   or f.snow_max_cm is distinct from c.snow_max_cm::float8
{% endcall %}
