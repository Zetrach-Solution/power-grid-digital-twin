# Memo: from "how we computed it" to "what a user learns"

Product manager to lead assistant, 2026-10-13. §2 approved in full by the lead the same day and passed to platform. It answers the project lead's feedback of 10-13 on
the grid-0.1.0 page (rehearsal build): the feedback log, entry 1, kept in the private repository pgdt-ops at `docs/product/feedback.md`.

## 1. What Gridwatch does (gridwatch.jp, read 10-13, signed out)

| Question | What it does |
|---|---|
| **Who it is for** | Practitioners in the power sector, named as roles: retailers, generators, battery developers, aggregators, network operators, EPC contractors. Every list can be filtered by role, and the counts next to each filter say how much there is for that role |
| **What each screen answers** | Dashboard: "what moved today, and where must I look?" Policy list: "which changes affect me, how settled are they, and when do they take effect?" Calendar: "what lands when?" Article: "what changed, who is affected, and what do I do now?" |
| **Default view** | A ranked list, not a control panel. Each card has a one-line headline that states the finding and a one-line next action, plus chips for importance, status and effective date |
| **Methods** | Not shown on the surface. Each rule for colouring or alerts is one line under its widget (for example, deviation from the same hour's 7-day mean). Each claim cites its source document and page |
| **Uncertainty** | Given as plain grades: settled, likely, under study, unclear. Denominators are spelled out where a reader could misread them. The site also separates "what the documents say" from "our practical suggestion" |
| **Navigation** | A left sidebar for the sections; tabs for list, calendar and updates; filters with counts; a 30-second summary of three points before the detail |
| **Freshness** | Each source's publication date is shown on the dashboard. **One flaw:** the policy sidebar says "data updated 2026/06/25" above items dated September. A stale freshness stamp costs more trust than having none |

- **Copy:**
  - the question first, as the title of each view;
  - one value per view, with its basis in one line;
  - a card for the object the user clicked;
  - certainty in plain grades;
  - source and date on every figure;
  - role filters, once we know the roles.
- **Do not copy:**
  - the volume (135 cards and long articles; we are a map);
  - the membership funnel;
  - the SEO index;
  - commentary we cannot back with `docs/key_numbers.json`;
  - its uneven freshness stamps.

## 2. Friday 10-16: the smallest change set (for platform, in [Zetrach-Solution/power-grid-dt-history#234](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/234)'s single push)

The lead's ruling stands: the page shows one substation value, the area-weighted roll-up, and the
register allocation and the difference move to an internal view. **I agree that the diagnostic
counts go too.** Matched, bridged, register-only, grid-only and moved-between-substations answer
"did the build work?", not a user's question.

| # | Change | Why |
|---|---|---|
| 1 | Remove the three-button "substation value" switch. Substations are coloured by the roll-up only | One value, no choice to explain |
| 2 | Title the panel with the question it answers: "Where is the solar PV, and how much is behind each substation?" The Japanese is composed with the glossary's terms for distribution substation and PV capacity | The page states its purpose before its parts |
| 3 | Replace "Counts and totals" with a short list: the published headline (`stations.headline`, read from key_numbers at build time) and the legend. Everything else goes to the internal view | A user reads two lines, not eleven |
| 4 | Take table names out of the tooltips and the click box (`canonical.substation_pv`, `grid.substation_pv_area_weighted`). The click box shows the substation, its utility, its PV capacity in kW and the residential/commercial split, from the two PV mesh sources already in the build (lead, 10-13) | Plain words for the object the user clicked |
| 5 | Remove the "Reloaded flows" heading from the user view. One line under the legend, "Coming in a later grid release: measured flows", is enough | No section about something that is not there |
| 6 | Move the internal view to a separate page for internal stakeholders (`grid_platform_internal.html`; first proposed as `?internal=1`, changed by the lead on 10-13 so that the public page's source carries no internal figure; the gateway does not serve it): the switch, the difference colours and the counts table, unchanged. The demo script's steps 2 and 4 move to it and are not shown on Friday | Nothing is lost; it is moved off the surface |
| 7 | Keep the banner, the data line (source and build time) and the Japanese/English switch | They are the page's freshness and honesty |

The script would shrink from five steps to three: zoom Kansai to 500 m, switch to Japan, click a
substation. I rewrite it as soon as platform confirms the set.

## 3. What the grid platform should become (after data-platform-0.1.0)

1. **A substation answer card is the core object.** Today the map is the core object. The card
   holds three lines of summary, then PV capacity, and later the FY2024 hourly demand, PV and net
   flow the engine already estimates. Every value carries its source and date. The map is how you
   find a card.
2. **One plain confidence grade per value**, such as "checked against measurements" or "public
   data only". It is derived from the validator's results, never set by hand, and it is the only
   place a method shows on the surface. It is a proposal until the validator agrees that its
   results can carry such a grade.
3. **Methods and diagnostics live in the internal view.** That is where the team checks a build.
   It is not the product.
4. **Fast by design.** A first view within a couple of seconds and a smooth zoom to 500 m are
   product requirements. The current page puts everything into one file of several megabytes, and
   whether to tile it is platform's call.
5. **One product, not two pages.** The national explorer and the grid page merge into one map with
   one card.
6. **Audiences follow the stakeholder answers.** Role filters, as on Gridwatch, wait until the four
   stakeholder questions are answered (the stakeholder map, kept in the private repository pgdt-ops at
   `docs/product/stakeholders.md`).

**Superseded by D51 (10-16), see §4.** The substation card for one area now comes in grid-0.2.0,
on the hourly estimate rather than the roll-up value.

## 4. Two directions, and the decision (D51, 10-16)

Added 2026-10-16, after the client panel judged both the grid page and the national explorer
(simulated panel, never attributed; reported by the lead). The panel's verdicts:
- **The grid page:** no member archetype would spend a meeting on it.
- **The explorer (build of 08-05):** five of six would spend a meeting, because it has the time
  axis: hourly net flow, hours below zero included, per substation.
- **The panel's line:** the hourly product members asked for already exists, unmaintained, so
  build forward from it rather than polishing the capacity map.

| | **Merge forward** (recommended) | **Continue the capacity map** |
|---|---|---|
| What the next product release is | The hourly per-substation view, built from the FY2024 estimate already persisted (unreleased; not `estimate-0.6.5`, corrected 2026-10-16), so no new method work. It carries one validation account (drafted as `docs/product/claims/validation-account.md`, in review), stable ids, and export and a licence through data-platform. The 500 m grid becomes its aggregation layer: substation, municipality, utility area | grid-0.1.1 part (b): the fixed colour scale, the substation card and the layout, on PV capacity only |
| What members get | Hourly demand, PV and net flow, hours below zero included, per substation, for FY2024. This is the question five of six archetypes ask | A clearer capacity map. The panel says it moves nobody to accept it |
| What it reuses | The explorer's hourly view, its register and its reconciliation; grid-0.1.x's release discipline and provenance; data-platform for export and lineage | grid-0.1.0 |
| What it drops | The 3D view's "over capacity" count, which reads as congestion; the explorer's three conflicting validation stories | Nothing |
| Cost | **L** overall, in releases: the hourly view under release discipline (platform, M to L); the page fixes the panel called meeting-enders (S: a basemap that asks for an API key, Chinese words in the Japanese copy, a blank tab, a power station labelled as an upstream substation); export, stable ids and licence (control plane and platform, M to L); a shape error and a grade per value (validator, M, later) | **M:** part (b) as planned |
| Claims work | **Yes, and it is the critical path.** The page would show estimate values, so every figure on it is a published figure with its key or is labelled a preliminary calculation. The validation account must be approved first (claims, project lead). The licence for members is the project lead's decision | None new: capacity is said to be a calculation, not validated |
| Validation work | Three items are open and must be stated on the page or closed before it is shown outside the team. (1) That the current engine reproduces the persisted estimate substation by substation is not yet shown; area totals are (`docs/ACCURACY.md` §1.1, IWA-102). (2) A possible double count in the level calibration (`PLOAD_SCALE`) is open and not yet sized (IWA-68). (3) Error per value exists only by area and for the measured substations, which are not a random sample | None |
| Firewall and disclosure | The explorer's build sits beside validation pages in `output/`. Only the public product page is served, behind serve_map's disclosure scan; validation truth never reaches the page | Unchanged |

**Recommendation: merge forward.**
- It answers the question the members asked, from an estimate that already exists, so it needs
  no new method.
- The capacity map keeps its place as the aggregation layer underneath, and grid-0.1.1 part (a)
  still ships.
- The cost is real, and most of it is claims and validation work, not building. The first
  release should therefore be scoped to what the validation account can honestly say.

**Decided: D51, by the project lead, 10-16.** grid-0.1.0's framework is the base: the 500 m
grid, run on the data platform. Only the national explorer's functions that clients would pay
for are migrated onto it, quickly; redundant screens and contradictory numbers are dropped. The
next release, grid-0.2.0, is the hourly layer. grid-0.1.1 part (b) folds into it, and part (a)
ships. The migration inventory, the slices and the claims plan are in
`docs/product/proposals/grid-0.2.0.md`.
