# Changelog: estimate

The estimate: the engine's hourly net flow, demand and PV per distribution substation, FY2024, persisted in
`lab_data.estimated_demand`. One entry per release, newest first (Keep a Changelog 1.1.0, decision 0026). The version is the
tag `estimate-X.Y.Z`; no file and no table carries a version in its name.

## [Unreleased]

The estimate stored in the development database (`pgdt-db`) today. It is **not** `estimate-0.6.5`: the Validator compared
the two on 2026-10-16, read-only, and their values differ. No version is named until the causes are attributed.

### Run ids
The stored FY2024 estimate is exactly one run per area. Consumers read these run ids and stop on any other:

| area | run id |
|---|---|
| HOKKAIDO | `stage2_pvaware_fy2024_hokkaido` |
| TOHOKU | `stage2_pvaware_fy2024_tohoku` |
| TEPCO | `stage2_pvaware_fy2024_tepco` |
| CHUBU | `stage2_pvaware_fy2024_chubu` |
| HOKURIKU | `stage2_pvaware_fy2024_hokuriku` |
| KANSAI | `stage2_pvaware_fy2024_kansai` |
| CHUGOKU | `stage2_pvaware_fy2024_chugoku` |
| SHIKOKU | `stage2_pvaware_fy2024_shikoku` |
| KYUSHU | `stage2_pvaware_fy2024_kyushu` |
| OKINAWA | `stage2_pvaware_fy2024_okinawa` |

The table's primary key does not include `run_id`. A second run written into it would be double-counted by any reader that
does not filter on these ids.

### Baseline
`estimate-0.6.5`, the estimate behind Paper A, held in the frozen database (the frozen baseline).

### Changed against the baseline
- **Unchanged:** rows, station sets, run ids and column types, in all ten areas.
- **Changed:** the values, in all ten areas; no area is bit-identical.
  - In eight areas, the demand sums differ at the level of thousandths of a percent, and PV is unchanged.
  - **KANSAI:** net and gross demand differ materially; PV differs slightly.
  - **OKINAWA:** net and gross demand differ materially, and PV is unchanged.
- **Causes:** not established. The Okinawa difference is consistent with the retirement of the Okinawa official-load anchor
  after the freeze (C17a; `docs/REJECTED.md`), but that has not been shown. Attribution is the next step, and the version is
  named from it under decision 0026.

### Known issue: hours of negative total demand
The stored estimate has hours in which total demand (gross) is below zero, at some substations in every area; the share
differs widely between areas. The counts, on the register basis, are generated as `quality.negative_gross.register` in `docs/key_numbers.json` once
that key lands; they are not copied here. Total demand cannot be negative. PV is already added back, and PV is not the main cause: in the measured layer z1 the
share holds at a steady baseline through every night hour, when there is no PV, and many of these hours have no PV at all
(more than a third of them in z1, most of them in the model layer z2). In z1 the share rises above that baseline at midday,
so part of its daytime excess may be PV that the estimate does not capture.

The mechanism, by layer (the Validator's read-only diagnosis, 2026-10-16):
- **Measured layers (z1, z1s):** the substation's measured flow enters the estimate with its sign, so a flow that reverses at a
  generation- or transfer-like node reverses in the estimate. The gates admit a series on its annual mean measured flow (above 0.5 MW) and that mean's ratio to the
  station's level (inside `Z1_GATE` for z1, up to 4 for z1s); nothing tests the sign of individual hours.
- **Model layer (z2):** the hourly shape is taken from the nearest measured stations in covariate space (sector mix and PV density, not
  geographic distance), and a negative shape is carried over to the
  receiving substation, scaled to its level. This is consistent with the data, including the pattern across areas, but not
  shown, because the donor stations are not stored in the estimate.
- **Reading:** embedded generation other than PV is the natural reading. It has not been checked against a generator register.

The frozen database (the frozen baseline) shares it, with almost the same counts by layer. The method is frozen: the issue is counted,
not corrected. Pages that show the hourly series state it in words rather than altering any value.

### Evidence
- **Engine code:** main's engine reproduces the engine of 2026-08-01 (426f5d0, the first commit with the engine under `dt/`) on
  today's database to floating-point noise, in all ten areas, once stations are aligned by label rather than by row order
  (`governance/engine_equivalence.py`, the Validator, 2026-10-16). The tool's own positional mode reports a difference,
  because the station order changed in four areas. `estimate-0.6.5` itself cannot be run by that tool, because
  its tree predates the `dt/` package. This is code equivalence, not a claim that the stored estimate equals a recomputation.
- The per-area deltas, with their denominators, are in the Validator's comparison of 2026-10-16
  (`PGDT_state/validator/estimate_baseline_check_2026-10-16.md` and its script `estimate_checksum.py`, outside the repository). They are measurements, not published figures, and are not copied here.
- `governance/golden.py --check` passed the same day: the stored state matches its golden reference.
- `docs/key_numbers.json` is generated from the live database, so the published figures describe this [Unreleased] estimate, not
  `estimate-0.6.5`. The version, once named, names that basis.

## [estimate-0.6.5] - never released

The estimate behind Paper A ("v6.5"). It was never released, and its tag is on the same commit as the local tag
`freeze-v65-paperA` (decision 0026, amended 2026-10-10). Its values are those in the frozen baseline.

### Reproduction
The values in the frozen baseline were made with the level closure factor `PLOAD_SCALE`. The frozen workspace
(`202607_PowerGridDT_freeze_v65`) does not carry it: its level files predate d95d4ea, the commit that put the factor into code.
Run as handed over, the frozen workspace therefore does not reproduce this database. Its measured layer z1 matches, but the
z1s and z2 levels come out low by that factor in nine areas, up to a small residual that is not yet explained. The Validator showed this read-only on 2026-10-16 and 2026-10-17
(the frozen engine on the frozen workspace's own level files against the frozen baseline, all ten areas). Okinawa also
differs and does not follow the factor; its cause is not established here.

The factor is a derived quantity: main computes it on every run and records it in `artifacts/calibration/v6_5.json` (the value meant here is the one
recorded there at 66e2e8b). It is
not copied here, and it must not be configured into the frozen workspace. Running the frozen engine with levels that include the
recorded factor is expected to remove the difference in z1s and z2; this has not been run. The evidence is in the Validator's note
(`PGDT_state/validator/engine_equivalence_2026-10-16.md`, section 7, outside the repository).
