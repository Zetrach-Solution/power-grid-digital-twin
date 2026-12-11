-- singular: an anti-join both ways, which reports a null or repeated cell; dbt_utils.equality compares by EXCEPT, which merges them, so it can pass where this fails.
-- The guard of db/migrate_027_grid_crosswalks.sql: every cell of the grid has a utility area, and every row is a cell of the grid. Any row returned is a
-- cell on one side only, `side` naming the side it is on. With the key unique (the model's unique_combination_of_columns test in models/schema.yml) this is one row per cell.
select 'grid only' as side, c.mesh_code
from {{ source('grid', 'cell_500m') }} c
where not exists (select 1 from {{ ref('crosswalk_utility_area') }} u where u.mesh_code = c.mesh_code)
union all
select 'model only' as side, u.mesh_code
from {{ ref('crosswalk_utility_area') }} u
where not exists (select 1 from {{ source('grid', 'cell_500m') }} c where c.mesh_code = u.mesh_code)
