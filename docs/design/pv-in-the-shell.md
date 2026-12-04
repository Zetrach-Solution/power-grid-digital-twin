# The PV page joins the shell (proposal for grid-0.6.0)

*Product designer, 2026-10-22. Evidence: finding 1 of the integrity review of grid-0.5.1
(`PGDT_state/design/integrity/grid-0.5.1/SUMMARY.md`). Scope per the Lead and the brief: **content and values do not change in
0.6.0**; only where the page lives and how it looks and behaves. Wording is the product manager's.*

## 1. What is wrong today (observed)

The PV capacity page is a separate document (`grid_platform.html`), linked from the last tab. It differs from the rest of the product in
every layer a person notices: dark where the shell is light; its own banner colour; its own language control (two buttons, not the
shell's select); its own type stack; no shell navigation, so the only way back to the map is the browser's Back; it opens on one region
at regional zoom although its first button says "national"; at phone width its text panel covers nearly the whole screen with no
way to fold it; the map's third-party basemap differs from the net-flow map's. A member reads it as a different tool.

## 2. The proposal in one sentence

**PV becomes a module of the workbench (`/pv`), an analysis module with the same four regions, the same shell, the same tokens and the same
state as the net-flow map**, so that the only things that differ are its layers and its results.

## 3. Where it sits

- **Rail:** group *Analyse*, directly under the net-flow map, named by the product manager from the glossary. Not a link that leaves the
  product; not marked "external".
- **Route:** `/pv`. Global state (period, run on internal builds only, language, selection) is kept when a person arrives from another module.
- **Overview:** one task card ("see where certified PV capacity sits") opens `/pv` with the national view and the mesh layer on.
- **Relation to the net-flow map:** two modules on one workbench, not two products. A selected substation is the same selection in both;
  `selection.focus` set in `/pv` is the station shown in `/map`. A small action in the PV display ("open this substation's net flow") is
  `/map?st=<code>`. Later, **PV time series** (the estimate's PV output) arrives as a *layer and series in the same module*, which is the reason
  PV is a module and not a tab.

## 4. How today's elements map to the four regions

| Today (grid_platform.html) | In the module | Notes |
|---|---|---|
| Title and lede | the module's name in the rail and a one-line subtitle in the Display header | no separate title block over the map |
| Source paragraph (publisher, vintage, how the mesh was built) | a fold under the layer row ("about this layer") in the Function region, and in full under *Data and sources* | content unchanged; one line shown, rest opens |
| Region buttons (national, Kanto, Chubu, Kansai, Kyushu) | filter chips in the Function region ("extent"), and the map's zoom control | the module **opens on the national view** |
| Layer checkboxes (mesh capacity, substations) | two layer rows (toggle, name, unit) | same defaults as today |
| Two legends with long explanations | one legend card per visible layer on the map, with a one-sentence reading; the long how-to-read text folds into the Display header's "how to read" | the sequential ramp and the dot scale are labelled in the legend itself |
| Notes about the certified capacity not being installed capacity or generation | a caveat fold (one line that opens), in the Display region and under *Data and sources* | present, quiet, never removed |
| Dark theme, amber banner | removed: the shell's tokens apply; no banner | |
| OSM/CARTO tiles | the same basemap as the net-flow map: GSI's pale map now, self-hosted styled vector tiles later (Lead's ruling, 2026-10-22) | no third-party tile host at run time for the basemap style (it is served from our own gateway; place names still come from GSI) |

## 5. How it looks

- **Sequential ramp for capacity**, built from the look's `accent` (`seq-0` to `seq-4` in `tokens.reference.css`), not a second palette; the
  substation dots use an outlined `series-2` fill sized by capacity. Net flow's red and blue are not used here, so the two modules cannot be
  confused at a glance and a colour never means two things.
- **The Time region stays and says "no time axis."** Certified capacity is a stock as of a date, not a series. The region shows that
  sentence and the date of the source, so the workbench keeps its shape and nobody wonders where time went. When PV time series arrives, the
  region fills with it.
- **Display region:** capacity by area (one chart) and the ranking of substations in the current extent; selecting a row selects the station on
  the map. The same series card and table components as the map module.
- Reference frames: the PV wireframe on `wireframes/wireframes-board.png` (structure) and the PV frames of the three looks in `PGDT_state/design/frames/looks/`.

## 6. Phone and tablet

- Phone: one region at a time, as for every analysis module (Map, Time, Functions, Display). The text that covered the screen becomes folds.
- Tablet: the Function region is a drawer; the Display docks below.

## 7. Acceptance, for the Product Engineer

All of the linked-state tests (L7, L8, L9, L10, L11 in `information-architecture.md`) apply to `/pv`, plus:

| # | Check |
|---|---|
| P1 | There is no second document, header, banner, language control or font stack in the PV module. A computed-style test compares the top bar and rail with those of `/map`. |
| P2 | The module opens on the national view with both layers on, as today. |
| P3 | Toggling a layer changes the map and its legend together; the extent chips change the map and the ranking together. |
| P4 | Selecting a substation here and opening `/map` shows the same station; Back returns to the same PV view. |
| P5 | At 375 wide the Function and Display regions are reachable and the map is never fully covered. |
| P6 | The values on screen equal today's (same view artefacts); only the surface changed. A reviewer compares against 0.5.x. |

## 8. Out of scope here

New PV content (time series, installed capacity) and any wording. The basemap is decided (section 4): one source for the whole product.
