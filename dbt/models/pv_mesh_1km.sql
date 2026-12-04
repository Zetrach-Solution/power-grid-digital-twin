-- Residential PV (kW, certified under 10 kW) of each 1 km mesh cell: each city's total spread over its cells in proportion to the cell's detached houses (a rooftop
-- system is nearly always on a detached house; spreading by all households would send too much to blocks of flats). A city with no detached houses at all falls back to
-- its households, so the total is conserved. The one writer of these rows: public_data.pv_mesh_1km is a view over this model as the prod target builds it (migrate_066),
-- and method is the text every row of that table carried (macros/fit_labels.sql), so its readers keep the same four columns. Lands in its target's schema only (dbt_dev,
-- or dbt_prod in the Airflow DAG pgdt_dbt). A materialized view (models/schema.yml): a build refreshes it with its stored definition, so a change of this SQL takes a
-- migration (tests/unit/test_dbt_project.py). The models that read the residential PV name this model by ref, so dbt builds them after it.
with w as (
    select m.city_key, c.mesh_1km, coalesce(d.detached_hh, 0) as det, c.households as hh
    from {{ source('public_data_fit_census', 'census_mesh_1km') }} c
    join {{ ref('mesh_city_map') }} m on m.mesh_1km = c.mesh_1km
    left join {{ source('public_data_fit_census', 'census_dwelling_mesh_1km') }} d on d.mesh_1km = c.mesh_1km
    where c.households > 0
),
wc as (
    select *, sum(det) over (partition by city_key) as det_city, sum(hh) over (partition by city_key) as hh_city
    from w
),
alloc as (
    select city_key, mesh_1km,
           case when det_city > 0 then det::numeric / det_city
                else hh::numeric / nullif(hh_city, 0) end as share
    from wc
)
select a.mesh_1km,
       round((p.res_kw * a.share)::numeric, 2) as pv_res_kw,
       a.city_key,
       {{ fit_label('pv_mesh_1km_method') }}::text as method
from alloc a
join {{ ref('fit_pv_city_solar') }} p on p.city_key = a.city_key
where p.res_kw > 0 and a.share > 0
