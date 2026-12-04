---
name: project-methodology
description: One estimation methodology (started 2026-07-09), a 3-way classification policy (pure residual / residual + bundling / other), full-year validation, and the answer to accuracy × generality (a universal procedure × local parameters)
metadata: 
  node_type: memory
  type: project
  originSessionId: 3a6cee84-7c88-4393-b3a5-d220f04700fe
---

# One estimation methodology (second generation = built on the FY2024 public-data unification; the professor's direction, 2026-07-09)

## Design principles (agreed with the professor)
- **The answer to the false dilemma of accuracy × generality**: universality is required of the "procedure (the recipe)", and the "parameters" are computed by the one recipe from each area's public data (for example the implicit LF = the median over matched stations of (estimate/opcap)). Area-specific exception code is forbidden in the method layer and allowed only in the ETL / name normalisation layer.
- **The 3-way classification is assigned by a decision tree over observable conditions** (never by area label): C1 pure residual = the station's own bus closes / C2 residual + bundling = the group closes + split by capacity (conservation within the bundle) / C3 other = capacity × LF × shape (no local conservation) / C0 not estimated.
- Partial pooling of the parameters (partial pooling: w=n/(n+κ)) and a τ transferability measure (degradation when parameters are swapped; compatible with no-LOO) to be introduced later.
- **Full-year accuracy** (the professor's addition): validate on the whole data, not only the representative week. A full-year "estimate" exists naturally only for C1 → roll out class by class.

## Implemented (2026-07-09)
- `analysis/unified/method_policy.py` = the single definition of the 3-way classification (MCLASS, 20+ label mapping). Boundary call: caplf_relevel / caplf_x_residual_shape use residual information in part but have no local conservation → C3 (with a note).
- **Assignment (denominator 6,609 nodes; layers sum correctly)**: C1=1,710 / C2=460 (Chubu bundling 456) / C3=4,087 / C0=352.
- **Representative-week accuracy by layer**: C1 overall median APE 41.2% (166 validated), but **TEPCO C1=9.4% (32 stations) vs Kansai C1=44.8% / Kyushu 53%** → the difference = whether the S4 blind gate applies (only TEPCO is gated). **The next main front = making the S4 blind gate universal nationally** (recertify each area's C1 into true C1 and a demoted group). C2 has only 9 validated stations (APE 110%, Chubu 77tr anchors) = thin evidence.
- **First full-year validation** `analysis/unified/tepco_tier1_fullyear_validate.py`: 44 TEPCO C1 stations validated over the FY2024 full year, 8,760h (the frozen sign assembly applied to the whole period; bank ground truth; no leak). **34/44 stations (10 = no truth, consistent with S4): median annual level APE 12.3%; seasonal APE flat at 13.9 to 15.2% (the frozen summer week does not break down in winter = direct evidence of no single-week overfitting); hourly CV-RMSE 32.2%; r 0.858**. Mind the `*own_all` sentinel in the assembly table = Σ of all the station's own measured lines (the own_net type).
- artifacts: output/method_policy/{class_assignment,class_accuracy_repweek,tepco_tier1_fullyear}.tsv

## Reclassification area by area (the professor's direction 2026-07-09: the 3-way classification outside TEPCO is the old version = wrong → redo it one area at a time with a strict topology check, measuring per area how far the residual method applies)
- **A universal algorithm established** `analysis/unified/reclass_kyushu.py` (its core is area-independent): build a graph from the official line inventory (with endpoints) → remove measured lines → connected components of the unmeasured subgraph: a single component = C1 candidate / boundary fully measured = C2 candidate (bundling) / leaking = C3. + A blind gate (LF∈[0.05,0.65], negative-value share <25%) + full-year FY validation for stations with truth + a structural measure (cycle dimension).
- **Findings in Kyushu (area 1, 2026-07-09)**:
  - Material: the transmission line CSV zip (soudensen, unused until then = **the complete line table, with from → to endpoints**, 832 lines) + measured lines 379/385 matched + transformer truth at 76 stations.
  - Classification: C1 candidates 216 / 103 through the gate; C2 candidates 210 (but the median component has 170 nodes = far too big to use → in practice the same as the current area macro residual); C3 123; **238 outside the topology (they appear at no endpoint of the transmission network = remote-island distribution towers and the layer directly under 6.6kV; legitimately outside what the line table covers)**.
  - **★Central finding: closure in the line table is necessary for C1 but not sufficient.** Whole-data validation of the 9 closed stations with truth: median APE 353%, clean 1/9 (西新 1.2%). 上岡 = inflow 23.0 vs truth 11.1, 堅粕 20.7 vs 4.3 → **through-flow contamination into downstream outlets the public line table does not list (22kV distribution feeders)** = the TEPCO Utsunomiya / Tsuchiura type occurs systematically in Kyushu. The blind LF gate lets a station through when opcap is large (上岡 LF 0.57). <!-- cjk-ok: data -->
  - **Provisional conclusion on the residual method in Kyushu**: certifying blind C1 at station level is impossible because the line table is incomplete (and bank-level truth is not as broad as TEPCO's). What Kyushu can do = direct measurement (76 tr stations) + the area macro residual (level calibration) + capacity × LF. The tree hypothesis does not rescue it (the constraints are the measurement density of 45% and the completeness of the line table). Loop share: Kyushu 36.7% vs Tokyo 35.6%, about equal (beware the effect of yosochoryu fragmentation; do not over-read it).
  - artifact: output/method_policy/kyushu_reclass.tsv. Known issues: time coverage 7,370/8,784h (missing hours filled with 0 → the time mask needs improving); break down the 238 outside the topology (match against island codes); C2 needs a component-size threshold (≤5 or similar).
- Next areas: **Kansai** (tr truth at 406 points = the richest; the distribution of the est/truth ratio would measure the through-flow contamination rate statistically) → Tohoku (the _line CSV of the line table already collected) → …

## Next stage (in priority order)
1. Apply the S4 blind gate (capacity LF band / dedicated lines / negative-value share / mirroring) universally to the residual family of the 9 areas → recertify C1.
2. Roll out full-year validation (utility_flow holds a full year for every area → C1 truth and estimate can both go full-year).
3. Partial pooling of LF / shape (κ chosen across areas). 4. A τ transferability baseline. 5. Strengthen C2 bundling validation (Chubu 77tr, 28 anchors).

## History (first generation = B1 to B8, FY2023, private data)
Residual method + 8 motifs + B7 through-flow correction + B8 generation correction; CV-RMSE 40.5% (1,149 stations) → [[project-tepco-pipeline]]. FY2024 public-data unification; S4 blind gate, 44 stations, APE 9.5% → [[project-tepco-fy2024-unify]]. redist_exp 00-10 = leak-free B7/B8 comparison. The caliber-consistency rule = [[project-kyushu-expansion]].

Related: [[feedback-no-loo]] (LOO forbidden; τ is a separate methodological measure) [[project-national-unification]]
