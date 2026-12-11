-- singular: a conservation sum over three relations with a 100 kW tolerance; no generic test sums across relations.
-- Total PV is conserved: station sums equal mesh sums. The allocation covers every mesh, so the
-- builder's own acceptance check expects equality; the tolerance (100 kW = 0.1 MW) covers the
-- 0.1 kW rounding of every station row. Any row returned is a breach.
with st as (
    select sum(pv_res_kw) as res, sum(pv_com_kw) as com from {{ ref('substation_pv') }}
), mesh as (
    select (select sum(pv_res_kw) from {{ ref('pv_mesh_1km') }})     as res,
           (select sum(pv_com_kw) from {{ source('public_data', 'pv_com_mesh_1km') }}) as com
)
select st.res as station_res_kw, mesh.res as mesh_res_kw, st.com as station_com_kw, mesh.com as mesh_com_kw
from st, mesh
where abs(st.res - mesh.res) > 100 or abs(st.com - mesh.com) > 100
