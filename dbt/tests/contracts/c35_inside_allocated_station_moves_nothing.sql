-- Contract C35 (governance/check_contracts.py), the second half of _exact_ok: a 1 km mesh whose every 500 m child lies wholly in the station the
-- register allocation chose moves nothing. The capacity moved over that class, residential and commercial in absolute value and summed, is at most
-- 1e-3 kW, absolute, as C35 says: a tolerance relative to the national total would hide a planted 5 kW. Returns the class with what it moved.
-- PENDING until migrate_031 (macros/contract_gates.sql).
{% call pgdt_pending_until('031', pgdt_migrate_031_relations()) %}
select coalesce(sum(abs(pv_res_moved) + abs(pv_com_moved)), 0) as moved_kw
from {{ source('grid', 'pv_rollup_movement') }}
where class = 'not straddling: every child cell lies wholly in the old station'
having coalesce(sum(abs(pv_res_moved) + abs(pv_com_moved)), 0) > 1e-3
{% endcall %}
