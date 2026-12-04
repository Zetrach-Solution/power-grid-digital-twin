---
name: validation-under-imperfect-truth
description: A methodology for evaluating the accuracy of the distribution-substation demand estimate honestly when the ground truth is partial, uneven, or measures something else. Use it when validating a new area, when evaluating accuracy, when writing a paper's validation chapter, when asked whether the estimate can be trusted, to give its accuracy or to validate it, and when you are about to conclude too quickly that a high APE means a bad estimate. It covers separating shape from level, diagnosing partial truth, decomposing the error, rescue by aggregation, and matching the scale of a claim to the scale of its validation. Strictly leak-free.
---

# Validation methodology under imperfect ground truth

In a distribution-substation estimate driven by public data, the ground truth is asymmetric: plentiful in TEPCO, and elsewhere scattered, partial or measuring something else. **Do not jump to "high APE = bad estimate".** Use the framework below to keep the quality of the estimate apart from the quality of the validation data, and evaluate honestly.

## 1. Stratify ground truth into tiers (a statement of confidence)
- **T1 per-station measurement** (TEPCO LT = the whole station's demand, directly) / **T2 aggregate energy balance** (Σ estimate vs area demand) / **T3 proxy or not validated**.
- A claim follows its tier. Do not pretend to the same accuracy in every area.

## 2. Always separate shape (r) from level (APE/CV-RMSE)
- **r (waveform correlation) = shape**; **CV-RMSE/APE = level**. Give both (a single metric invites misdiagnosis).
- **High r, high APE** = the shape is right and only the level is off → usually **a problem of ground-truth quality or of calibration, and the estimate's waveform is correct** (e.g. Okinawa r 0.84 / CV 412%).
- **Low r** = the shape is genuinely missed (e.g. Tohoku r 0.32) = genuinely weak.

## 3. Diagnose partial truth (the key to avoiding misdiagnosis)
When the public "ground truth" is **the flow of a single transformer ≠ the whole station**, the estimate (the whole station) looks large and the APE swells. **That is not an error of the estimate.**
- Flags: load factor (truth / capacity) < 0.05, or truth < 1 MW with estimate / truth > 5. An inter-tie transformer (tie) is not demand truth → exclude it.
- Exclude these and give the "true accuracy". Only if it is still high after exclusion is the estimate suspect.

## 4. Decompose the error into level (bias) and shape (disp)
`CV-RMSE² ≈ bias² + disp²`, where bias = |mean(pred) - mean(truth)| / |mean(truth)| and disp = the remainder.
- **If bias ≫ disp, the error is dominated by the level** (the shape is good). An estimate from public data is almost always like this (e.g. TEPCO 26 vs 16, Okinawa 400 vs 80).
- → Place the claim on the observability of the shape (profile). Claim per-station level only in areas whose ground truth is complete.

## 5. Aggregation rescues the level (make each claim at a scale that can be validated)
Per-station errors are roughly uncorrelated → **in aggregate (bus, prefecture, area) they cancel, and the energy balance holds**.
- E.g. Okinawa: per-station CV 412% → aggregate error (Σ all estimates vs area demand) ~2%.
- **Validate policy and area claims at an aggregate scale** (66/110 kV buses, prefectures, areas). Limit per-station accuracy to areas whose ground truth is complete. Hold to **the scale claimed = the scale validated**.

## 6. A baseline and freedom from leakage are mandatory
- Always add a comparison with a baseline (the capacity prior c×LF / top-down disaggregation) to show the gain. **The shape (r) is the contribution that can be defended against the capacity prior (r≈0).**
- The estimate is **generated without using ground truth at all, then compared with it afterwards**. Tuning parameters on ground truth is forbidden ([[project-tepco-rules]], the LT_true ban). Keep blind tests and holdouts leak-free.

## Where it is implemented
`analysis/paper/nationwide_validation.py` (national CV-RMSE/nMAE/r, the baseline, and the bias/disp decomposition), `analysis/unified/t2_capture.py` (aggregate capture ratio), `analysis/unified/partial_truth_flag.py` (partial truth). Paper strategy: [[project-paper-flagship]]. Related: [[dt-integration-audit]] (the partial-truth trap).
