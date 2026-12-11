-- Contract C14: the station-count ladder's order (docs/DATA_CONTRACT.md section 2). The register's distribution substations (node_type 'haihen') are at
-- least the stations the estimate holds (distinct utility:station_id), and those are at least the stations of the decision layer (distinct node_id of
-- canonical.demand, read through the view v_demand_values, which holds every row of it). Returns the three counts when the order does not hold.
-- C14's two other parts are not here: the decision layer equals the T1, T2 and T3 stations together (the tier is withheld from dbt's role, migrate_065),
-- and no station is dropped for an empty name key (governance/empty_key_ledger.txt, judged in Python): tests/contracts/README.md, C14.
with rungs as (
    select (select count(*) from {{ source('estimates', 'substation_master') }} where node_type = 'haihen') as register,
           (select count(distinct utility || ':' || station_id) from {{ source('estimates', 'estimated_demand_fy2024') }}) as estimate,
           (select count(distinct node_id) from {{ source('canonical_checks', 'v_demand_values') }}) as decision_layer
)
select register, estimate, decision_layer
from rungs
where not (register >= estimate and estimate >= decision_layer)
