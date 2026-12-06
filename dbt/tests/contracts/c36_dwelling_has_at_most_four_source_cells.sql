-- Contract C36: a 500 m dwelling cell sums at most four cells of 250 m. A row is returned per cell with n_source_cells over 4. PENDING until migrate_032 is applied and
-- the loader has run (macros/contract_gates.sql).
{% call pgdt_pending_until('032', pgdt_migrate_032_relations(), pgdt_migrate_032_ready()) %}
select mesh_code, n_source_cells
from {{ source('grid_features', 'feature_dwelling_500m') }}
where n_source_cells > 4
{% endcall %}
