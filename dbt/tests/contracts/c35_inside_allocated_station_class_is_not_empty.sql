-- Contract C35: the class of 1 km meshes whose every 500 m child lies wholly in the station the register allocation chose holds at least one
-- mesh (the sum of meshes over that class is above 0). An empty class proves nothing, so it fails, and the next test, that the class moves
-- nothing, would hold on it vacuously. PENDING until migrate_031 (macros/contract_gates.sql).
{% call pgdt_pending_until('031', pgdt_migrate_031_relations()) %}
select coalesce(sum(meshes), 0) as meshes
from {{ source('grid', 'pv_rollup_movement') }}
where class = 'not straddling: every child cell lies wholly in the old station'
having coalesce(sum(meshes), 0) <= 0
{% endcall %}
