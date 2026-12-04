---
id: member-wording-claims
status: accepted
classes: [claims]
paths:
  - docs/product/copy/**
  - web/**
  - tests/**
  - docs/GLOSSARY.md
---

# Envelope: claims in member-facing copy that repeat an existing source

## Scope

Wording that members see on the page, on the method page, in the method PDF or in file headers. It must repeat a claim the project already holds:

- a figure that is in `docs/key_numbers.json`, placed through `{kn:}`;
- a statement of accuracy, coverage or trust whose wording is the Validator's own ruling, quoted from a Validator verdict or ruling file that the pull request cites.

It also covers a row appended to `docs/GLOSSARY.md` for a term that covered copy uses and that the glossary does not already hold. The pull request removes or changes no existing line of the glossary; changing or removing a row stays with its owner, the writer.

## Limits

A covered change holds to all of these:

- Every figure is a `{kn:}` placeholder. No digit is typed for a quantity.
- Every statement of accuracy or trust cites the Validator's verdict or ruling it repeats. The citation is a link the Reviewer can open (a comment on a pull request, or a file in the repository) to a ruling that is still in force.
- The copy keeps that ruling's denominator and scope. Where the ruling concerns a comparison with measurements, the copy also keeps the mark that the Tokyo area is the calibration area and that the comparison there is not independent.
- Translations use `docs/GLOSSARY.md` terms.
- The Validator's READY is on the pull request, as decision 0040 §2 already requires for these paths.
- Every copy pin under `web/` (such as the commit that `web/scripts/strings-from-docs.mjs` reads the copy from) points at a merged commit, and the rows it serves are rows already approved there.

The files listed in `paths` are covered only for changes inside this scope. A change to a listed file that falls outside the scope is not covered, and it goes to the project lead.

## Excludes

These stay with the project lead:

- a new kind of claim: the first time members are told a figure or a statement of accuracy that no earlier copy carried. One kind is approved here in advance: the area-level accuracy panel of the demo checklist ([Zetrach-Solution/power-grid-dt-history#799](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/799) item 18), with figures from the `validation_panel` key rows, and claims, forbidden words and counts from the Validator's ruling `accuracy_panel_claims_2026-11-10.md` at sha256 `4f84545b010e5317ec4e962958a44776d33d196480bd80b467aec18784557248` (a ruling with any other content is not covered), as cited in the body of [Zetrach-Solution/power-grid-dt-history#1249](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/1249) and restated in the Validator's verdict on [Zetrach-Solution/power-grid-dt-history#1253](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/1253);
- changing `docs/key_numbers.json`, the golden baseline or the estimate's values;
- whether or not an earlier claim exists:
  - any accuracy figure or claim for a single substation in one hour or one day (decision 0004 point 3);
  - any ranking, or best and worst, of areas or substations;
  - any comparison with a utility's published available capacity, or claim of agreement with it;
  - any estimate version on a member page;
- anything in decision 0042 §3.
