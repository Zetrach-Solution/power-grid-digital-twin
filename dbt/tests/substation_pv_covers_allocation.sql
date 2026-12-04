-- Every station in the allocation has a row, and no row is for a station outside it.
with missing as (
    select distinct utility, station_id from {{ source('canonical', 'mesh_substation_allocation') }}
    except
    select utility, station_id from {{ ref('substation_pv') }}
), extra as (
    select utility, station_id from {{ ref('substation_pv') }}
    except
    select distinct utility, station_id from {{ source('canonical', 'mesh_substation_allocation') }}
)
select 'missing' as problem, utility, station_id from missing
union all
select 'extra', utility, station_id from extra
