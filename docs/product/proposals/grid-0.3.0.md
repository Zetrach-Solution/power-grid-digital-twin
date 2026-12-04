# grid-0.3.0: scope, and what moves later

Product manager, 2026-10-17. First written as a list of candidates, before grid-0.2.0 shipped.
The Lead ruled on the scope on 2026-10-17, after the grid-0.2.0 tag; this file records that
ruling. Nothing here is promised to members, and no date is given. Platform's working plan is
`PGDT_state/platform/grid-0.3.0_slice_plan.md`.

## In grid-0.3.0, in this order

Fixes from the grid-0.2.0 consistency audit come first, before any item below.

| Order | Item | Conditions | Copy |
|---|---|---|---|
| 1 | Daily statistic options in the hourly lead view: highest net flow, lowest net flow, daily mean (the first was named peak forward flow until 2026-10-18) | "Daily mean" already ships in grid-0.2.0 through the day or hour toggle; it keeps that one wording and that one computation. The daily minimum is shown as net flow, never as demand: net flow below zero is a real quantity. The negative-demand note is on the same view, and no value is clipped (Lead, 2026-10-17) | `docs/product/copy/hourly-lead-view.md`, "Daily statistic" rows (final, 2026-10-17) |
| 2 | The register's municipality column and its sources table | One municipality per substation, from the municipality crosswalk: a column, not an aggregation unit, so no municipal total is shown. The sources table links to the data freshness page | `docs/product/copy/register.md` |
| 3 | Relative series panel: values relative to the annual mean, for cross-area comparison | The time series panel itself | `hourly-lead-view.md`, "Time series" rows |

## Moved to grid-0.4.0

| Item | Why it moves | First step |
|---|---|---|
| Municipality and prefecture as aggregation units in the hourly lead view | A municipal or prefectural total is a new kind of claim: a figure for an area the project has not reported before. It goes through the claims route | Design first, no code. Platform writes `PGDT_state/platform/grid-0.4.0_unit_aggregation_design.md`; the Validator reviews it. The design allocates each substation's series by the crosswalk's area-weighted overlap, with a conservation test (the units' totals add back to the substations' total), and words the municipal figure as an allocation, not a measurement. Each unit's sum is checked against the station-count ladder |
| Utility area borders as a toggle on the hourly lead view | The borders are a geometry step that comes with the unit level | With the units above |

## Out until a per-cell series exists as an estimate

| Item | Why |
|---|---|
| The 500 m cell as an aggregation unit | A cell's hourly value would be a share of a substation's series, not an estimate for the cell |
| Custom-area total: draw an area and total it | It is built from the same cells; its daily maximum or minimum must come from the area's own hourly series |

Their copy rows stay in `hourly-lead-view.md` ("Aggregation unit, options" and the "Custom-area
total" rows), unwired.

## Later slices of the grid-0.2.0 proposal, unchanged

| Item | Waits for |
|---|---|
| A shape-error grade per value (slice 3) | The Validator's definition, and a claims ruling |
| Export with stable ids and a licence; transmission topology (slice 4) | The licence (D52, the project lead's decision); the upstream-substation database check |
