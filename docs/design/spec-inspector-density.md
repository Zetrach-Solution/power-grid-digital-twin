# Inspector controls and density ([Zetrach-Solution/power-grid-dt-history#1370](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/1370), step 3)

Owned by the product designer. Applies to the docked inspector at 1100 px and wider, and to the controls inside every inspector section (`spec-shell-control.md` section 8 keeps the sections and their order). Written 2026-11-16 after the project lead found the inspector's controls heavy: big pills, too many of them, among them "By area", the station chip with its X, and Day / Week. Their words: it does not look like a 2026 enterprise design and needs the industry's mainstream professional treatment.

**The standard followed: Esri Calcite Design System** (the GIS enterprise standard) for the control vocabulary: a small/medium/large scale with medium the default, solid and outline appearances, a transparent (ghost) button, and a segmented control for choices among a few options. Read on 2026-11-16 at developers.arcgis.com/calcite-design-system/components/ (button, input, segmented-control): what Calcite's pages say and what they do not.

- **Says:** the primary button "should be used sparingly" and sits rightmost in a group; a segmented control's solid appearance is for primary or emphasised selections and its outline appearances for secondary ones; an icon-only button needs a label and should not be used where the icon's action is unclear; corner radius is a token (`--calcite-button-corner-radius` and its siblings).
- **Does not say, in its text:** any pixel height or radius; the component pages give only the `scale` property, default medium. The heights below are therefore measured on the rendered component, not quoted: on the live Segmented Control page (2026-11-16, Chrome, DOM measurement) every segment of a medium segmented control is 32 px tall and a medium `calcite-button` is 31.8 px (a rendering of 32).

**The pixel heights agree with IBM Carbon, whose documentation states them** (carbondesignsystem.com/components/button/style, text-input/style, content-switcher/style, read 2026-11-16): small 32 px, extra small 24 px, medium 40 px, large 48 px, for buttons and text inputs; a content switcher (Carbon's segmented choice) is small 32 px, medium 40 px. 32 px is therefore the height both systems use as their default desktop control and 24 px the dense one. Atlassian's pages returned no text to the reader (client-rendered), so Atlassian is not cited. 

## What is wrong now (served build, 2026-11-16)

1. The station is shown as a capsule chip with an X that is 44 px tall, above the place line: a control that is also a heading.
2. "By area" is a large pill under the header with no stated purpose; it competes with the lens line.
3. "Day" and "Week" are two round pills, 44 px, one filled black: a switch drawn as two buttons.
4. The shift-click hint is a sentence of body size between the header and the chart.

## Rules

1. **Size.** Controls in the inspector are 32 px tall on desktop (Calcite medium, measured; Carbon small, documented); controls inside a card or a list row are 28 px; an icon-only button in a dense row is never smaller than 24 px (Carbon extra small). The 44 px target applies below 1100 px only (the drawer and the sheet); the sheet and the drawer keep the existing size rule in `spec-shell-control.md`.
2. **No capsules on the toolbar or in the inspector.** Controls have radius 5 (the token `radius-ctl`); only status chips (the basis chip, "Model estimate") are fully rounded, and they are not controls.
3. **A two-state or three-state view switch is a segmented control**: one rounded rectangle of 28 px with hairline dividers, the active segment filled `surface-2` with `ink` text and a 1 px `line` inset; no accent fill. Day | Week, Day | Month, added generation | added load all follow it. The 28 px height sits on the 4 px scale (rubric I5); the radius is `radius-ctl`. Keyboard: arrows move, Space selects.
4. **Secondary actions are ghost or text buttons**: no fill, no border at rest, `ink` text, the hover overlay of `spec-shell-control.md` section 10 (`ink` at 6%, already used for grid rows; no new token), a 2 px focus ring. An icon-only action (close, collapse) is a 28 px square ghost button with a label in its aria-label and a tooltip.
5. **One primary action per region.** The inspector has no primary action at rest; where one is needed (an export, compare) it is the one filled `accent` button in that section, at 32 px, and the rest of the section's actions are ghost.
6. **The selection is a heading, not a control.** The header row is: name in the heading style, the place line under it in `mute` in the label role, and one ghost close button at the right edge. There is no chip around the name. Same row for Japan, an area, a municipality and a station.
7. **"By area"** is a segmented control in the children section's header (Areas | Municipalities | Stations) only if it switches what the list shows; it has no pill and no place under the header. If its job is another, it is a ghost text button in the section header that names the action. A control whose purpose the member cannot read from its label is a defect, not a style.
8. **The hint line** ("Shift-click another substation on the map to compare it.") is in the label role, `mute`, one line, under the header; it disappears once a second station has been picked.
9. **Section chrome.** Section titles in the body role at weight 600, `mute`, sentence case (the mock's `.label` look, but not upper case and not the overline role: the glossary bans the upper-case code before a reader); a hairline above each section; 16 px section padding, 8 px between a title and its content, 12 px between controls in a row; no card around a section unless the section is one headline card.
10. **Row density.** List rows (areas, related units) are 28 px tall with a hairline divider and no hover fill larger than the overlay of rule 4; the bar encoding in the areas list is the one in `spec-shell-control.md`.
11. **The type table of `spec-shell-control.md` section 10 applies unchanged; this file adds no size.** In the inspector: the selection is the title role (18 / 22, 600), section titles and row text the body role (13 / 20), hints, place lines and captions the label role (11.5 / 16, `mute`), the headline card number the headline role (mono, tabular). The segmented control's 28 px is a height, not a type size; its labels are the body role.
12. **Nothing in the inspector has a drop shadow.** Docked chrome is flat and separated by `line`.

## Reference images (to be placed beside the inspector in the PR)

The project lead is shown three images at 1440 in dark: the served inspector, the mock's docked inspector (`C_nat_1440_dark`, `C_stn_1440_dark`), and one Calcite reference screen of an enterprise GIS panel. The Calcite screen is the evidence for the look of rules 3 to 5 (segmented control, transparent button, one brand-coloured primary); it is cited by its public documentation page and not copied into the repository. The sizes of rule 1 are Calcite's measured medium and Carbon's documented small.

## Acceptance

1. In the 1440 frame, light and dark, en and ja, every inspector control measured by the DOM is 28 to 32 px tall (24 px for an icon-only button in a list row), none is taller.
2. No inspector control has a computed `border-radius` of 9999 px or half its height, except a status chip.
3. Day | Week (and the Day | Month pair where it appears) is one segmented control: one element with role `radiogroup` or `tablist`, one active segment, no accent fill.
4. The header row of every scope has no element around the name that looks like a button; the only button in it is the close button.
5. "By area" is gone as a floating pill: either a segmented control in the children header or a ghost text button, per rule 7, with a visible label naming what it does.
6. The inspector's computed font sizes are drawn from the shell spec's type table (title, body, label, headline, axis) in both languages; no other size appears.
7. Walked beside `C_nat_1440_dark` and `C_stn_1440_dark` by the designer, headed, with the tool named in the verdict.
