-- The published flag of the run register points at the current generation only (formerly contract C5): a published run is a blind run (stage2_pvaware_fy2024_...)
-- or its reconciled version (v5r_reconciled_fy2024_...), so an older generation can never be the published one again. Returns each published run of another kind.
select run_id
from {{ source('canonical_checks', 'v_estimation_run_published') }}
where is_published
  and run_id not like 'stage2_pvaware_fy2024_%'
  and run_id not like 'v5r_reconciled_fy2024_%'
