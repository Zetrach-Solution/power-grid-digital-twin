# Spec: the accuracy panel at area level ([Zetrach-Solution/power-grid-dt-history#799](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/799) item 18)

Owner: product designer. Builder: product engineer. Claims: the Validator (`PGDT_state/validator/accuracy_panel_claims_2026-11-10.md` governs what any cell may say; this spec
governs where it goes and how it is laid out). Words: the product manager, as copy rows ([Zetrach-Solution/power-grid-dt-history#1249](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/1249)). Status: spec for the build, 2026-11-10, revised the same day to one card per
area after the first build pass. No figure is typed here; every number comes from the published key rows (`validation_panel`, `tiers.register`, `capture_fy2024`) as the member
role may read them.

## Where it lives

The **Validation view of Monitoring** (`/monitoring/validation`, the second tab of the Monitoring page; `/docs/validation` redirects to it), reached from the Status view's coverage grid and from the tab (`spec-monitoring.md`). Not a section of the Method page (ten cards of four blocks are about ten screens and would bury the method). The Method page links to it from its section on checks; the substation card's "not compared" lines may link to the matching area's card.

## What the page is

A short header, then **one card per area**, in one fixed order. The buyer's question is "how far can I trust the area I am looking at", which an area card answers, and a table
laid out by metric across ten areas invites the scan for the best and the worst that the Validator forbids.

Order: the ten areas **north to south (Hokkaido, Tohoku, Tokyo, Chubu, Hokuriku, Kansai, Chugoku, Shikoku, Kyushu, Okinawa), in both languages, whatever the data.** No control
sorts or filters. No order follows a figure.

### 1. Header

Counts on the register basis, split and never pooled: whole-station comparisons n in M areas, of which n in the calibration area; partial comparisons n, as two lines. Sums
and M are computed in code from the published per-area rows. Then the unit sentence (CV-RMSE is the root-mean-square error in percent of the mean) and the scope line (the PM's row, "FY2024, every hour"). No estimate version, release, run id or scorer commit anywhere on the page (decision 0038; the Validator's section 3).

### 2. The area card

A bordered card, area name as its heading (with the calibration mark, below, where it applies), then up to four blocks in this order. Each block is a **definition list**: a basis
line first (what the figures cover), then labelled values, so the figures never read as a sentence.

| Block | Basis line (PM's rows) | Values | Notes |
|---|---|---|---|
| Whole-station | register stations compared with their own measurement over the year | n; median r; median CV-RMSE | n beside the figures; below `validation_panel.small_count_below` the n is bold with the words for a small count |
| Partial | register stations whose measurement covers only part of their flow; **not comparable with the whole-station figures** | n; median r; median CV-RMSE | set apart as below |
| Monthly ratio | every station the estimate covers (the basis of the area capture), not the register basis; ratio of the estimate to the published area statistic | median; range of twelve months | a range, never an error bar |
| Area total | the published capture and its band | capture; band | the band's words; an area outside it says so in words (Okinawa) |

**Precision.** One rule per quantity across the page: r and the monthly ratio to two decimals (median, minimum and maximum alike: the first pass wrote 1.02 beside a range of
0.9 to 1.2; always rounded one way by one formatter, with a test), CV-RMSE to one decimal of a percent, and the capture exactly as the key publishes it (whole percent today): a formatter never adds a digit the key does not hold. The numbers come from the key rows as published, formatted in the page's language.

**Partial block, set apart.** Its own heading, a 2 px neutral rule down its left edge, a one-step inset, and a light neutral ground (the surface token, not a tint that varies by
value). The not-comparable sentence sits directly under its heading in the same ink as the basis line. It is never in the same row, list or grid cell as the whole-station
block, and no value is repeated across the two. The rule and ground are the same on every card and carry no meaning of their own.

**Plain figures in ink.** No colour grades a value: no red-to-green, no bar whose length reads as good or poor, no icons on figures. Tabular numerals; the card's border and
spacing are the existing data grid's.

### 3. How the special areas read

Each is a card like any other, in the fixed order, with words in place of figures and nothing invented.

- **Calibration area (Tokyo).** The whole-station block keeps its figures. A mark beside the area name, drawn from `validation_panel.calibration_area`, carries the card words of the GLOSSARY row for the calibration area (its English and Japanese forms, quoted from the row, not retyped here) and the sentence that the comparison is not
  independent of the calibration. No other card carries the mark and no card sets Tokyo's figures beside another area's.
- **No station-level truth (Hokkaido).** The whole-station and partial blocks are replaced by one line, "no station-level truth for this area", in muted ink. The monthly ratio and
  the area total are filled in as for any area, because they exist.
- **No whole-station comparison (n is 0).** The whole-station block reads "no comparison with a whole station's measurement"; the partial block carries that area's figures.
- **Below the threshold (`min_for_median`, Tohoku's whole-station n).** The block reads the count only ("1 comparison"): no median, no r, no CV-RMSE, no station name. The
  threshold is the key's, never a number in the UI.

A block with no figure says why in words. It is never hidden and never a dash alone.

## Desktop and phone

**Desktop (1366 and up).** Page column of about 1040 px; the cards in **two columns, in reading order** (row by row: Hokkaido, Tohoku; Tokyo, Chubu; and so on), equal widths,
the same gap. Below 1280 one column. The header spans both columns.

**Phone (390).** One column. Each card is collapsed to a 44 px row: the area name and one line (the calibration mark, "no station-level truth", or the area total), and opens in
place (accordion, one open at a time) to its blocks, each beginning with its own basis line. Rows keep the fixed order. No horizontal scroll; blocks are lists, not tables.

## What the page does not do

No sort, no filter on a figure, no chart, no map, no pooled national figure ("validated for N stations in M areas"), no station names or single-station scores (held back by the key
rules), no hourly or daily claim for a substation, no release name, no word from the Validator's forbidden list in any string, tooltip or aria-label.

## Acceptance (Playwright, ja and en, 1440 and 390)

1. The Validation tab appears in Monitoring only where the served shape has content, and `/monitoring/validation` opens on it (`/docs/validation` redirects to it); the Method page links to it.
2. One card per area, ten of them in the fixed order, identical across languages; the header's two count lines are never added.
3. No control sorts; the order does not change with the data (test: swap two areas' figures, the order stays).
4. Tokyo carries the calibration mark from the key; no other card does. Hokkaido shows the no-station-level-truth line; Tohoku shows a count only; the n-0 areas show the
   no-comparison text in the whole-station block and their figures in the partial block.
5. n is beside every figure; an n below `validation_panel.small_count_below` is bold with the small-count words; r, ratios and range ends have two decimals, CV-RMSE one, and the capture is shown as published, not padded.
6. No cell carries a colour that varies with its value (computed style identical for every figure element); the partial block's rule and ground are identical on every card.
7. The page text contains no word on the Validator's forbidden list, no release, estimate version, run id or scorer commit, and no held-back key.
8. At 1366 the cards are two columns in reading order; at 390 one column, collapsed rows of 44 px, one open at a time, no horizontal scroll.

## Open, for others

- Copy rows for the basis lines, the special cases and the header: the PM ([Zetrach-Solution/power-grid-dt-history#1249](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/1249)); the Validator rules them.
- The Lead's note "the release named in every cell" was settled on 2026-11-10: follow the Validator and decision 0038, so a member page shows scope (FY2024, estimate under
  development), no release and no as-of date.
- Okinawa's area-total caveat words: PM.
