-- A class is one of the five labels step 4 of db/migrate_031_grid_pv_capacity.sql writes, word for word, because contract C35's tests (tests/contracts/) read one of them by name.
-- Any row returned is a class that is not one of them. A class with no mesh has no row, in the migration as here, so the five are not all required.
-- A singular test rather than accepted_values in schema.yml: one label holds an apostrophe, which accepted_values would put into its SQL unescaped.
select class
from {{ ref('pv_rollup_movement') }}
where class not in ('not in the old allocation',
                    'straddling',
                    'not straddling: the old station is not the children''s main station',
                    'not straddling: a child cell is shared with another station',
                    'not straddling: every child cell lies wholly in the old station')
