# 0004. Scoring protocol: a full-year window, one CV definition, no unbacked daily or hourly claims

- Date: 2026-09-11
- Decided by: project lead
- Status: accepted

## Context

H0 (IWA-67, PR [Zetrach-Solution/power-grid-dt-history#21](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/21)) re-scored the ten published runs from code. The published
counts reproduce, and `docs/key_numbers.json` does not move. But the re-score
found three places where the protocol was ambiguous or had nothing behind it, and
one place where the record was wrong.

1. **The window.** `canonical.metric_catalog` defines APE, r and CV-RMSE over a
   168-hour representative week. The scorer behind the map's validation tab, and
   behind H0, uses the whole fiscal year, with sensor faults in the truth masked.
2. **Two CV definitions.** The monthly CV uses the sample standard deviation in
   the run registry and the population standard deviation in
   `dt/validate/examiner_harmonize.py`.
3. **Daily and hourly claims.** IWA-57 says the estimate is "daily within 12%,
   hourly within 30%". The protocol defines no metric for either, and nothing in
   the repository computes one.
4. **The registry.** The monthly blind metrics in the ten published registry rows
   score an intermediate model inside `stage2_monthly_blend.py`, not the stored
   runs. Persist copied them from a file.

## Decision

1. **Window.** Station-level APE, r, the peak metrics and CV-RMSE are computed
   over the full fiscal year, with the validator's fault mask. The 168-hour
   representative week is retired as a scoring window. The definitions in
   `canonical.metric_catalog` are changed to say so.
2. **CV.** Monthly CV uses the sample standard deviation (n − 1), everywhere.
3. **Daily and hourly.** These claims are withdrawn. No document, slide or map
   text states a daily or hourly accuracy figure until two things happen:
   - the validator proposes a metric for each, with its definition, denominator
     and strata;
   - the project lead approves it.
4. **The registry.** The regenerated monthly blind metrics replace those in the
   ten published registry rows. The values they replace are kept, with the date
   and this record's number, so the change can be audited and reversed. From now
   on the registry's monthly metrics come from the scorer run on the stored run,
   never from a file (IWA-79).
5. **What follows from 4.**
   - `docs/ACCURACY.md` is brought into line with the regenerated values.
   - The map's validation tab is regenerated from the published runs.

## Consequences

- **The validator:**
  - moves `examiner_harmonize.py` to the sample standard deviation and shows
    which values that moves;
  - writes point 4;
  - proposes the daily and hourly metrics.
- **The platform engineer:**
  - the `metric_catalog` definitions, by migration;
  - regenerating `output/validation/val_daily_fy2024.json` and rebuilding the map
    once point 4 is written.
- **The estimation scientist:**
  - `docs/ACCURACY.md`;
  - persist scoring the run instead of copying a file (IWA-79).
- Nothing in `docs/key_numbers.json` moves. The monthly CV falls in some areas
  and rises in others (Kyushu and Shikoku rise). The professor hears the new
  monthly figures before they are quoted anywhere.
- Paper A uses the frozen database, and this record does not touch it.

## Evidence

- PR [Zetrach-Solution/power-grid-dt-history#21](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/21) and the validator's H0 write-up on IWA-67.
- The project lead's answers, 2026-09-11.
