-- Contract C36: land use is not doubled. A 500 m cell holds at most 25 cells of 100 m, its n100 is the count of source cells, and its twelve classes sum to n100.
-- A row is returned per cell with n100 over 25, or n100 differing from n_source_cells, or classes differing from n100 by more than 1e-9. PENDING until migrate_032 is
-- applied and the loader has run (macros/contract_gates.sql).
{% call pgdt_pending_until('032', pgdt_migrate_032_relations(), pgdt_migrate_032_ready()) %}
select mesh_code, n100, n_source_cells,
       paddy + agri + forest + waste + building + road + rail + other + water + beach + sea + golf as n_classes
from {{ source('grid_features', 'feature_landuse_500m') }}
where n100 > 25
   or n100 <> n_source_cells
   or abs(paddy + agri + forest + waste + building + road + rail + other + water + beach + sea + golf - n100) > 1e-9
{% endcall %}
