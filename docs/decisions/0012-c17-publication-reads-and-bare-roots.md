# 0012. C17 accepts one publication read, and skips a bare root only when it is joined further

- Date: 2026-09-13
- Decided by: project lead
- Status: superseded by 0069

## Context

Pull request [Zetrach-Solution/power-grid-dt-history#53](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/53) (IWA-108) teaches contract C17 to see paths built from parts and to
treat the files behind examiner statistics under `data/` as forbidden. Two parts of
it needed the project lead:

- **Reads under `docs/`.** The estimating side's closure now includes
  `dt.registry.runs`, and `dt trail` reads `docs/key_numbers.json`. That file also
  carries capture ratios computed against an examiner statistic. Declaring the read
  needed a new kind of exception, `PUBLICATION_READS`. The two alternatives were
  worse: following the file's producer would pull validation output into the closure,
  and a `None` producer would add a debt-ledger line.
- **The bare data root.** A data-root helper (`ROOT / "data"`) read, as a directory,
  as touching every forbidden family. Head `a7be1b2` skipped the bare root. A live
  review showed that the skip also let a listing of the root pass unseen, including
  `glob('_area_jukyu/*.csv')`, which names a forbidden family.

## Decision

1. **`PUBLICATION_READS` is accepted,** with one entry: `docs/key_numbers.json`, read
   by `dt.registry.runs`.
   - The read takes only the `_provenance` run-id list for `dt trail`
     (`dt/registry/runs.py:344-349`). It does not reach the estimate.
   - **The entry is temporary.** It is removed once `dt trail` reads the published run
     ids from the single-source-of-truth table (IWA-133).
   - Any further entry is a widening, reserved under 0010 §2.2.
2. **A bare root is skipped only when it is joined further.** This applies to `data/`
   in C17a and to `artifacts/` in C17b.
   - A bare root, or a name bound to it, that is the receiver or the argument of a
     listing call (`glob`, `rglob`, `iterdir`, `os.listdir`, `os.walk`, `os.scandir`)
     is still flagged.
   - A fallback written with `or` is resolved as a conditional expression is.
   - Self-test 13 plants both, and C17c's minimum rises to match.
3. **`docs/DATA_CONTRACT.md` §5.1 describes the detector,** its four tables
   (`ARTIFACT_PREFIXES`, `FORBIDDEN_FILES`, `ALLOW_FILES`, `PUBLICATION_READS`) and
   its known limits. The platform engineer edits it.

## Consequences

- [Zetrach-Solution/power-grid-dt-history#53](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/53) merges under 0010 once the narrowing in point 2 is on its head, CI is green,
  and the lead assistant has run C17 and its self-test live.
- The forms C17 still cannot follow, such as function return values, `.parent` and
  the silent cut-offs in name resolution, are tracked on IWA-133. Each is closed with
  a self-test that plants it.

## Evidence

- The project lead's choice, 2026-09-13, of the lead assistant's recommendation on
  both points and on the §5.1 description.
- PR [Zetrach-Solution/power-grid-dt-history#53](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/53): the review of `beb7b73`, the review of `a7be1b2`, and the live probes
  posted with it. IWA-108 and IWA-133.
