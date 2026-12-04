# Station-level export for members

Product manager, 2026-11-08. This file sets out the product requirement behind the project lead's yes of 2026-11-08,
given in the Lead session: station-level hourly values may be exported, and the export is open. That is the decision
0027 class 6 yes the Reviewer asked for on [Zetrach-Solution/power-grid-dt-history#1155](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/1155). It covers two builds, which have different owners:
- the station grid's export of the filtered list (`docs/design/spec-station-grid.md` item 8);
- the hourly series export.

## Who gets it

- **Every signed-in member, now.** No extra tier, no request form, and no per-member approval.
- **The public tier: not before ESI period 4 ends.** The confidentiality ruling of 2026-11-06 keeps the data for
  members until then. The method stays public. This is the Lead's reading, given to the project lead as the default.
  It changes only if the project lead says otherwise.
- **An unauthenticated request gets no export.** The route checks the session before it reads any row.

## What is exported

1. **The grid's filtered list.** These are the grid's own rows and columns, for the filters in force, as CSV and
   GeoJSON. Each row carries the caveat and the data date. A header block names the filters and the data date.
2. **The hourly series.** For each substation it covers FY2024, hour by hour: estimated net flow, total demand and
   PV, in MW. The scope is one substation, the substations in the grid's filtered list, or one area. Each file carries
   the caveat, the data date and the units in its header.

## Rules every exported file follows

- **The held-back rule applies to every column, in every file.**
  - A measurement held back for checking is never exported, for any substation, in any column.
  - What a member may see of the held-back designation is settled in rule 5 of the design note
    (`docs/proposals/2026-11-08_member_station_export.md`, [Zetrach-Solution/power-grid-dt-history#1191](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/1191)): three columns per station, in the card's words.
    The export carries exactly what the grid and the card show, and nothing more.
  - `dt/disclosure` checks every export before it leaves.
- **The basis is the register.** Rows and files are keyed by the register key. A member export reads the
  publication tables, which are already keyed that way (the member API's series route reads the same table), and
  never reads the internal hourly export or the engine-id basis. That basis differs from the register coverage,
  and parts of the bridge are one-to-many (`docs/DATA_CONTRACT.md` section 2). A file covers the stations of the
  request that have a series; each file says how many it holds and how many of the request were left out, and why.
- **There are no internal fields.** A member file never carries a run id, an estimate version, a commit, a build id,
  the tier-notes hash, the engine layer or the series basis. These are the same fields `dt/api/disclose.py` removes from
  every member response (Lead's rulings, 2026-10-23). The data date takes their place.
- **No figure is typed.** Counts in a header, such as the number of rows, come from the file itself or from
  `docs/key_numbers.json`.
- **The caveat travels with the value**, in the language the member is reading. A headroom file carries
  `headroom.md`'s "Headroom, caveat, member, lead" and the footer caveat (`workbench.md`). A file of hourly series
  carries no headroom value, so it carries the footer caveat only, beside its own model-estimate sentence ([Zetrach-Solution/power-grid-dt-history#1203](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/1203)).

## Who builds what

| Part | Owner | Notes |
|---|---|---|
| Export route, formats, limits, logging | Platform | It reads the publication tables; the internal hourly export stays internal (design note, [Zetrach-Solution/power-grid-dt-history#1191](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/1191)) |
| Disclosure check on every export | Platform, with the Validator for the held-back designation | It fails closed |
| Download button and the Download tab | Product engineer | `spec-station-grid.md` items 8 and 10 |
| Copy (file header, button, terms line) | PM | It goes in `docs/product/copy/` before the build reads it |
| Acceptance walk | PM | Member user, 8443, ja and en, 1440 and 390 |

## Open

- **Terms of use for the file.** Section 9 of the method page (licence for internal and commercial use) is not
  decided. Until the project lead decides it, each file says it is for the member's own use and is not to be
  redistributed. That default is the more restrictive of the two and can be reversed. The PM writes the line, and
  the project lead decides the licence through the Lead.
- **Size limits** for an area-wide or national hourly request: Platform's decision.
