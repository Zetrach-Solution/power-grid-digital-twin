# Hold-out contract for engine classes S, F and W

- Status: **draft** (owner: Validator). Nothing here is registered. Decision 0036 point 5 holds for the production estimate: no engine and no fitted model of any class on the production side learns from measured flows or examiner statistics outside the calibration area. Merging this document does not lift it: no production engine of any class learns from measured flows until the checks named in section 7 are built and green. It opens the path for engines that learn from measured flows (decision 0036), so it merges on the reviewer's approving verdict with the Validator's READY at its head, and the Lead lists the merge in its hourly report (decision 0047); every value in this contract is otherwise experimental design.
- Authority: decision 0036 (the answer key is a registered hold-out), decision 0037 point 3 and point 6 (selection statement; re-derivation), decision 0038 (members may see the designation).
- Class R is untouched. Discipline 1, C17 as it is today, and the class R answer key (`validation.flow_truth_membership`) stay as they are.
- Scope: engines on the production side only. The research lane is outside this contract: it reads every dataset with no sealed hold-out, and a research result is promoted frozen, then scored forward on data loaded after the freeze (decision 0050).
- Counts are never typed here. The registered counts are the ones the registration computes and records with their hash.

## 1. Principle

The integrity of the answer key comes from the fence, not from secrecy. The designation (which stations, areas and hours are held out) may be shown to members (decision 0038). Every rule below would hold if the designation were printed on the map. What is protected is the path: nothing in a held-out partition is reachable from an engine's training, tuning or feature-preparation path. The platform keeps every row readable, and members see measured values as product content (decision 0039); the fence sits at the engine's input.

## 2. The three hold-outs

| Axis | Held out | Parameter |
|---|---|---|
| A, area | every label and every examiner statistic of whole utility areas | `holdout_areas`: CHUGOKU and HOKURIKU. This is experimental design, owned by the Validator and the Estimation scientist |
| S, station | label groups in the other areas, a fixed share per area | `station_share`, working default 0.20 |
| T, time | four 14-day blocks in FY2024, one per season, with a 7-day embargo on both sides, and everything from `confirmation_start` on | blocks and `confirmation_start` (2025-04-01 JST, so FY2025 onward is the confirmation set); experimental design, owned by the Validator and the Estimation scientist; dates are never moved after registration |

Training partition = areas not in A, groups not in S, hours in neither a block nor an embargo nor the confirmation set.

## 3. Membership

1. **Unit.** A label group is a connected component of register keys, measured equipment ids and norm2 keys (`validation.station_key_map`, `kind='master'`). A group is held out or trained on as a whole. A measured device that does not bridge to a register key is neither trained on nor scored (fail closed).
2. **Selection.** Within each training area, strata are capacity tercile and label completeness (share of hours with |R| > 0.1 MW). No engine output, estimate, residual, score or validation tier enters selection, and the champion's structural gate is not a stratifier. Within a stratum, groups are ranked by `sha256(seed || split_id || area || group_key)` and the lowest `ceil(station_share x n)` are taken. A stratum smaller than the registered minimum merges with its neighbouring tercile.
3. **Group size report.** Before the freeze, registration reports the distribution of group sizes per area. If a group exceeds the registered share of an area's groups, the Validator rules on it before the freeze. The rule is not tuned afterwards.
4. **Seed.** Drawn once by the Validator from the operating system's randomness. It is recorded with its time before the membership is computed, and is derived from no data or commit.
5. **TEPCO.** TEPCO is a training area like the others: the draw runs over the union of its estimation input and its truth membership. Class R is calibrated on TEPCO truth, so R's TEPCO score on those groups is in-sample and is reported as such. The clean comparison of an S or F engine with class R is outside TEPCO.
6. **Overlap with the class R answer key.** Measured flows that train S outside TEPCO are also the class R answer key. The registration records the overlap per area. Scores on training groups are never reported. Class R reporting is unchanged.
7. **Time.** Timestamps go through the views, never the physical partitions (Kyushu January to March sits in the FY2023 partition). A training sample is excluded if its target hour, or any hour its features read, lies in a block or an embargo. An F engine registers its maximum lookback L and horizon H; L + H <= 7 days, otherwise it needs a wider embargo, registered as a new split.
8. **Earlier years.** Earlier years are training data except for groups in S and areas in A, which are held out in every year.

## 4. Registration and freezing

- `conf/holdout/<split_id>.yaml` (in git): the rule, the parameters, the seed with its time, and `membership_sha256`.
- `validation.holdout_split` and `validation.holdout_member` hold designation only, with no measured value. The split is frozen; a change is a new `split_id` with its reason, and the old split stays. A `split_id` names no version or state (decision 0026).
- Every S, F or W registry entry names its `split_id`. A non-R entry without one is a registry error.
- The Validator writes no database row. Platform applies the migration after the Validator's freeze and the Reviewer's clearance.

## 5. Fit and inference paths

1. **Fit path.** An S or F engine reads labels only through the training views (`flow_training_labels(split_id)` and its examiner-statistic counterpart). Any scaler, encoder, statistic or hyper-parameter search is fitted on what they return.
2. **Area-level statistics.** An examiner statistic or area total of a training area contains the held-out groups' flows. It is available to the fit only as recomputed from training groups. Where it cannot be recomputed, the engine is scored on the A and T axes only, and its S-axis score is not reported as independent.
3. **Inference path.** An F engine may read what is known as of the issue time, at training stations only. It never reads a held-out group's or a held-out area's measured flow, at any time, on any path.
4. **Derived labels.** A label computed from several measurements (for example the engine's KCL residual of a node, which includes lines measured at neighbouring stations) is recomputed without any held-out measurement, or the nodes that used one are dropped from that label source. Dropping only the held-out station's own column is not enough. A training station's own measurement that is physically correlated with a held-out station is not a leak: it is what spatial generalisation tests. Statistics used to prepare a label (outlier masks, sign or inclusion decisions) are computed on training hours only, or shown to give the same result.
5. **Development folds.** Tuning and model selection use grouped, time-blocked folds carved inside the training partition. Scores there are free.

## 6. Scoring and the ledger

- The held-out sets are scored only for an engine frozen at a tag, once per candidate tag. Every scoring request is recorded in the Validator's ledger: split_id, engine id, tag, time, metrics returned.
- A held-out score followed by a change to the engine makes that set a development set for that engine lineage (decision 0037 point 6). The ledger shows it.
- The confirmation set (`confirmation_start` onward) is consulted once per adoption.
- Report each axis separately, and their intersections where a denominator exists. Strata: area, measurement layer, capacity tercile, season, and whether the flow is fixed by conservation among measured siblings. A-axis results are reported per area, never as one pooled headline. Every figure carries its engine class, baseline tag, denominator and metric.

## 7. The contract's checks (C17 extension, by Platform)

C17's reachable set is split by class; class R does not change. An S or F fit path may reach the training views and nothing else of the labels: not `flow_measured`, `flow_lt_truth`, the values of `flow_truth_membership`, or any unfiltered examiner statistic. Row-level security keyed by `validation.holdout_member` is the database boundary and binds only the engine roles: the estimation role and the fit role have no SELECT on held-out rows. Every other reader (the Validator's scoring, analysts, the API, the map) keeps full read. The checker asserts its own scope and fails when it narrows.

Self-tests that prove it bites (each a planted case that must fail):
1. an S engine that reads `flow_measured`;
2. a scaler fitted on the unfiltered table;
3. a fit that joins a training view back to its base table;
4. a feature built from an unfiltered area aggregate;
5. an inference path that reads a held-out group's lag;
6. a frozen membership row edited after freezing, or rows that do not hash to `membership_sha256`;
7. an S, F or W registry entry with no `split_id`;
8. an empty or unreadable split (undeclared, never an empty pass).

## 8. Selection statement for the working default areas (decision 0037 point 3)

Estimation scientist, 2026-10-27. Before proposing CHUGOKU and HOKURIKU, the proposer saw:
- `docs/key_numbers.json` `capture_fy2024.by_region` (area-level capture against an examiner statistic; area totals, no station scores);
- `docs/key_numbers.json` `tiers.register.by_area` (validation-tier counts; counts only);
- `docs/ACCURACY.md` section 1.4 (measured-station counts by layer; counts only);
- `docs/REJECTED.md`: the failed transfer of the seasonal correction and the retracted Hokuriku-only degree-day adoption (truth-informed; the reason Hokuriku was proposed).

Not seen: `artifacts/validation/h0/strata.csv`, any per-station score, any monthly blind value, any CHUGOKU or HOKURIKU row of the run registry metrics. Not ruled out: exposure through the legacy notes under `docs/knowledge/`.

If `holdout_areas` changes, the new proposer's statement replaces this section before registration.

## 9. Open items

- Pin table-by-table ownership of the `validation` schema in the charter (the Validator owns the rule, the yaml, the read-only membership computation, the seed and the ledger; Platform owns the migration, DDL, training views, row-level security and the C17 extension).
- A per-class Protocol extension and per-class champion in the registry (forecast design, section 6) is for Platform; this contract needs only the `split_id` field.
