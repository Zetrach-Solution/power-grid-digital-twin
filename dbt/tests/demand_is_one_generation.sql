-- singular: it returns each distinct other generation and a row for an empty relation; expression_is_true would return every row and pass when empty.
-- canonical.demand holds one generation of the estimate, stage2_pvaware, and no other (formerly contract C3). A second generation in the decision layer was the
-- mixed-year accident of 2026-07-20, which left the map and the headroom on a world a year old. The generation is the run id's part before _fy2024.
-- Returns each other generation found, and a row when the table is empty.
with g as (
    select distinct split_part(run_id, '_fy2024', 1) as generation
    from {{ source('canonical_checks', 'v_demand_values') }}
)
select generation from g where generation is distinct from 'stage2_pvaware'
union all
select '(no rows)' where not exists (select 1 from g)
