-- Certified PV capacity behind each distribution substation (kW): the 1 km mesh PV (residential
-- dasymetric + commercial geocoded) rolled up to substations through the Voronoi allocation. The engine's PV input.
-- The one writer of these rows: canonical.substation_pv is a view over this model as the prod target builds it (migrate_070), which compared the two
-- exactly, as text, before the swap; the hand-run builder it replaced had the same SQL. Lands in its target's schema only (dbt_dev, or dbt_prod in the
-- Airflow DAG pgdt_dbt). A materialized view (models/schema.yml): a build refreshes it with its stored definition, so a change of this SQL takes a
-- migration (tests/unit/test_dbt_project.py). The residential PV is the model pv_mesh_1km, named by ref so dbt builds it first; as a materialized
-- view this one depends on it, so a migration that replaces that relation replaces this one with it.
-- Every sum adds exact numerics (the weight is double precision, so it is cast inside each sum: D49), so a sum does not depend on the order its rows
-- arrive in and a value on a rounding boundary cannot flip between two builds (tests/unit/test_substation_pv_sums.py).
select
    a.utility,
    a.station_id,
    round(coalesce(sum(r.pv_res_kw * a.weight::numeric), 0)::numeric, 1) as pv_res_kw,
    round(coalesce(sum(c.pv_com_kw * a.weight::numeric), 0)::numeric, 1) as pv_com_kw,
    round((coalesce(sum(r.pv_res_kw * a.weight::numeric), 0)
         + coalesce(sum(c.pv_com_kw * a.weight::numeric), 0))::numeric, 1) as pv_total_kw,
    count(c.mesh_1km) as n_com_mesh
from {{ source('canonical', 'mesh_substation_allocation') }} a
left join {{ ref('pv_mesh_1km') }}     r on r.mesh_1km = a.mesh_code
left join {{ source('public_data', 'pv_com_mesh_1km') }} c on c.mesh_1km = a.mesh_code
group by a.utility, a.station_id
