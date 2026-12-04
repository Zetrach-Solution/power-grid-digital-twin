\pset format unaligned
\pset tuples_only on
SELECT 'lab_data.pv_regional_gen', count(*), md5(string_agg(t::text, E'\n' ORDER BY t::text)) FROM lab_data.pv_regional_gen t
UNION ALL SELECT 'public_data.pv_curtailment_fy2024', count(*), md5(string_agg(t::text, E'\n' ORDER BY t::text)) FROM public_data.pv_curtailment_fy2024 t
UNION ALL SELECT 'lab_data.substation_master', count(*), md5(string_agg(t::text, E'\n' ORDER BY t::text)) FROM lab_data.substation_master t
UNION ALL SELECT 'public_data.census_mesh_1km', count(*), md5(string_agg(t::text, E'\n' ORDER BY t::text)) FROM public_data.census_mesh_1km t
UNION ALL SELECT 'public_data.econ_census_mesh_1km', count(*), md5(string_agg(t::text, E'\n' ORDER BY t::text)) FROM public_data.econ_census_mesh_1km t
UNION ALL SELECT 'canonical.substation_pv', count(*), md5(string_agg(t::text, E'\n' ORDER BY t::text)) FROM canonical.substation_pv t
UNION ALL SELECT 'canonical.mesh_substation_allocation', count(*), md5(string_agg(t::text, E'\n' ORDER BY t::text)) FROM canonical.mesh_substation_allocation t
UNION ALL SELECT 'canonical.haihen_roster', count(*), md5(string_agg(t::text, E'\n' ORDER BY t::text)) FROM canonical.haihen_roster t
UNION ALL SELECT 'public_data.pv_mesh_1km', count(*), md5(string_agg(t::text, E'\n' ORDER BY t::text)) FROM public_data.pv_mesh_1km t
UNION ALL SELECT 'public_data.pv_com_mesh_1km', count(*), md5(string_agg(t::text, E'\n' ORDER BY t::text)) FROM public_data.pv_com_mesh_1km t
UNION ALL SELECT 'public_data.climate_mesh_1km', count(*), md5(string_agg(t::text, E'\n' ORDER BY t::text)) FROM public_data.climate_mesh_1km t
UNION ALL SELECT 'public_data.landuse_mesh_1km (EXPECTED TO CHANGE)', count(*), md5(string_agg(t::text, E'\n' ORDER BY t::text)) FROM public_data.landuse_mesh_1km t
UNION ALL SELECT 'public_data.census_dwelling_mesh_1km (whole table; total_hh changes)', count(*), md5(string_agg(t::text, E'\n' ORDER BY t::text)) FROM public_data.census_dwelling_mesh_1km t
UNION ALL SELECT 'census_dwelling_mesh_1km.detached_hh ONLY (must not change)', count(*), md5(string_agg(mesh_1km || ':' || coalesce(detached_hh::text, 'NULL'), ',' ORDER BY mesh_1km)) FROM public_data.census_dwelling_mesh_1km;
