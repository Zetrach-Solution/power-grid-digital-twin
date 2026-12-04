# 0011. Published figures are corrected from key_numbers.json, or removed

- Date: 2026-09-13
- Decided by: project lead
- Status: accepted

## Context

The inventory for foundation ledger rows 9a–9e and 10 (IWA-135) found 62 occurrences
of accuracy and coverage figures across the repository, 34 of them on published
surfaces: slides, documents, reports and the map. Some were hand-typed and disagree
with the database (IWA-137). Others quote results from an older protocol or a
different configuration, or, in one case, a correlation between two public
statistics that is not the project's estimate at all (ledger row 9a). `CLAUDE.md`
already says that published figures come only from `docs/key_numbers.json`. What was
missing was the rule for correcting the figures that break it.

## Decision

For every figure on a published surface:

1. **Where `docs/key_numbers.json` carries the value,** the figure is generated from
   it, never retyped.
2. **Where it does not,** the figure is removed, or marked "not yet recomputed"
   until an entry exists.
3. **No figure is typed by hand,** in either case.

A new entry in `docs/key_numbers.json` comes only from `dt/publish/gen_key_numbers.py`
and is itself a change to a published figure, reserved to the project lead under
0010 §2.1.

## Consequences

- The writer turns the IWA-135 inventory into one correction bundle per owning role,
  and each owner applies the corrections to its own files.
- **Until the project lead decides on them,** the two figures proposed as new entries
  (TEPCO H0 full-year accuracy, and the monthly CV regenerated under sample SD,
  decision 0004) are marked "not yet recomputed".
- **Figures that describe something else are removed from every accuracy claim,**
  not relabelled. That covers the municipal correlation of ledger row 9a, and the
  superseded capture and TEPCO figures of rows 9d and 9e.
- This does not change any figure in `docs/key_numbers.json` itself.

## Evidence

- The project lead agreed to item 2 on the decision list, the correction principle for
  published figures (project lead, 2026-09-13, Lead session).
- IWA-135 (the inventory), IWA-137 (hand-typed figures that disagree), IWA-119 (the
  foundation ledger, rows 9a–9e and 10).
