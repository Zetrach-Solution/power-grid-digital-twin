-- The last guard of step 5 of db/migrate_031_grid_pv_capacity.sql, with the migration's tolerance: a 1 km mesh whose children lie wholly in the station
-- the register allocation chose must move nothing. If it does, the roll-up and the register allocation disagree for a reason the classes do not name.
-- Returns that class's row when its residential or commercial moved capacity is above 1e-6 of its capacity (or of 1 kW, whichever is larger).
select class, pv_res_kw, pv_res_moved, pv_com_kw, pv_com_moved
from {{ ref('pv_rollup_movement') }}
where class = 'not straddling: every child cell lies wholly in the old station'
  and (abs(pv_res_moved) > 1e-6 * greatest(pv_res_kw, 1) or abs(pv_com_moved) > 1e-6 * greatest(pv_com_kw, 1))
