# 0020. A table's sensitivity and its usage are separate properties, and truth-set membership is derived by rule

- Date: 2026-10-06
- Decided by: project lead
- Status: accepted, amended by 0069 (the list `FORBIDDEN` and its contract C31 are gone; the `usage` column stays)

## Context

The project lead remembered TEPCO's measured flow as having been marked NDA or proprietary
although it is public, the marking having only ever been meant to keep it apart from the
estimating side. The first two drafts of this record misread what the database holds; review
on [Zetrach-Solution/power-grid-dt-history#128](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/128) and two read-only investigations corrected them, and every claim below was
re-measured against the database on 2026-10-06.

- **No public flow data is filed as confidential.** The label the project lead remembered most
  likely comes from `proprietary.utility_flow`, commented `専有。学生不可視` and catalogued <!-- cjk-ok: data -->
  `sensitivity='proprietary'`. That table is **empty** (0 rows, 24 kB): a placeholder that
  `db/init/07_tables_proprietary.sql` creates for flow a utility provides to the lab directly,
  which could genuinely come under an agreement. The flow data the project uses has always
  been in `public_data`: first `public_data.utility_flow` (catalogued `public`; dropped on
  2026-07-20, though the catalog still lists it), now `public_data.flow_measured` (catalogued
  `public`). TEPCO's FY2023 rows survive in `flow_measured` and in
  `data/archive/utility_flow/tepco_fy2023_utility_flow.csv.gz`. What the project lead
  remembered as a marking is most plausibly migration 0013, which in July moved TEPCO's LT
  truth into the `validation` schema: a firewall, which is about usage.
- **The firewall governs usage, not confidentiality.** `validation.flow_lt_truth` is the view
  `public_data.flow_measured WHERE is_lt_truth`, and the estimation input is the same table
  `WHERE NOT is_lt_truth`. `FORBIDDEN` (`governance/firewall_scope.py`) lists ten tables, and
  four of them are fully public: METI 6-1/6-2, OCCTO area supply and demand, EGC area demand by
  voltage, and the raw OCCTO area demand table. "Public, but for evaluation only" is a category
  this repository already had without a name.
- **The truth flag is set differently in different areas, and only one rule is in the
  repository.**
  - TEPCO FY2023, 535 devices: set by `db/migrate_005_tepco_fy2023_rescue.sql`, with a stated
    rule (main transformer banks are truth; doubtful cases are flagged too, because masking too
    much costs nothing and leaking is fatal). Its own caveat applies: the FY2023 classification
    must be re-verified before FY2023 is ever estimated.
  - TEPCO FY2024, 3,608 transformers: no writer in the repository. These rows carry no
    secondary voltage.
  - Chubu, Chugoku, Hokuriku, Kansai, Kyushu, Okinawa, Shikoku and Tohoku, 652 transformer
    banks: no writer in the repository. In each of these areas' existing truth sets, every
    flagged device is a transformer bank with a secondary voltage of at most 33 kV, and every
    such bank in their files is flagged.
  - Hokkaido: no device is flagged. Hokkaido has no truth set.
- **That 33 kV pattern describes the existing sets; it is not a rule for new devices.** Applied
  to Kansai's 154 kV-and-above file, it selects 16 devices that are not distribution
  substations: hydro-plant step-up transformers whose 11 kV side is generator voltage, and
  154 kV intermediate substations. Whether a device belongs in the answer key is a question of
  its identity in the substation register; its voltage can only check that answer.
- **Nothing checks the flag itself.** Contract C1 checks that flagged rows never reach the
  estimation input, which holds by construction of the view. A truth device that was never
  flagged reaches the input anyway, and C1 cannot see it.
- **Kansai's 130 mis-typed transformers are in the estimation input, and inert by accident.**
  They were typed as lines because their file labels its number row `略号`. Running the <!-- cjk-ok: data -->
  engine's residual step with and without them gives bit-identical output, because they carry
  no flow direction and the engine skips any line without one. None is scored. But filling that
  field, or adding a name-based fallback, would let them in — and the Gifu `落合` hydro plant <!-- cjk-ok: data -->
  would then land on Hyogo's `落合` distribution substation through a `norm2` key collision. <!-- cjk-ok: data -->
- **The catalog records sensitivity but not usage**, and seven of the ten `FORBIDDEN` tables
  have no catalog row at all. Usage lives only in a hand-maintained Python list and in schema
  names, so nothing checks that the two agree.

## Decision

1. **Sensitivity and usage are recorded separately.** Sensitivity answers who may see a
   table: `public`, `lab` (derived substation-level outputs, which institution policy keeps
   inside the lab), or `proprietary` (the NDA smart-meter data, large-customer records, and
   anything a utility provides under agreement). Usage answers what it may be used for. A
   schema expresses a lifecycle layer; it is not a place to record either property.
2. **The catalog gains a `usage` column**, with the values `estimation_input`,
   `evaluation_only`, `source`, `reference` and `retired`, and a row for every table in
   `FORBIDDEN`. `source` marks a base table that holds an answer key among other rows, so that
   an evaluation-only view is built from it; the estimating side reaches its other rows only
   through a view. A contract checks that `FORBIDDEN` equals the catalog's `evaluation_only`
   and `source` sets together, so the list and the catalog cannot drift apart, and checks,
   from the database's own view dependencies, that every relation an `evaluation_only`
   relation is built from is itself `evaluation_only` or `source`. That closure is what keeps
   a new base table from carrying truth unmarked. This labels tables; it grants nothing. The permission table in
   `governance/firewall_scope.py` remains the only place an exception to the firewall is
   granted, as it is today for the two TEPCO calibration scripts (`dd_monthly_factor`,
   `p7_hourshape_tepco`), and marking a table `evaluation_only` neither replaces nor widens it.
3. **Classification of the tables involved:**
   - `public_data.flow_measured`: `public`, `source`. It holds every truth device's values
     alongside the estimation input's, so it enters `FORBIDDEN`: the estimating side reads
     `public_data.flow_estimation_input`, never the base table. Today that is so by practice
     only. No engine code names the base table; the code that does is the three ingest
     scripts that write it, the map builder, the role probes and the database inventory.
     None of them is inside C17's reachable set: the engine's input is the view, whose
     producer is a migration under `db/`, and C17 records `db/` producers without following
     them. Adding the base table to `FORBIDDEN` was tried against main during review of [Zetrach-Solution/power-grid-dt-history#128](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/128),
     and C17 reported the same 42 modules and 0 violations before and after, so no
     permission-table entry is needed. That holds while the migration defining the input
     view stays under `db/` and nothing in the reachable set names the base table, which is
     what the entry exists to catch. It is enforced before the flag
     is dropped, because from then on the base table is an unmarked superset of the answer
     key that neither C1 nor C17 would otherwise see. The table's content is unchanged.
   - `validation.flow_lt_truth`: `public`, `evaluation_only`. **It stays in `FORBIDDEN`.**
     That the data is public does not bear on the firewall: the firewall protects the claim
     of how far public data alone can reach, and an estimator that reads the truth it is
     scored against makes that claim circular. Nor does it take the view out of decision
     0019's restricted zone: the values are public, and what is restricted is the
     designation, which devices form the answer key.
   - `proprietary.utility_flow`: **left as it is.** It is empty, and its label matches what
     it was made to hold.
   - The catalog row for `public_data.utility_flow`, a table that no longer exists, is
     removed.
4. **Truth-set membership is recorded per device and derived by code from a declared rule for
   each of the ten areas**, keyed on the device's identity in the substation register, with
   the voltage pattern kept only as a consistency check. A versioned mapping records each
   device's membership, the rule and rule version that produced it, and why. A contract fails
   if any device's flag disagrees with its area's rule in either direction, so an unflagged
   truth device fails the build instead of passing silently into the estimation input.
   - **The mapping is itself evaluation-only.** It names every device that has an answer
     key, which reveals strictly more than `validation.truth_completeness`, already in
     `FORBIDDEN` for revealing which stations have one. It is created in the `validation`
     schema, catalogued `evaluation_only`, added to `FORBIDDEN`, and covered by the contract
     of decision 2 from the migration that creates it. Within what that contract ranges over
     (every relation in the `validation` schema, and every relation an `evaluation_only`
     view is built from), a relation without a usage fails rather than passing. Outside that
     range the contract sees nothing: today 66 of the database's 139 relations have a
     catalog row, and cataloguing all of them is separate work, not decided here.
   - **How the estimation input excludes truth once the flag leaves the rows.** The two views
     are redefined over the mapping: `validation.flow_lt_truth` as `flow_measured` joined to
     the mapping, and `public_data.flow_estimation_input` as `flow_measured` with the
     mapping's devices removed. The estimating side reads the input view, never the mapping
     and never the base table. C1 is rewritten to check the input view against the mapping
     instead of against the flag, and the flag is dropped from the measured rows only after
     version 1 reproduces it exactly, both views have been switched, and the base table is in
     `FORBIDDEN`.

## Consequences

- **Version 1 reproduces today's flagged set exactly, area by area**, proven by comparing the
  two sets before anything else moves: migrate_005's rule for TEPCO FY2023, carrying its
  re-verification caveat; for TEPCO FY2024's 3,608 transformers and for the eight other areas'
  652 banks, an explicit list marked "rule not yet recovered", cross-checked against the 33 kV
  pattern; and for Hokkaido, an explicitly empty set. A list is not a rule, and the record says
  so rather than pretending otherwise.
- **No content change to the answer key is proposed here.** The 16 Kansai devices the 33 kV
  pattern selects are not distribution substations and do not join it. The four Chubu
  275/33 kV transformers in its backbone file (`南武平町`, `下広井`, `金山`, `牛島町`) are undecided <!-- cjk-ok: data -->
  until their identity in the register is checked. Any addition is a content change and needs
  the project lead's explicit approval, and a validation result must be able to say which rule
  version it used.
- **The guard for the Kansai rows is contract C30** (a device with a secondary voltage must be
  a transformer). It lands after [Zetrach-Solution/power-grid-dt-history#130](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/130)'s retype has been reloaded, because it fails on those
  rows until then.
- The work is one migration (the catalog `usage` column, catalog rows for every `FORBIDDEN`
  table, and its contract; the membership mapping, its `FORBIDDEN` entry and its contract; the
  two views redefined over it; `flow_measured`'s `source` row and `FORBIDDEN` entry; the stale
  catalog row). It
  rides in the same backup-and-apply session as phase 1 rather than asking for a second one.
  The two terms it introduces were added to `docs/GLOSSARY.md` with this record.
- Ingest scripts stop depending on a flag stored on the measured rows, which removes the class
  of defect where reloading a partition changes the answer key as a side effect.
