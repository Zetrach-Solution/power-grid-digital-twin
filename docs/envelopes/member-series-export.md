---
id: member-series-export
status: accepted
classes: [claims]
paths:
  - dt/api/series_export.py
  - dt/api/app.py
  - dt/api/routes/exports.py
  - dt/api/store.py
  - dt/api/openapi.yaml
  - dt/disclosure/**
  - docs/product/copy/workbench.md
  - docs/product/proposals/station-level-export.md
  - docs/proposals/2026-11-08_member_station_export.md
  - web/**
  - tests/unit/test_api_series_export.py
  - tests/unit/test_disclosure.py
---

# Envelope: the member series export

## Scope

The hourly series export for signed-in members: `GET /v1/export/series` (scope `station` or `area`), its file header and copy rows, the size limit, the audit line, and the web side's download button and Download tab. It is the work that [Zetrach-Solution/power-grid-dt-history#1190](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/1190) (requirement) and [Zetrach-Solution/power-grid-dt-history#1191](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/1191) (design) set out.

## Limits

A covered change holds to all of these:

- **Members only.** The route answers only signed-in members, behind the gateway, and nothing in the change serves it without login.
- **Data stays private until ESI phase 4 ends.** The change makes no public tier, mirror or bulk file.
- **Columns.** The file carries only:
  - `station_key` and `hour_jst`;
  - the three `estimated_*` columns, read from the publication database;
  - `basis` as its stored code.

  A further designation column comes only from a member-safe read model that the Validator has ruled on.
- **Figures.** No figure in the file header or the copy is typed by hand: it comes from `docs/key_numbers.json` through `{kn:}`, or from the build.
- **Terms.** The terms line is "for the member's own use, not to be redistributed" until the project lead decides the licence.
- **Audit.** The audit line records the member's subject. The route answers 503 until the audit location passes its preflight and the size limit is defined.
- **Copy and page text.** The only copy rows that may change are the `Series export, ...` rows and the download button's labels. No row or page text that states accuracy, coverage, trust or validation changes under this envelope, in `docs/product/copy/` or in `web/`.
- **Copy pins.** Every copy pin under `web/` points at a merged commit, and the rows it serves are rows already approved there.

The files listed in `paths` are covered only for changes inside this scope. A change to a listed file that falls outside the scope is not covered, and it goes to the project lead. `dt/api/app.py`, `dt/api/store.py`, `dt/disclosure/**` and `web/**` carry more than the export.

## Excludes

These stay with the project lead:

- making any part public, or sending files to anyone outside the members;
- a column that reads validation, examiner or NDA data;
- changing the licence or the terms line;
- anything in decision 0042 §3.
