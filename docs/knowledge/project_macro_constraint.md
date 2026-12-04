---
name: project-macro-constraint
description: Part 4, the macro constraint = Σdistribution substations/EGC(high+low) ≈ 1.02-1.08, calibrated on TEPCO truth (full year 1.035); subtracting a PV term from the denominator is wrong; now, after the P1 level closure, 3/10 in the physical band (TEPCO 104 = matches truth); all 10 areas [95,113]
metadata: 
  node_type: memory
  type: project
  originSessionId: 61de1750-cee4-4e18-b95d-18f0a294a6d7
---

**Part 4, the "macro-constraint check": the canonical definition and where it stands** (established 2026-07-17, `analysis/unified/macro_constraint_audit.py`, commit b06dbf1)

## The canonical identity (the only definition)
```
Σdistribution substations (sending end) / EGC (high-voltage + low-voltage sales) ≈ 1 + distribution losses ≈ 1.02 to 1.08
```
**Do not subtract a PV term from the denominator.** Physics: customer PV is consumed by other customers on the same 6.6kV feeder and does not flow back through the substation
→ that share is already inside the denominator as "lower sales". Reverse flow through a substation happens only when a feeder has a surplus, which is small over a full-year average.

## Calibration on measurements (no estimate used at all; TEPCO official truth, 1,214 stations)
| period | Σsubstation truth | EGC high+low | ratio |
|---|---|---|---|
| full year FY2024 | 23,078 MW | 22,301 MW | **1.035** |
| 2024-08 | 27,726 | 27,030 | 1.026 |
| first week of August | 28,681 | 28,327 | 1.012 |

→ The identity, EGC FY2024 and the canonical register are all sound. The ratio sits in the middle of the physical band.

## Two rejected definitions (physical contradiction confirmed on measurements; do not propose them again)
1. **Subtracting "METI 6-2 reverse flow × visibility rate" from the denominator** → METI reverse flow (TEPCO 2024-08) = 3,215MW > pv1 PV generation 2,813MW.
   With self-consumption, reverse flow < generation must hold. The equivalent capacity factor of 16.5% > the physical ceiling for August of 12-15%.
   ⇒ The meaning/unit of the column `public_data.meti_demand_stats.pv_reverse_mwh` is not understood (an open debt). Not used for the macro constraint.
2. **Deciding the caliber by the belly index (midday dip)** → TEPCO has belly=−0.035 (no dip), yet its truth fits the formula with no PV term.
   belly **confuses PV penetration with caliber** (the summer A/C peak fills the midday dip). ⇒ One gross denominator for every area.

## Validity as a detector (why it may be extrapolated to the 9 areas without truth)
TEPCO: macro-constraint ratio **0.860** against the direct estimate/truth ratio **0.850** → **1pt of error**.
⇒ The macro constraint is a calibrated detector that finds level error without looking at truth.

## Status ① old engine v2 (FY2024; periods aligned = representative week/month converted with OCCTO)
**0/10 areas inside the physical band. National Σ = 0.859** (the estimate about 14% low). **This 0/10 is for the output of engine v2,
not the latest result** (see status ② below; as of 2026-07-17 engine v2 itself was not fixed, so the figure still holds for engine v2).
- **Low group** (level calibration too low): KYUSHU 0.655 / CHUGOKU 0.665 / KANSAI 0.748 / HOKKAIDO 0.81 / TEPCO 0.86 / CHUBU 0.933 / HOKURIKU 0.944
- **High group** (pass-through contamination): TOHOKU 1.142 / SHIKOKU 1.163 / OKINAWA 1.768 ← the same source as engine v2's 600% in class B

**Both groups are what a WLS Stage 2 (prior weights + an EGC equality constraint) removes structurally.**

## Status ② Stage 2 level model v5 (2026-07-17, commit 4b32fcb, the latest result at the time)
The same identity measured again, on the **capacity × structural LF level model** instead of the output of engine v2: **±10% band in 7/9 areas, range [0.91,1.26],
median ≈1.0**. But only **2/9 fit the strict band (1.02-1.08)**. Outside: OKINAWA 1.265 (island reserve margin)/HOKURIKU 0.907 (suspected over-correction).
Reached **with no EGC injected at all** (five steps of caliber forensics = extra-high voltage purified → nameplate → loaded purity → density-structured LF). Detail and lineage = [[project-wls-stage2]].

⇒ **What may be said**: "From public data only, with no reference to sales statistics, the area Σ is within ±10% (7/9 areas)".
**What must not be said**: "Part 4 passed" (the strict band is 2/9). Calling it "a total failure" from the old 0/10 is equally wrong.
[[project-gross-pv-net]] [[project-methodology]]

## By-product findings
`validation.tepco_bank_fy2024_full` includes extra-high-voltage/primary substations (Shin-Fuji 2283MW, Shin-Noda 2212MW and so on; 96 stations over 200MW, Σ49,007MW).
All of them are **outside the roster/have no master row**, so the filter `node_type='haihen' AND ax_voltage_class<>'特別高圧'` excludes them correctly <!-- cjk-ok: data -->
(= no contamination). With that filter Σ=27,726MW/1,214 stations. **The anomaly of "222 stations still dark/80GVA=361MVA per station" has the same source.**
A bare `sum()` over the truth table gives 70,427MW = 1.9 times the whole area's demand, so always apply the distribution-substation filter.

**Why:** Part 4 closes the ESI launch event ("the area sum of net flow fits the macro bound"). A wrong definition would
be a false report of "passed". The definition was fixed on the only calibration anchor, TEPCO truth.

**How to apply:** whenever the macro constraint is discussed, use this denominator. Run `macro_constraint_audit.py` again
to get the ratios. The low group is corrected by the EGC equality constraint of a WLS Stage 2; post-hoc scaling (relevel) stays
forbidden, as [[project-methodology]] says.

## Status ③ after the P1 level closure (2026-07-18, commit 89f7a17, the latest)
**PLOAD_SCALE=1.0383** (the loaded-expectation closure on TEPCO truth: the ratio of Σ(cap×p)=54,661 to Σcap_load=56,757;
unrelated to EGC = a physical constant from truth) applied uniformly to station_levels_v6 → all 10 areas persisted again.
- **First 3 areas to fit the physical band (102-108): TEPCO 104% (= exactly the truth calibration of 1.035), TOHOKU 104, CHUBU 105**
- All 10 areas in [95,113] (coverage_reconcile.py v2.1 = the canonical instrument). Outside: OKINAWA 113 (island reserve margin, known)
- On the low side HOKKAIDO/HOKURIKU 95 = explained by the physical gap of uncaptured stations (outside the register/no coordinates)
- PV macro: pv1 against OCCTO actuals 91-108% (TEPCO 100) = consistent with calibration (not blind; the pv1 monthly factors are calibrated on area actuals)
- P2 seasonal allocation: truth monthly factors for TEPCO only (12 points, aggregate-weighted, z2 only, annual mean kept) → **TEPCO monthly blind CV 0.121→0.100**.
  Across areas Gate2 improved only 4/10 → **not adopted** (the pre-registration discipline, which avoids a choice steered by EGC). Factors = monthly_factor_tepco.json

## Month-level anatomy of the macro constraint (2026-07-18, commit 572beed, the canonical understanding of the months)
**About 98% of "est/EGC monthly CV≈0.10" is caliber fluctuation on the examiner's side, not our error** (shown on TEPCO truth):
1. **Truth wedge**: truth/EGC monthly ratio = [0.915, 1.272], CV **0.094** ≈ est/EGC CV 0.096. est/truth residual CV = **0.015**, corr0.989
   = we already sit on the examiner's floor. Trying to push the CV to 0 is physically wrong.
2. **Meter-reading calendar** (first order): EGC monthly sales ≈ calendar-month consumption delayed by half a month (α≈0.3-0.5, estimated from EGC↔OCCTO only = the firewall intact).
   April low 0.85-0.92/December high 1.2-1.3 all come from this plus the seasonality of losses. **CV after harmonisation = 3.8-7.5% (10/10 areas, after KYUSHU was cured)**.
   `examiner_harmonize.py` → out/examiner_harmonized_fy2024.csv (feeds the explorer).
   **★The real cause of KYUSHU's "missing January-February" = a year-label bug in Kyushu's CSV** (found 2026-07-18, commit 5751d25):
   in jisseki_local00_*_2024_09.csv, January-February 2025 is written "2024/1", "2024/2" → fy_of() sent it astray into the fy2023 partition.
   Three pieces of evidence (out of the FY range, row order = between 2024/12 and 2025/3, Feb 670+2=672h = not a leap year). migrate_004 fixed the view layer
   (both flow_estimation_input and flow_lt_truth; the raw layer flow_measured unchanged = faithful). Monthly 0.58/0.56→0.90/0.92,
   CV0.224→**0.107** (0.073 after harmonisation), annual capture 98→**100%**, z1=120 stations. Lesson: before concluding "missing",
   look at the raw file's date distribution and row order (to the three steps, not ingested ≠ not downloaded ≠ not published, add "mislabelled").
3. **PV reverse flow** (second order; the project lead's hypothesis, measured): reverse flow through substations = 0.65-1.88% of energy sent, largest in spring (May 1.88%). Right direction, small magnitude.
4. **Degree-day model** (`dd_monthly_factor.py`): a residual regression is ill-posed (βH<0, experiment 1 rejected). Truth shape ~HDD/CDD has R²0.968 (experiment 2).
   Transfer across areas improved 1/6 when applied to all at once and failed. Adoption in Hokuriku alone (−5.5pt, EGC0.080→0.063) was implemented once, then
   **★withdrawn by the project lead's ruling under the method-uniformity principle** (2026-07-18, commit ad3e731): an improvement counts as general only
   if it applies in a majority of areas; a single-area exception = a patchwork slope. The choice for uniformity is binary, "adopt in all 9 areas or in none", and since the pre-registered
   main gate rejected it = adopted in none. **Monthly factors are canonical only for the calibration area, TEPCO.** The degree-day model is kept as a diagnostic asset
   (a test of whether an area's monthly anomaly is explained by weather). Lesson from the review: the truth_completeness table was nearly empty = "not registered ≠ incomplete".
- **The right monthly claim to a company**: "Monthly macro accuracy = 1.5% (against measured substation flow). The apparent gap of about 10% from the sales statistics is caliber
  fluctuation between the sending end and the sales end, decomposed into the half-month meter-reading lag, loss seasonality and PV reverse flow, and reproducible".
