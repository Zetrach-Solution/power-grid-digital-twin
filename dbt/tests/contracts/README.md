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

## C36: the grid feature tables

The grid feature tables (migrate_032, IWA-154, grid step 2) put the public covariates on the 500 m cell, each row labelled with where its value came from
(`native_resolution`, `derivation`). They are feature tables only: nothing reads them. The tests check that each table holds the pair its source implies, that no
weighted mean is undefined, that the census totals equal the 1 km table's (recomputed from the tables, not read from the loader's report), that the climate values
are exactly the parent's, that land use and dwellings are not doubled, and that the loader's report equals the tables. The thresholds: 1e-6 of the 1 km sum and of 1
at least for the census totals, 1e-9 for the land-use classes against `n100`, a bound of 0 rows for an undefined weighted mean, at most 25 cells of 100 m and at
most 4 cells of 250 m per 500 m cell. C36 is not in `governance/check_contracts.py`.

| what holds | test file | fails (returns a row) when |
|---|---|---|
| every table holds the provenance pair its source implies | `c36_feature_tables_carry_their_provenance.sql` | per table, it has zero rows, or any row whose `(native_resolution, derivation)` is not 250m/nested_sum (dwelling), 100m/nested_sum (landuse), 1km/equal_split (census) or 1km/replicated (climate) |
| no weighted mean is undefined | `c36_no_undefined_weighted_mean.sql` | the rows with derivation `undefined_zero_weight` over the four tables are more than the bound 0 |
| the census conserves the 1 km totals | `c36_census_conserves_the_1km_totals.sql` | per measure (population, households), `abs(500 m sum - 1 km sum) > 1e-6 * greatest(1 km sum, 1)`, the 1 km sum over the meshes with a child in `grid.cell_500m` (`left(mesh_code, 8)`) |
| the climate copies the parent | `c36_climate_copies_the_parent.sql` | a 500 m row has any of the five values `IS DISTINCT FROM` its 1 km parent's `::float8` |
| land use is not doubled | `c36_landuse_is_not_doubled.sql` | `n100 > 25`, or `n100 <> n_source_cells`, or `abs(sum of the 12 classes - n100) > 1e-9` |
| a dwelling cell has at most four source cells | `c36_dwelling_has_at_most_four_source_cells.sql` | `n_source_cells > 4` |
| the loader's report equals the tables | `c36_loader_report_equals_the_tables.sql` | per table, the report row `rows_<dwelling\|landuse\|census\|climate>` is missing, or its `trunc(value)` is unequal to the table's row count |
| PENDING until migrate_032 is applied and the loader has run | every test, through `pgdt_pending_until` in `macros/contract_gates.sql` | never while none of migrate_032's five relations exists, or while `grid.feature_report` does not hold exactly one `'loaded'` row (no row, and the log says PENDING); a row per missing relation when some exist and others do not |

- **PENDING** has two parts. The catalogue tells whether the migration is applied: the five relations migrate_032 created (`grid.feature_dwelling_500m`,
  `feature_landuse_500m`, `feature_census_500m`, `feature_climate_500m`, `feature_report`) are looked for through `adapter.get_relation`. The migration makes
  them empty, so the gate also runs a readiness query at execute time, `select 1 from grid.feature_report where item = 'loaded' having count(*) = 1`: the loader
  (`dt/grid/features.py --apply`) writes that row last.
