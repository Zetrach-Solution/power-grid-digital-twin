# Information architecture: the grid workbench

*Product designer, 2026-10-22. Draft for grid-0.6.0, from the Lead's direction of the same day
(`PGDT_state/lead/direction_grid-0.6.0_ui_2026-10-22.md`) and the walks recorded in
`PGDT_state/design/references/NOTES.md`. It fixes names and structure so that the Product Engineer's `web/` scaffold can carry
them from the start. Wording on screen is the product manager's and the glossary's: every label below is a placeholder that names a
role, not a string.*

## 1. What changes, in one paragraph

grid-0.5.1 is five pages under a tab bar, and the last page leaves the product. grid-0.6.0 is **one application with a shell and
modules**. The shell holds what is global: the product, the period, the estimate run (internal builds only; a member sees no run), the language, the navigation. A module is a
route that does one job. The analysis modules (net-flow map, PV, later supply-demand balance and investment) share one layout of
four regions and one store, so a person who has learned one has learned all of them.

## 2. Shell

The shell is the Control frame, specified in `spec-shell-control.md`: eight fixed places (top bar with breadcrumb and search, scope bar, rail, map toolbar, map furniture, inspector, time panel,
status bar). What is global lives in the top bar and the status bar: the product, the **period** (the fiscal year today; a range later), the **run** (internal builds only; a member build has no run
control and shows no run, estimate version or build id anywhere, decision 0033), the language, the account (later), and the one-line estimate statement with its link to the method.
The rail holds the functions, in fixed slots with reserved places for later ones. No banner. Access control is the gateway's (decision 0033), not a visual device.

- **No external navigation inside the rail.** A link that leaves the product (a publisher's page, a licence) opens in a new tab and carries an "opens elsewhere" mark.

## 3. Modules and routes

One router, one URL space. Routes are paths; module state is in the query string (section 6.4).

| Route | Module | Group | Kind | Stage |
|---|---|---|---|---|
| `/` | Overview | (top) | landing | 0.6.0 |
| `/map` | Net-flow map | Analyse | analysis (four regions) | 0.6.0 |
| `/pv` | PV | Analyse | analysis (four regions): certified capacity map now, PV time series later | 0.6.0 (capacity), later (series) |
| `/balance` | Supply-demand balance | Analyse | analysis | later |
| `/investment` | Investment | Analyse | analysis | later |
| `/register` | Register | Look up | table | 0.6.0 |
| `/validation` | Validation account | Check | reading page | 0.6.0 |
| `/data` | Data and sources | Check | reading page: sources, dates, the way to the data platform | 0.6.0 |
| `/about` | About | Help | reading page: how to use, glossary | 0.6.0 |

- `/station/<code>` is **not a route**. A station is a selection (`selection.focus`); any analysis module and the register show it.
  A link to a station is a link to a module with `?st=<code>`.
- A module that is not built yet appears in the rail only when it has something to show. A greyed "later" item in a member-facing
  product reads as unfinished.
- The Overview, Register and reading pages are not analysis modules and do not carry the four regions. They share the shell, the
  type scale and the components.

## 4. The Overview

Its job: a first-time member sees what the product can do and where each thing lives, in five seconds.

- **Task cards, not a chart.** A grid of cards, each phrased as a job a member has ("find the substations where…", "compare areas
  through the year…", "see a typical day at one substation…", "check how far an estimate has been compared with measurements…",
  "see where certified PV capacity sits…", "get the data…"). Each card links to the module with a state already set, so it opens
  on the answer, not on a blank tool. Phrasing is the product manager's; these are role names.
- **Orientation strip** above the cards (the gridwatch pattern, in our terms): what this is in one sentence, the fiscal year, the run (internal builds only),
  one "checked" and one "built" date per source group. Figures come from `docs/key_numbers.json`; this document types none.
- **One recent-selection row** when the visitor has a station selected, so the Overview is also a way back.
- **Not here:** alert colours, live clocks, sync badges. The product shows a fixed year's estimate.

## 5. The four regions of an analysis module

Each region has **one role**. A control belongs to the region whose role it serves.

| Region | Role (one sentence) | Holds | Writes to the store |
|---|---|---|---|
| **Map** | Where: the spatial view of the chosen variable, and spatial selection | polygons, markers, legend, zoom | `selection`, map view |
| **Time** | When: the one place the time is set and read as a whole | the cursor, the range brush, play, resolution (hour or day), landmarks from the API | `cursor`, `range`, `resolution` |
| **Function** | What: which variable, which layers, which filters, which analysis | layer list, filters, "add series", analysis picker and its parameters | `layers`, `filters`, `series`, `analysis` |
| **Display** | The result for what is selected: series, charts, tables, details | series view, ranking, station card, analysis output | `selection` (a row or point is chosen), `range` (a chart is brushed) |

Layout at three widths (wireframes: `docs/design/wireframes/`):

- **Desktop (wide):** the left rail, then the Function panel (left of the map), the Map, the Display panel (right of the map), and the
  Time panel as a strip under the map and display. Function and Display panels are **resizable and collapsible**; with both collapsed
  the map fills the module. **The map is not always the biggest thing**: the person decides by dragging the splitters.
- **Tablet (1024):** the rail collapses to icons; the Function panel becomes a drawer opened from an icon; the Display panel docks
  below the map as a resizable sheet; the Time strip stays pinned.
- **Phone (375):** one region at a time. A segmented control at the bottom switches **Map, Time, Functions, Display**; the time cursor
  and the one value it carries stay pinned above it, so the person never loses "when".

Rules that apply to every region:

0. **Focus plus context (the detail window).** A chart in the Display region shows a *detail window* that holds the cursor: the day, or the week,
   that contains it. The window stays fixed while the cursor moves inside it, so a one-hour step moves the cursor line across the chart (about 14 px on a
   day window at desktop width) instead of redrawing the axis; the window moves only when the cursor leaves it. The Time region's brush strip is the
   context (the whole period). Charts **brush a range** but never set the cursor; only the Time region (and the keyboard, with it focused) sets the cursor. Test:
   one hour of cursor movement moves the chart's cursor line by at least 3 px, and the axis does not change.

1. A region never keeps a private copy of shared state. It reads the store and writes through an action.
2. **Hover is not state.** It highlights across regions (a hovered row lights its polygon) and writes nothing.
2b. **A ranking never leads with an ineligible station** (Lead's ruling, 2026-10-22). Any list sorted by a data value (a ranking by net flow, a register order) covers only the
   set the Validator names as eligible: no held-back station and no station flagged by the negative-demand check. Flagged stations stay findable through search and on the
   map, each with its flag, and never lead a list. No real-data ranking ships until that filter exists.
3. Every panel can say what it is showing: variable, unit, period or range, and on internal builds the run, in its header. An unlabelled chart is a defect.
4. Empty states say what will appear and how to cause it (the reference sites do this too). A failure says what failed.
5. **What a signed-in member sees (decision 0038, 2026-10-27).** All content of the product: per-substation hourly values, the held-back designation, why a substation is outside the counted set, the headroom load side and basis marker, and the validation tier per substation. A member never sees the measured values at held-back stations, the answer-key mapping, NDA or Zenrin data, or a run id, estimate version or build id. Designation, tier and basis marker are neutral chips on the station card, never colour that implies a status; no region draws a measured value beside an estimate. Internal builds differ only by the run and version controls and labels.

## 6. The linked-state contract

### 6.1 Store shape (proposal; the Product Engineer owns the code, Platform the API)

```
period      { fy }                            // global; the fiscal year today
run         { id }                            // global, internal builds only; the estimate run shown
language    'ja' | 'en'                       // global
cursor      Instant | null                    // global; the hour the module is showing (null = no cursor)
range       { from, to } | null               // global; null means the whole period
resolution  'hour' | 'day'                    // global
selection   { areas[], stations[], focus }    // global; focus is the one station shown in detail
view        { layers[], filters[], series[], analysis, panels }   // module-local
  layers      [{ id, variable, visible }]     // variable: net_flow | pv | demand (| later)
  filters     [{ field, op, value }]          // area, series kind and the validation tier (members too, decision 0038)
  series      [{ id, variable, scope }]       // what the display shows; scope: a station, a set, or an area
  scale       { mode: 'fixed' | 'follows-hour' }   // fixed by default; the fixed scale comes from the API for the period
  analysis    { id, params } | null           // a plugin (section 7)
  panels      { function, display, rail }     // open, size
```

- **Global** state survives a change of module: you choose a station on the map, open PV, and the same station is there.
- **Module-local** state (`view`) does not leak: layers and filters of the map are not those of PV.
- Changing the **period** or the **run** resets `cursor` and `range`; it keeps `selection` where the station still exists.
- Changing the **language** changes nothing else. (Today's `?lang=` parameter and the selector must agree; one source.)

### 6.2 Actions (the only writers)

`setCursor(t)` · `setRange(from, to)` · `clearRange()` · `setResolution(r)` · `select(ids, mode)` · `focus(id)` · `setLayer(...)` ·
`setFilter(...)` · `addSeries(...)` · `removeSeries(id)` · `runAnalysis(id, params)` · `setPeriod(p)` · `setRun(id)` · `setLanguage(l)`.
No component sets store fields directly.

### 6.3 Acceptance tests ("linking is not done until these pass")

Each is a Playwright test on synthetic fixtures; each asserts every listed reader changed, not only one.

| # | Action | Must change, together |
|---|---|---|
| L1 | Drag the time cursor | map frame, the cursor line in every chart, every value shown with a time, the Time panel's label |
| L2 | Click a station on the map | highlight on the map, the series in the display, its register row (scrolled into view), its card |
| L3 | Choose a row in the register or a point in a chart | the same four as L2 |
| L4 | Brush a range in a chart | `range` in the Time panel, the map re-aggregated over that range, the other charts' extent, the URL |
| L5 | Change the area filter | the ranking, the map, every chart, the count shown |
| L6 | Add a series in the Function panel | the display gains it with its unit (and run, on internal builds only); the map does not change unless a layer is toggled |
| L7 | Switch module | the global state is kept, the module's own state is its own, the URL changes by path |
| L8 | Reload, or open a pasted link | the same state is restored from the URL (section 6.4) |
| L9 | Back and forward | the previous state, not a blank page |
| L10 | Change language | the labels change and no other state does |
| L11 | Hover a row, a point, a polygon | highlight in the other regions, no store write (assert the URL did not change) |
| L12 | Change run (internal builds only) | cursor and range reset, selection kept, every panel's header names the new run; absent on member builds |
| L13 | Keyboard only: reach a station through search, then step the cursor with arrow keys | the same results as L1 and L2 |
| L14 | Phone width: switch region | the pinned cursor stays; state is unchanged |
| L15 | Move the cursor across many hours (including Play) | the legend's end values do not change while `scale.mode` is `fixed`; one colour is one number throughout; the toggle to `follows-hour` is labelled and off by default |

### 6.4 State in the URL

The shareable subset of the store is mirrored in the address (as Grafana does with its time range): `?fy=…&run=…&t=…&from=…&to=…
&st=…&area=…&layers=…&series=…&a=…` (`run` exists on internal builds only; a member's address carries no run, estimate version or build id). Panel sizes and hover are not in the URL. A reload restores; the URL is how a member sends a view
to a colleague.

## 7. Composable series and analyses (plugins)

- **Add series.** The Function panel offers the variables the estimate carries (net flow, PV, total demand) for a station, a set of
  stations or an area. Each added series is a row with its unit (and run, on internal builds only), can be hidden, removed or restyled by token only.
- **Analyses are operations on what is shown.** The first four: typical day, duration curve, hours below zero, imbalance. An analysis
  reads `series`, `range` and `selection` and writes a result to the Display; it never writes to the map except through a layer.
- **Plugin manifest** (proposal): `id`, `title` (a copy key), `inputs` (variables and scopes), `outputs` (series, table, scalar,
  map layer), `endpoint` (the API route it calls), `params` (a schema with defaults), `availability` (a flag), `needs` (period or
  run constraints). A plugin adds no new region and no new colour: it uses the design system's components.
- **The run is a first-class choice on internal builds**: the baseline is the default, a future model is another run, and an internal series always names its run. Member builds have one served estimate and show no run.

## 8. Where today's content goes

| grid-0.5.1 | grid-0.6.0 |
|---|---|
| Map (page) | `/map`: Map region, with the hour in the Time panel and the legend as a layer's legend |
| Hourly series by area (chart under the map) | Display region: the series view |
| Station panel | Display region: the station card; `selection.focus` |
| Register | `/register` (and as a table in the Display region of the map) |
| Validation account | `/validation` |
| About, sources | `/about` and `/data` |
| PV capacity page (separate document) | `/pv`, an analysis module with the four regions; its content and values do not change in 0.6.0 (`docs/design/pv-in-the-shell.md`) |
| Banner | removed; footer line |

## 9. Copy keys (from the product manager, 2026-10-22; drafts pending the Validator)

The mock-ups carry placeholders; the build reads these keys. This document types no wording.

| Where | Key (in `docs/product/copy/`) |
|---|---|
| Rail groups | the navigation groups in `workbench.md` |
| Overview task cards | the eight task cards in `workbench.md` (a card whose function is not built is not shown) |
| Footer caveat | "Footer, caveat" |
| Overview orientation strip | "Orientation, purpose", "Orientation, checked", "Orientation, built" |
| A layer with no time axis | "Layer, no time axis" |
| Legend with a fixed scale, and the labelled follows-the-hour toggle | "Legend, fixed scale" and the toggle's note in `grid-web.md` |
| The opening note after the cursor moves, and its return action | "Opening, after the cursor moves", "Opening, return" |

## 10. Open points for the owners

- **Product manager:** group names, module names, task-card wording, the footer caveat; all in the glossary's terms first.
- **Product engineer:** the store library and persistence, the URL codec, the splitter component, the fixtures.
- **Platform:** series per station and area for net flow, PV and demand; landmarks for the Time panel; run ids; the plugin endpoints.
- **Validator:** the Overview's per-source dates and anything that shows a validation tier.
- **Project lead:** the look (section "Looks" in `design-system.md`), and whether the rail is dark or light.
