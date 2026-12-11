-- singular: it requires each of seven values to be present; accepted_values only keeps other values out, and no generic test requires a value.
-- The migration writes seven totals, and contract C35's tests (tests/contracts/) and the migration's own guard read them by name, so a missing one is a broken report, not a
-- smaller one. accepted_values in schema.yml keeps out a name that is not one of them; this returns each of the seven the model lacks.
select e.item
from (values ('mesh_1km_total'), ('no_registry_child'), ('on_cells'), ('uncovered_cells'), ('normalised_rollup'), ('raw_area_rollup'),
             ('raw_area_border_loss')) as e(item)
where not exists (select 1 from {{ ref('pv_rollup_report') }} r where r.item = e.item)
