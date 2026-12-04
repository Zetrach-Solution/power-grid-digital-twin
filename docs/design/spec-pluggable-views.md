# Pluggable views: slots, the view contract, the registry, and notation

Owner: product designer. Builder: product engineer. Status: spec for [Zetrach-Solution/power-grid-dt-history#1370](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/1370), from the project lead's requirement of 2026-11-13 that UI and system components are pluggable, so that how a chart is drawn on a large screen may later follow the power industry's own conventions. It extends `spec-shell-control.md` (the frame, section 1) and is read with `design-system.md`.

**Before the demo there is one implementation per slot, and no alternative renderers.** This document fixes the seams so that adding one later changes no shell code; it builds none.

## 1. What stays in the shell, and what may be swapped

The shell owns **data, selection, the time cursor, and the fixed furniture**. A view only draws.

| Shell-owned (never swappable) | Swappable (a slot's view) |
|---|---|
| Data fetching, caching, the API client | How a slot draws what it is given |
| State: scope, hour, lens, layer, selection, the time cursor | |
| The top bar, the scope bar's values, the breadcrumb | |
| **Every claim line inside a slot**: the caveat lines, the basis chip, "Hourly values are not validated.", the credit and the Method link; in the toolbar the size-mark statement, the side row and the size-mark caveat; in the legend the lens line, the ring row ("{n} of {m}") and the no-value and incomplete counts with their denominators; in the headline card the statistic line, "Screened on", the caveat under the number, the chips and the weight line; in every chart card the "not validated" line | |
| Disclosure and refusal states (the too-large row, the export state) | |

**The mechanism:** the shell draws each slot's frame with its typed furniture text; the view fills the body only. A view receives no furniture text, cannot position over the frame, and cannot omit it. Furniture has a `before` and an `after` line, placed by the frame at z 60 on an opaque `bg-surface`, so no view can cover or drop either.

**Overlays** (tooltips and popovers, portalled to the page at z 40) follow the rules of the slot that requests them: the label is served copy, the content sits inside the shared boundary, and every figure an overlay draws carries a basis and a denominator, like any slot content. An overlay's datums are today declared by the requesting view, so one that draws a figure but declares none passes the check; the datums should come from the shell's data as references the frame resolves. Open, tracked in [Zetrach-Solution/power-grid-dt-history#1370](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/1370). A view that could drop a claim line is a defect in the contract, not a choice.

## 2. The slots

Each slot names what it may hold. Anything outside the list is not a slot's content. Section numbers in this table refer to `spec-shell-control.md`.

| Slot | May hold | Default view |
|---|---|---|
| `rail` | Navigation items with a route, a label and an icon; reserved items are not drawn in a member build | the rail of `spec-shell-control.md` section 2 |
| `map.canvas` | One map rendering of the current layer and lens over the basemap; symbols per station; the selection outline; place names | the MapLibre canvas |
| `map.toolbar` | Controls for the map only (layer, lens, side, size mark, Density or Total) | the toolbar of section 5 |
| `map.legend` | One legend per view, for the current layer and lens | the legend of section 7 |
| `inspector.section.*` | A card in the inspector's fixed section order (section 8). Station scope: `headline` (the headline card), `hour` (the three tiles and the 24-hour chart, one card), `extremes` (the lowest hour and the operating capacity), `year` (the year profile), `related` (the related units). Japan, area and municipality scope: `summary`, `trend` and `children`. The header and the footer are shell-owned | one view per section |
| `time.panel` | The time card, floating over the map: the hour control and the year strip; an independent component that reads and writes only the shell's time cursor | the time card of section 9 |
| `status.bar` | The seven fixed contents of section 9; its text is shell-owned, so it is not swappable, only restylable by tokens | the status bar |

`inspector.section` is one slot per section, so a chart there (for example the year band) can be replaced without touching the others. Adding a slot is a spec change, not a code change.

## 3. The view contract

A view is a pure function of typed input and shared state, returning a rendering. It owns no data, no selection and no clock.

```
View<Data, Params> = {
  slot:    SlotId                       // one of section 2
  id:      string                       // stable; versions live in tags, not in names
  needs:   DataRequest[]                // what the shell must fetch; typed, from the API's schemas
  render:  (input: {
             data:   Data               // served, immutable, with its basis, grain and denominators
             shared: { scope, cursor: { hour, mode, playing }, lens, layer, side, theme, locale }
             tokens: NotationTokens     // section 5
             params: Params             // from configuration (section 4)
           }) => Rendering
  events:  { select?, hover?, setHour?, setMode?, play?, setScope? }   // requests to the shell, never direct writes
}
```

Rules:

1. **Input is read-only.** A view never fetches, caches or mutates data, and never writes shared state; it emits an event and the shell decides.
2. **The time cursor stays in the shell** (hour, mode Hour, Day or Month, and playing). A view may ask for an hour (`setHour`), a mode (`setMode`) or play (`play`); the shell moves the cursor and re-renders every view from the one value.
3. **Data arrives with its meaning.** Every datum carries its basis (estimate, derived, measured where it exists), its grain and its denominator, so no view can show a number stripped of what it counts. **A datum without its basis or its denominator is never drawn as a number: the slot shows its empty state.**
4. **A view never sums headroom**; the shell's furniture and the acceptance list of `spec-shell-control.md` section 12 apply to every view. **A conformance test runs on every registered view for this rule**: given data in which headroom varies, the rendering has no sum.
5. **A view has a size contract, not a size.** It gets the slot's box and a density hint; it does not read the window.
6. **Failure is the shell's.** A view that throws is replaced by the slot's empty state; the shell never shows a partial rendering.

## 4. The registry

One registry file maps each slot to its default view; alternatives register under the same contract and are chosen by configuration, never by a code branch.

```
registry:
  map.canvas:        { default: map-canvas }
  inspector.section.year: { default: year-band }
  ...
config:                                  # per deployment, not per user session
  views:
    inspector.section.year: year-band
  notation: default                      # section 5
```

- **Registering an alternative** adds an entry under the slot, with the same `needs`, and passes the slot's acceptance checks (contrast, caveat furniture present, keyboard, both languages, both themes, mobile where the slot appears).
- **Registering an alternative view or notation that draws a claim-bearing figure is a claims-class read** (the Validator clears it as for any new statistic); choosing a registered one by configuration is not.
- **Configuration picks**, and an unknown or non-conforming view falls back to the default. The note goes to the operator's log, not to the member: the status bar keeps its seven fixed contents and shows no configuration line.
- **Versions live in tags and changelogs, never in names** (decision 0026): no `year-band-v2`; a view has an id and a release tag.
- Before the demo the registry has one entry per slot and the configuration selects it.

## 5. Notation as tokens

How a figure is drawn by industry convention is data, not code: one token set per notation. Switching notation changes the tokens; it changes no view.

A `NotationTokens` set holds:

| Group | Holds |
|---|---|
| Palette | the diverging and sequential scales, the series colours (net flow, PV, demand), the no-value hatch, the selection outline (section 10 of `spec-shell-control.md`) |
| Line styles | width, dash pattern and cap per series role (net flow solid, demand dashed, PV by colour; the cursor; the band edge) |
| Symbols | the station symbol set (filled, hollow, ring), sizes by zoom |
| Units | the unit and scale per quantity at each scope (GW and MW), with the rule for when a figure changes unit |
| Number formats | decimals and grouping per locale (never the sign convention, the rounding direction, or the no-value, incomplete and estimate strings: those are shell-owned, section 5 rule 3) |
| Axes | tick density and axis label placement (the baseline statement is shell-owned) |
| Type scale | the sizes of the large figure, the caption and the label |

Rules:

1. **`default` is the set in `tokens.reference.css`** and section 10 of the shell spec; an industry set overrides named tokens only and inherits the rest.
2. **A notation set must pass the same contrast table** (light and dark) and keep `mid` and `no-value` distinguishable under the three colour-vision simulations.
3. **A notation carries no meaning and cannot override it**: the sign convention, the no-value, incomplete and estimate strings, the rounding direction and the baseline statement are shell-owned and not overridable. A unit is a token only when it is a display unit of the same quantity; the caveat text stays shell-owned.
4. **A new notation is a new token file**, chosen by configuration; no view reads a colour or format literal.

## 6. Acceptance

1. Every slot in section 2 has exactly one default view registered and selected by configuration; no component reads a registry-bypassing import.
2. No view imports the API client, the router or the state store; it receives all of them through the contract.
3. Replacing a view in the registry by a conformant test double changes nothing outside its slot, and the shell's caveat furniture is still present.
4. Changing the configured notation changes colours, line styles, units and formats everywhere at once, with no code change, and the contrast table still passes.
5. A throwing view shows the slot's empty state and nothing else on the page changes.
6. **A hostile view** (it draws values and no furniture, and tries to cover the frame) is registered in a test: the page still shows every required line of the slot (section 1), at every size.
7. **A datum with no basis or no denominator** is given to every registered view, and to the content of every overlay: the slot or overlay shows its empty state and no number is drawn.
8. The conformance test of section 3 rule 4 passes for every registered view; the status bar has its seven fixed contents and no configuration line.

## 7. Not decided here

The configuration's storage and who may change it (the Platform's and the Lead's); the view loading mechanism (the Product Engineer's); the first industry notation and its owner (the project lead's, after the demo).
