# The data tests that take over contracts

Each test here restates a contract of `governance/check_contracts.py` as a dbt singular test on sources: a row returned is a predicate that does not
hold. The gates workflow's database job runs them beside the contracts, on the same database, as
`dbt test --target ci --select path:tests/contracts` (RUNBOOK, "dbt's tests beside the contracts"). A contract and the tests that replace it give
their verdicts in the same run; the contract is deleted in a later commit, once CI has shown both.

The tests read sources, never `ref()`: the ci target builds nothing, so its schema holds no model.

## C35: the area-weighted PV roll-up on the 500 m grid

C35 beside its tests until they have given the same verdict in CI. The thresholds are C35's own: its `_close`, 1e-6 of the larger side and of 1 kW
at least, for the three conservations, and 1e-3 kW absolute for the class that must move nothing.

| C35 predicate (`governance/check_contracts.py`) | test file | fails (returns a row) when |
|---|---|---|
| `_missing`: the four report totals C35 reads are there (`_rep`) | `c35_report_has_the_totals_it_is_judged_by.sql` | an item of `uncovered_cells`, `mesh_1km_total`, `no_registry_child`, `raw_area_border_loss` in `grid.pv_rollup_report` has `count(*) <> 1`, or a null `pv_res_kw` or `pv_com_kw` |
| `_split_ok`: the equal split conserves capacity | `c35_split_conserves_capacity.sql` | per side, `mesh_1km_total - no_registry_child` is null, or `abs(that - sum(grid.pv_capacity_cell)) > 1e-6 * greatest(abs(that), abs(sum), 1)` |
| `_roll_ok`: the normalised roll-up conserves capacity | `c35_rollup_conserves_capacity.sql` | per side, `sum(grid.pv_capacity_cell) - uncovered_cells` is null, or `abs(that - sum(grid.substation_pv_area_weighted)) > 1e-6 * greatest(abs(that), abs(sum), 1)` |
| `_mov_ok`: the movement classes are the whole | `c35_movement_classes_are_the_whole.sql` | per side, `abs(sum(grid.pv_capacity_cell) - sum(grid.pv_rollup_movement)) > 1e-6 * greatest(abs(a), abs(b), 1)` |
| `_stat_lost == "0"`: no station with PV is lost | `c35_no_station_with_pv_is_lost.sql` | a row of `canonical.substation_pv` with `coalesce(pv_total_kw, 0) > 0` has no row of `grid.substation_pv_area_weighted` with the same `utility` and `station_id` and `pv_total_kw > 0` (C35's own query) |
| `_exact_ok`, first half: `_n_exact > 0` | `c35_inside_allocated_station_class_is_not_empty.sql` | over the class `not straddling: every child cell lies wholly in the old station`, `coalesce(sum(meshes), 0) <= 0` |
| `_exact_ok`, second half: `_moved_exact <= 1e-3` | `c35_inside_allocated_station_moves_nothing.sql` | over that class, `coalesce(sum(abs(pv_res_moved) + abs(pv_com_moved)), 0) > 1e-3` (kW, absolute) |
| `_m031` false: PENDING | every test, through `pgdt_pending_until` in `macros/contract_gates.sql` | never while none of migrate_031's four grid relations exists (no row, and the log says PENDING); a row per missing relation when some exist and others do not |

The raw-area border loss and the moved capacity by class are diagnostics in C35's message, not predicates, and have no test.

Two differences, both stricter, none weaker:

- **PENDING** is told by the catalogue, not by `metadata.schema_migrations`, which `dbt_runner` cannot read. C35 asks whether migrate_031 is
  recorded; the tests ask whether the four relations it created (`grid.pv_capacity_cell`, `grid.substation_pv_area_weighted`,
  `grid.pv_rollup_report`, `grid.pv_rollup_movement`) exist, through `adapter.get_relation`. All four there: the tests run. None: PENDING. Some:
  the tests fail and name the missing ones, where C35 stops on the first query that reads one.
- **A report total held twice** fails the report test. C35 reads whichever row comes first. `grid.pv_rollup_report` is a view over the model
  `pv_rollup_report`, whose key is unique by its own test, so this cannot happen without another test failing too.

Measured offline before the first CI run, on 17 cases of a DuckDB fixture, with C35's predicates copied from the runner beside the tests rendered
through the gate. Four pass both: the clean fixture, a split off by 1e-7 relative, a class moving 0.0005 kW, and PENDING. Twelve planted faults
fail both, each on the test named above: each conservation broken by 1 kW, a split off by 1e-5 relative, a lost station, the class moving 0.002
and 5 kW, the empty class, a missing `raw_area_border_loss` or `mesh_1km_total`, a null `uncovered_cells`, and one grid relation dropped. The
duplicate total is the one case where they differ, as stated. The tests' first run on a database is CI's.
