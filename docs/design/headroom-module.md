# Indicative headroom module (proposal, product designer; revised 2026-10-22 on the Validator's ruling and the Lead's rulings on [Zetrach-Solution/power-grid-dt-history#799](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/799))

One more analysis module in the shell, beside the net-flow map, in the Control look (`spec-shell-control.md`); the wireframes in `wireframes/headroom_*` show the structure in an earlier look. It answers where more load or generation might connect, how much, and how reliably. Working name "Indicative headroom" (the Japanese name is the product manager's and the glossary's); "hosting capacity" is not used, because that is an existing calibrated metric.
Frames (synthetic shapes, placeholder labels): `wireframes/headroom_reverse_desktop.png`, `wireframes/headroom_load_desktop.png`, `wireframes/headroom_wire_desktop.png`, `wireframes/headroom_wire_phone.png`.
No wording, claim or figure here is final: the Validator owns the claim and its caveat, the product manager the copy, the Product Engineer the build. Every claim-bearing string is a copy key.

## Rules this design follows (from the rulings)

- **Two maps, one per direction:** a load-headroom choropleth and a reverse-flow-headroom choropleth, switched by a direction control. The colour is the value reached or exceeded in at least 90 percent of the year's hours. It is a whole-year value, so the map does not follow the time cursor.
- **"No value here" is a first-class state.** Load headroom exists only where a published flow sets the level, so the load map will be mostly no-value. The state is hatched (never blank, never zero), has its own legend entry, and on selection shows its reason from a fixed list of copy keys (no published flow sets the level here; no registered capacity; series shared; estimated demand below zero; outside the counted set, with its reason). From a no-value card the user can jump to the other direction's map where a value exists.
- **Detail shows** the median, the number of hours above capacity, the duration curve, and the lowest hour with its label. **It never shows the maximum.**
- **Every value carries** its capacity (with its field) and the as-of date, in the basis block beside it; internal builds add the run and the estimate version. A member receives no run id, estimate version or build id anywhere (decision 0033, kept by 0038). **The export carries the caveat inside it** (same fields as the display, with the same audience split).
- **The module has no list region of its own;** stations are found by the map and the search box.
- **The caveat sits beside the value** (a bordered note under the headline value), never in a banner. The shell's one footer line stays.

## Audiences (Validator's ruling 2026-10-22, widened by decision 0038 on 2026-10-27)

- **Members and internal builds see the same module (decision 0038, 2026-10-27).** Both directions with the direction control, the load side, the basis marker, the held-back designation, the reason a station is outside the counted set, and the per-substation validation tier. The two audiences differ in one way only: a member build shows no run id, estimate version or build id anywhere (decision 0033, unchanged); an internal build adds them. Frame: `wireframes/headroom_member_desktop.png` (direction control, technology chips, the tier and the basis marker on the card, no run or version row) and, on the phone, `wireframes/headroom_member_phone.png` (the legend is a collapsed chip on the map that opens the same legend, `headroom_member_phone_legend_open.png`, so the hatched no-value state is always explained). The metric's name in chart titles is a placeholder in the frames until the glossary row lands.
- **What a member never sees, in this module or any other:** the measured values at held-back stations, the answer-key mapping (which truth series belongs to which station), NDA smart-meter or Zenrin data, and any run id, estimate version or build id. A held-back station's card shows its estimate with the designation; it never overlays a measured value. The member build's disclosure check refuses these classes and a build test fails if one is rendered or exported.
- **Where the designation, the tier and the basis marker sit:** on the station card, directly under the name line, as neutral chips (never `neg` or `pos`, never a colour that implies a status): the validation tier, the basis marker, and, where it applies, the held-back designation. The map carries no extra glyph for them; the hatched no-value state and its reason on selection stay the map's only cue. Their words are copy keys (product manager and Validator).

## Regions

| Region | Content |
|---|---|
| Map (where) | One choropleth in the current direction, sequential ramp, fixed scale with its basis in the legend (value reached in at least 90 percent of hours). A "no value" legend entry with the hatch. |
| Time (when) | The shared cursor and range strip. In this module it only places the hour marker on the selected station's day chart; it does not recolour the map. |
| Function (what) | Direction (load, reverse flow; the same on member and internal builds). "What do you want to connect": load, PV, battery; the choice sets the direction (load and battery charging read the load map; PV and battery discharging read the reverse-flow map). Area filter. Export. |
| Display (results) | Station card with a screening badge, capacity, and the 90-percent value with its caveat beside it; the focus day's hourly headroom against the capacity line; the duration curve with the median, the capacity line and the hours above capacity; the lowest hour with its label; the tier, basis-marker and designation chips under the name; the basis block (capacity and field, as-of; internal builds add run and estimate version). |

Station is `selection.focus`, as everywhere (IA), so a click fills the display region and the same station opens in the net-flow and PV modules. Hover is not state.

## Whole-year value, hourly day: how they agree

The map's colour and the card's headline are the same number (the value reached in at least 90 percent of hours). The day chart is the hourly series at the cursor's day; the duration curve is the year sorted. The 90-percent value is a point on the duration curve and is marked on it, so a reader can see where it comes from. Linking test L16 (below) checks the three agree.

## Honest scope

Substation-area screening only. No feeder view is drawn, because public data does not support one and a placeholder would imply it. If feeder work becomes joint work it enters as a new level of the selection model (`selection.level`), owned by the Product Engineer.
Layers from utilities' own filings would join as a layer with a source line, only after the capacity-filings terms decision.

## Acceptance (for a build)

- H1: the legend states the statistic (reached in at least 90 percent of hours) and the unit at every zoom; the map never rescales silently.
- H2: no-value, zero and a small positive value are three distinct states, including under colour-vision simulation; no-value shows its reason on selection.
- H3: the direction control and the technology choice never disagree; one direction is on screen at a time. The choice is one control: four radio chips (data centre, battery charging, battery discharging, PV) in the Function region whose choice sets the direction; the direction is shown beside them as a read-only line ("Headroom for: ..."), the same on member and internal builds, and is not a second control. The first chip selected matches the default direction. Where a station has no load value, the load choices stay selectable and show the no-value reason on the card; no chip is disabled for that reason. A chip is hidden only when the build's headroom kinds lack its direction (an audience with only the reverse-flow map). There are no technology chips or filter on the map or in the header.
- H4: for the focus station, the map value, the card's headline, the duration-curve marker and the export row agree (add L16).
- H5: capacity (with its field) and the as-of date are visible without hovering, and are in the export, which also carries the caveat. Run and estimate version appear on internal builds only; a member view and a member export carry neither, and a build test fails if one does.
- H6: the display region never shows a maximum and the module never shows a merit-ordered list; a build test greps the rendered DOM for both.
- H7: phone: one region at a time, cursor pinned; the display region opens on the headline value with its caveat, then the duration curve.
- H8: every claim-bearing string comes from a copy key; the caveat is read, never typed.
- H9: on a member build the rendered page and the export contain no measured value at a held-back station, no answer-key mapping and no run id, estimate version or build id; they do contain the tier, the basis marker and the designation where they apply (decision 0038). A build test checks both halves.

## The no-value card's nearby list (as built in [Zetrach-Solution/power-grid-dt-history#1682](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/1682))

A station with no value on the chosen side still lists its neighbours, under one rule: **the count line names the stations that show no value, and the list shows only the stations that have one.** The list keeps the register's order, never the value's, so it is not a ranking; each row carries its basis chip (model estimate or published flow), and the municipality is the neighbourhood. When valued rows are listed, the count line also names its total ("N others in {place} show no value on this side, of {total}", the "of total" copy form); when nothing is listed the card shows the count line alone, and when there is neither a row nor a count nothing is drawn. The card never lists a no-value station as a row.

## Open points

- Whether the basis marker and the held-back designation also deserve a cue on the map (a small glyph or an outline). This design says no: the card carries them. Reconsider only after a member walk.

**Ruled, not open:** no project-size line is drawn, ever; readers compare by eye against the build's gridlines and the 90-percent value.
