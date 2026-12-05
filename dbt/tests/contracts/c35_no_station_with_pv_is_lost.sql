-- Contract C35: no station is lost. Every station with PV in canonical.substation_pv (the register allocation the engine reads) has PV in the
-- area-weighted roll-up, grid.substation_pv_area_weighted, under the same utility and station id. Every row returned is a lost station.
-- PENDING until migrate_031 (macros/contract_gates.sql).
{% call pgdt_pending_until('031', pgdt_migrate_031_relations()) %}
select p.utility, p.station_id, p.pv_total_kw
from {{ source('canonical', 'substation_pv') }} p
where coalesce(p.pv_total_kw, 0) > 0
  and not exists (
      select 1
      from {{ source('grid', 'substation_pv_area_weighted') }} w
      where w.utility = p.utility and w.station_id = p.station_id and w.pv_total_kw > 0
  )
{% endcall %}
