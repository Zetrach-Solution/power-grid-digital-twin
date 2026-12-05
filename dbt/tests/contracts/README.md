# The data tests that take over contracts

Each test here holds a contract as a dbt singular test on sources, under the contract's id (`c35_*` is contract C35): a row returned is a
predicate that does not hold. The gates workflow's database job runs them beside the contracts of `governance/check_contracts.py`, on the same
database, as `dbt test --target ci --select path:tests/contracts` (RUNBOOK, "dbt's tests beside the contracts"). A contract and the tests that take
it over give their verdicts in the same CI run; once both verdicts are seen to agree, the contract leaves the runner and the tests are its only form.

The tests read sources, never `ref()`: the ci target builds nothing, so its schema holds no model.

## C35: the area-weighted PV roll-up on the 500 m grid

The area-weighted PV roll-up on the 500 m grid (migrate_031, IWA-154, decision 0019 phase 1) conserves capacity, loses no station, and moves
nothing for a mesh that lies wholly in the station the old allocation chose. It is a comparison only: `canonical.substation_pv` is unchanged and no
estimate reads the grid relations. The tests recompute the totals from the cells and the roll-up themselves, so a report that disagrees with them
fails. The thresholds: 1e-6 of the larger side and of 1 kW at least for the three conservations, and 1e-3 kW absolute for the class that must move
nothing (a tolerance relative to the national total would hide a planted 5 kW). C35 is not in `governance/check_contracts.py`.

| what holds | test file | fails (returns a row) when |
|---|---|---|
| the four report totals C35 is judged by are there, once each | `c35_report_has_the_totals_it_is_judged_by.sql` | an item of `uncovered_cells`, `mesh_1km_total`, `no_registry_child`, `raw_area_border_loss` in `grid.pv_rollup_report` has `count(*) <> 1`, or a null `pv_res_kw` or `pv_com_kw` |
| the equal split conserves capacity | `c35_split_conserves_capacity.sql` | per side, `mesh_1km_total - no_registry_child` is null, or `abs(that - sum(grid.pv_capacity_cell)) > 1e-6 * greatest(abs(that), abs(sum), 1)` |
| the normalised roll-up conserves capacity | `c35_rollup_conserves_capacity.sql` | per side, `sum(grid.pv_capacity_cell) - uncovered_cells` is null, or `abs(that - sum(grid.substation_pv_area_weighted)) > 1e-6 * greatest(abs(that), abs(sum), 1)` |
| the movement classes are the whole | `c35_movement_classes_are_the_whole.sql` | per side, `abs(sum(grid.pv_capacity_cell) - sum(grid.pv_rollup_movement)) > 1e-6 * greatest(abs(a), abs(b), 1)` |
| no station with PV is lost | `c35_no_station_with_pv_is_lost.sql` | a row of `canonical.substation_pv` with `coalesce(pv_total_kw, 0) > 0` has no row of `grid.substation_pv_area_weighted` with the same `utility` and `station_id` and `pv_total_kw > 0` |
| the class wholly inside the allocated station is not empty | `c35_inside_allocated_station_class_is_not_empty.sql` | over the class `not straddling: every child cell lies wholly in the old station`, `coalesce(sum(meshes), 0) <= 0` |
| that class moves nothing | `c35_inside_allocated_station_moves_nothing.sql` | over that class, `coalesce(sum(abs(pv_res_moved) + abs(pv_com_moved)), 0) > 1e-3` (kW, absolute) |
| PENDING until migrate_031 | every test, through `pgdt_pending_until` in `macros/contract_gates.sql` | never while none of migrate_031's four grid relations exists (no row, and the log says PENDING); a row per missing relation when some exist and others do not |

The raw-area border loss (`raw_area_border_loss`) and the capacity moved by class (`grid.pv_rollup_movement`) are diagnostics, not predicates: the
report test requires the border loss's row, and no test bounds either.

- **PENDING** is told by the catalogue, not by `metadata.schema_migrations`, which `dbt_runner` cannot read: the tests ask whether the four
  relations migrate_031 created (`grid.pv_capacity_cell`, `grid.substation_pv_area_weighted`, `grid.pv_rollup_report`,
  `grid.pv_rollup_movement`) exist, through `adapter.get_relation`. All four there: the tests run. None: PENDING. Some: the tests fail and name
  the missing ones.
- **A report total held twice** fails the report test. `grid.pv_rollup_report` is a view over the model `pv_rollup_report`, whose key is unique by
  its own test, so this cannot happen without another test failing too.
