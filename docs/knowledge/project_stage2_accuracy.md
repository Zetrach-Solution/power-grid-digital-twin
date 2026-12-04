---
name: project-stage2-accuracy
description: Stage 2 accuracy, the figures of record. "Improved across the board" was wrong; the old TEPCO shape came from LT (a breach of the masking agreement); accuracy splits into two tiers, z1 (23%) and z2 (77%); night-time under-estimation is the systematic error
metadata: 
  node_type: memory
  type: project
  originSessionId: 61de1750-cee4-4e18-b95d-18f0a294a6d7
---

**Stage 2 (PV-aware) accuracy, the figures of record** (2026-07-17, commit 29b395c, `analysis/unified/stage2_accuracy_report.py`;
evidence: out/stage2_accuracy_{station,hourly}.csv)

## ★A comparison with the old results always needs a note (LT masking is asymmetric)
The **shape** of the old `tepco_fy2024_public` is the "FY2024 prefecture-level Σbank normalised shape", that is, measured LT aggregated by prefecture
(`tepco_fy2024_build.py:8,48-52`). The same script's "public data only, no leakage" means "TEPCO publishes the bank values";
**it breaches the LT masking agreement imposed for a fair comparison in the paper.**
⇒ **Do not compare the old corr 0.894 with the new 0.746 as equals.** The new 0.746 never touches LT.

## Old and new compared (TEPCO, the same 1,149 stations, the same representative week, complete truth)
| metric | old (LT shape borrowed) | new (LT fully masked) | verdict |
|---|---|---|---|
| median APE | 27.8% | **25.8%** | better |
| median CV-RMSE | 35.9% | **32.6%** | better |
| Σestimate/Σtruth | 0.734 | **0.778** | better |
| median corr | 0.894 | 0.746 | lower (but the old one borrowed LT) |

New, full year 8760h (1,149 stations): median APE **18.8%** / corr 0.554 / CV-RMSE 50.4% / Σ ratio **0.835**.
KANSAI: only 18 stations with complete truth (z2=12/z1=6; median 5.5MW = half the area median of 11.1MW = **biased to small stations**; sample 1.7%):
old 44.6% → new 91.2% = worse. **Do not draw an area conclusion from this sample** (it needs more stations).

## Hourly accuracy has two tiers (TEPCO full year; per-station time series, then the median across stations)
| tier | stations (national) | APE | corr | CV-RMSE | corr≥0.8 |
|---|---|---|---|---|---|
| **z1** (measured KCL adopted) | 1,323 (23%) | 8-12% | 0.78-0.87 | 19-30% | **62%** |
| **z2** (model shape) | 4,517 (77%) | 19-25% | 0.50-0.75 | 33-54% | **2%** |
⇒ **Shape fidelity is decided by whether a station can be measured.** z2 gets the level right but the shape only roughly.
z1 share: TOHOKU50% / CHUGOKU42% / KANSAI38% / HOKKAIDO28% / OKINAWA25% / HOKURIKU27% /
KYUSHU21% / SHIKOKU18% / CHUBU4% / **TEPCO3%** (no flow direction is recorded and a station sums its own lines, so few stations pass the gate).

## Time-of-day bias (Σ over all stations; estimate/truth−1)
**Negative at every hour**: summer 00h−26%/09h−5%/12h−17%/21h−25% · winter 00h−26%/09h−23% · shoulder seasons −8 to −20%.
⇒ **Under-estimation at night (base load) is the main component of the systematic error.** The three sector curves dig the night too deep.
Summer 12h −17% against 09h −5% **suggests PV is over-subtracted** (not verified; the next step).

## Caliber traps (so it does not happen again)
Compute corr/CV-RMSE **always on each station's time series** and combine stations by the median. Taking corr within a (src, season, hour) cell
gives a **cross-sectional correlation dominated by station size**, which means nothing (done once; it produced a CV-RMSE of 200%).

**Why:** I nearly reported "improved across the board", but the old corr advantage came from borrowing LT. Whenever the launch event or the paper
speaks of "improvement", state the masking condition with it.
**How to apply:** the open items of [[project-wls-stage2]] (night base load, PV subtraction, z2 shape) all start from the figures here.

## Figures of record after improvements P0+P1 (2026-07-17 evening, commit 80a19c6, persisted as v2)
- **P0 LF de-circularised**: LF_real = Σtruth/Σloaded capacity = **0.4058** (the old 0.343 was diluted by 219 phantom stations/9,023MW = 13.7%).
  The phantom classifier, AUC 0.620, was **rejected** (public features cannot tell phantoms apart), but its deciles are well calibrated → **used only as an aggregate expected value**:
  level=cap×LF_real×P(loaded). National v6: TEPCO self-check 0.995✓, point estimate [0.82,1.09], band width ±14% (from phantoms).
- **P1 KNN shape transfer = adopted**: the measured gross shape of observable, healthy donors (R/level∈[0.5,2], belly≤0.15) is transferred with k=5
  distance weighting; hours with no coverage join the sector curve. **z2 corr 0.538→0.702, corr≥0.8 6%→37%**
  (TEPCO, 1,174 blind stations). Rejected: a capacity-basis column (collinear), a 50/50 blend (diluted, 0.566).
- Hourly bias: summer night -27→**-14**, better; winter -29 remains; noon -18 to -27 (suspected PV over-subtraction mixed with donor representativeness).
- Monthly blind v2: median [0.81,1.08], CV 0.076-0.204 (KYUSHU 0.204 = the missing January-February data still weighs on it).
- **Open (named)**: winter night (donor representativeness → the cure is more z1 stations = the A matrix) / a separate check of noon PV subtraction / HOKURIKU 0.81.

## P3 METI spatial check (2026-07-17 evening, commit 10bc95b) = all four rungs of the validation ladder lit
`p3_meti_spatial.py`: estimate × household-weighted station → municipal allocation, against the raw METI 6-1 FY2024 values (1,733 municipalities × 12 months; a blind face).
**Spatial log-log corr: 0.77-0.95 in 9/10 areas** (0.90-0.96 in the low-voltage-dominated subset). Median ratio 0.57-0.93, consistent with each area's
share outside extra-high voltage. Caliber note: FY2024's 6-1 combines extra-high and high voltage in one column → the ratio's IQR is an upper bound on the error.
**HOKURIKU double failure → cured (commit 1796f1f)**: root cause = **a blind spot in norm2** (voltage notes in Hokuriku register station names,
「北金沢変電所 77/6kV」「…直配」 → keys did not match and 48 stations vanished). Coordinates and allocation references were sound (two hypotheses rejected). <!-- cjk-ok: data -->
norm2 now strips 「\d+/\d+kV」 and 「直配/直流」; Voronoi rebuilt. **Level 0.819→0.925, 150→174 stations.** <!-- cjk-ok: data -->
A wrong repair on the way (the RKFIX twins, 26 stations) was rolled back. Before concluding "not in the master", always suspect suffix variants.
**P3 boundary fix (validation method)**: meshes crossing a boundary gave a false comparison of "the service area's slice against the whole municipality" → compare only municipalities with a household share ≥80%,
the dominant ones. Spatial corr: CHUBU0.77→0.945, TEPCO0.89→0.946, HOKURIKU0.54→0.837.
Final form of the validation ladder (2026-07-17 late night, v3 persisted, 5,864 stations): ① EGC annual ±10% (9/10, with the ±14% phantom band)
② EGC monthly CV 8-13% (KYUSHU 0.20) ③ TEPCO micro z1 0.85/z2 0.70 ④ **METI spatial [0.84,0.95]**
— all with LT masked and nothing from EGC/METI injected. The four headline panels for the launch event are in place, and every area can be explained.

## Decisive experiments ×2 (2026-07-17 late night, commit a2653f8, persisted as v4)
- **PV over-subtraction pinned down**: the noon−midnight bias gap worsens monotonically by PV-density quartile, +3/+2/−35/**−112pt**.
  Mechanism = mega solar (extra-high voltage) concentrates in a few meshes, which one area-wide visibility rate cannot subtract.
  Adopted: separate res/com weighting, w_com=(VIS×(res+com)−res)/com. **γ concentration damping not adopted**
  (it fixes Q4 noon, but Σ conservation moves the error elsewhere and overall corr falls 0.702→0.660 = the slippery slope of overfitting one parameter).
  Open: Q4 noon (needs feeder-level hosting) · **Q4 midnight +33% = per-station LF (the next main candidate: the v5 structural model applied per station)**.
- **z1s middle tier adopted (741 stations nationally)**: for pass-through stations with R/level∈(1.4,4] the R shape beats KNN (corr 0.871 vs 0.706)
  = "pass-through adds load but keeps the time order". Partial feeders below 0.6 lose to KNN → not adopted.
  **Measured-shape coverage: z1 1,281 + z1s 741 = 2,022 stations (34.5%)**; z2 has 3,842 stations.
- **P5 per-station LF = rejected (2026-07-18, commit 6eac8a4)**: log-OLS R² 0.163, level APE 29.1→29.4% (no gain).
  Demographics do not predict per-station LF. ⇒ The only route left for the level dispersion (~29%) is **measurement (more z1/z1s through the A matrix)**.

## Final scoreboard at the end of the improvement cycle (2026-07-18)
| adopted (with evidence) | rejected (with evidence) |
|---|---|
| KNN shape transfer (z2 corr 0.54→0.70) | capacity-basis column (collinear) |
| z1s tier (741 stations nationally, corr 0.78) | KNN × sector 50/50 blend (diluted) |
| PV res/com weighting (w_com) | γ concentration damping (moved the error, corr worse) |
| LF de-circularised 0.406 + phantom expected-value subtraction | ranking with the phantom classifier (AUC 0.62) |
| loaded-purity rule, norm2 voltage notes | per-station structural LF (R² 0.16, APE unchanged) |
| P3 boundary fix (dominant municipality ≥80%) | the single-bank-value theory, the N-1 structure theory (in the capacity study) |
Blocked: KYUSHU January-February (kyuden snapshot), explorer (waiting for the project lead's go-ahead).

## TEPCO A matrix v1 complete (2026-07-18, commit 696f751, persisted as v5)
**Key**: the raw CSV header 「浦和(変) - 岸町線1･2L」 = measuring station + line name, and the line name encodes the far-end station <!-- cjk-ok: data -->
(the DB's equipment_name keeps only the measuring-station prefix = lost at ingestion → the raw files had to be parsed again). No system-diagram PDF needed.
- Edge table: 6,708 columns parsed → 1,961 lines; far-end name matching 50% (750 edges); **0 lines metered at both ends = no double counting**.
  eid is stem**_line**#colidx (the numbers match the raw file; sample 8/8 checked).
- R_full(S)=Σ lines measured at the station − Σ lines measured at other stations whose far end = S (inflow positive). Demand nodes 106→**567 stations (5.3×)**.
- **Two Rs are required** (learnt after one failure): R_full for z1/z1s gating; R_own (own_all, clean) only for KNN donors.
  Far-end mismatch noise in the donors collapses z2 from 0.70 to 0.36.
- Final tiers (1,204 truth stations): z1 65 stations 15.3%/0.702 · z1s 163 stations 16.0%/0.763 · z2 976 stations 21.5%/**0.728**.
  TEPCO measured tier 62→**250 stations (4×)**; national z1 1,316/z1s 891/z2 3,657 = **measured tier 37.6%**.
  TEPCO monthly blind: median **1.000**/CV0.125.
- Open: 50% of far ends unresolved (trunk lines, abbreviation pairs = lines between hubs) / winter night continues as a z2 residual problem.

## Extra experiments B/C (2026-07-18, confirming the plateau)
- B (KNN + geographic coordinates): **rejected** (corr 0.728→0.717; with only 42 donor stations the geographic weight is sparse and dilutes the information).
- C (decoding abbreviation pairs, the Kitahato type): technically works (26 pairs, e.g. Shinjuku-Shin-Yodo → Yodobashi 0.5km) but **archived, not integrated**
  (risk of mismatch at ~10 marginal stations; kept in tepco_abbr_solved.csv = candidates for a future match against the system diagrams).
**The current method has reached a plateau**: the next real gain is either (a) new data (the kyuden snapshot; TEPCO system-diagram PDFs = trunk topology and abbreviations solved together)
or (b) a full WLS (joint estimation = paper grade). Fine tuning is now at the point where the risk of overfitting TEPCO truth outweighs the gain.

## Uncertainty bands (2026-07-18, last increment, commit=uncertainty band)
`lab_data.uncertainty_band` + view `estimated_demand_fy2024_ub` (net_p10/p50/p90_mw).
Calibrated on split halves of TEPCO truth, 1,199 stations, by tier (z1/z1s/z2) × time band (day/night); test coverage 73.5-82.2% (nominal 80%) = well calibrated.
Bands: z1 day [0.40,1.19], z2 day [0.39,1.46], and so on.
**★Transfer to another area: coverage 13.7% on KANSAI's 16 complete-truth stations = fail → numeric bands are TEPCO only**; other areas get only
qualitative confidence from the src-tier label (the error distribution itself does not transfer = the measured basis for the paper's limitation).
When the explorer shows uncertainty, always follow this split.


## explorer v5.1 (2026-07-18, national 20f57f5, main e13eb3b)
Validation series = FY2024 full-year daily mean (gen_val_daily_fy2024.py, 1,618 stations, est=v5); representative-week UI removed entirely; period picker
(preset + date input); map UI pared down (colouring = one preset choice, 4 duplicate switches removed, layers = 3 basic + details folded).
**★The stable value's baseline changed: canonical T1=1584→1232** (KYUSHU demoted to partial by its 22kV slice; HOKKAIDO has no FY2024
distribution-substation truth; the old curated inflation removed). The cross-layer contract now compares key spaces (the alias fan-out cancelled out).
The accuracy figures in the validation tab are recomputed for the v5 estimate against truth (not the same as the old legacy estimate's figures).

## P1+P2 (2026-07-18, commit 89f7a17, persisted as v6.1 = current)
- **P1 PLOAD_SCALE=1.0383** (closing the loaded expectation against truth; baked into station_levels_v6.csv): in the physical band 102-108,
  TEPCO 104 (= exactly the truth's 1.035)/TOHOKU 104/CHUBU 105 fit for the first time; all 10 areas in [95,113].
- **P2 monthly factors (adopted for TEPCO only)**: split halves of truth, 12 aggregate-weighted points (February 1.20, October 0.91 and so on = monthly_factor_tepco.json),
  applied to z2 only in the engine's _MF block, keeping the annual mean. Out-of-sample monthly shape |bias| 5.2→1.7%, **TEPCO monthly blind CV 0.121→0.100**.
  Two rejected: a demographic ρ model (R²0.001-0.06), a median station factor (≈1, no effect). The lesson is the **gap between aggregate weighting and the median**
  (to fix an aggregate metric, build it with aggregate weights). Across areas Gate2 improved 4/10 → not adopted under the pre-registration discipline (avoiding a choice steered by EGC).
- explorer v5.4: covOverview macro bar (demand + PV), ★truth-calibration badge, honest note ④ on the blind status, area metrics table.

## P6 and the P7 gate (2026-07-18 evening, commit 698a175)
- **P6 density slope = rejected on reconnaissance**: over the 2,177 measured-tier stations, log(measured/model level) ~ log density has slope≈0 and R²≤0.04 in all 10 areas.
  **The third null for a statistical level line** (P5 demographic LF, land-use residual, P6 density) → z2 level dispersion cannot be repaired with public covariates = closed.
  TEPCO's urban deviation hides in unmeasured stations (no signal in the measured tier = range restriction). The only route left is data (more measured-tier stations).
- **P7 time-of-day × season factor = adopted in the TEPCO calibration area** (an allowed exception to the method-uniformity principle; z2 only; mean 1 within each season = orthogonal to the P2 monthly factors; annual mean kept):
  the P7 gate, pre-registered on split halves: A: test hourly corr 0.806→0.821 / B: season × time band max|bias| 25→22% (winter night -25→-22, summer night -25→-20).
  hourshape_factor_tepco.json (24h×4 seasons); the engine's _HS block.
- explorer v5.5 (national dcd6425): a monthly CV column in the demand reconciliation (raw → harmonised for meter reading); coverage_reconcile carries the harmonised readings.

## A-matrix far end v2 experiment = rejected (2026-07-18 evening, commit 26a992e, background for the PDF route)
- The 988 unresolved edges classified: other (trunk lines/place names) 714 / partial roster match 160 / AB compound 114. Decomposing the AB compounds by the grid
  (tepco_far_resolve_v2.py, 40km geographic gate, abstain when ambiguous) resolved 43 edges → **most are short urban ties metered at both ends = no information after dedup**.
- **★Dedup of lines metered at both ends is required** (the engine has none): crediting the Ueno-Kuramae line at both ends collapsed Kuramae from z1 APE4.6 to z2 53% (demonstrated).
- Tier changes from single-end credit, 3 stations: Kawasaki corr0.17→0.81 better / Tsurumi APE1.8→15.4 worse / Tsunohazu corr0.87→0.33 worse → **net negative = rejected, v1 restored (no DB drift)**.
- **Lesson: a partially covered R_full is more dangerous than none.** Resolving far ends pays only when "all of a station's supply lines are covered"
  → design requirement for the next PDF match: far credit only for stations that pass a coverage-completeness gate (credited lines against banks).
  The main remaining front = the 714 "other" (trunk lines/place names; the supply lines on the primary 154kV/kikan side) = needs the system-diagram PDFs.

## System-diagram OCR campaign = finished, not adopted (2026-07-18 late night, commit 1081e28, the end of the A-matrix expansion line)
- Pipeline complete: tiled OCR of 15 volumes (keitozu_ocr.py, 1024px tiles, 24,296 labels, labels.csv on local disk only)
  → vocabulary correction + nearest-neighbour majority vote (keitozu_far_solve.py) → three-gate integration (keitozu_integrate.py).
- Final anatomy of the 714 unresolved: **167 pairs metered at both ends (= the dedup class, no information; most of them)** / 11 stations out of range (e.g. Haginaka = real stations outside the roster) /
  trunk lines (remote hubs, not credited) / 39 single-end proposals (geo_ok 28).
- Three gates: G1 accepted 20 → **G2 completeness gate (reconciled with the yosochoryu line table) passed 7/17** (Nambu, covered 6/7, correctly refused = the gate works) →
  G3 truth verdict: only 2 stations change tier; Minami-Shibukawa APE21.6→30.7/corr-0.23→-0.71 (a mismatch of about 25km passed the completeness gate too) → **not adopted, all restored (md5 match confirmed)**.
- **Conclusion (settled at the third verdict): expanding TEPCO z1 with public line-flow data plateaus at v1 = 250 stations.** OCR nearest-neighbour voting is
  too noisy for single-end trunk lines. The only route left to more z1 is a change in the kind of data (the kyuden snapshot, new assets in other utilities' formats).
- The assets remain: the OCR pipeline (reusable for other areas' PDFs), the label DB, the identification of bothend167 (useful for future topology checks).

## ★v6.3 = ESI baseline (2026-07-19, commit 776981f, git tag v6.3-esi-baseline, current at the time)
- **Okinawa special case cured**: official load anchor = the okinawa_syscapa identity (available capacity = operating capacity − assumed peak) × area LF0.587
  → capture 126→**104%** (inside the physical band), monthly harmonised CV5.6%, no-load standby stations (Yone op=aki=19 and so on) set to 0 automatically.
- **The priority ladder of level anchors made a rule**: ① truth calibration (TEPCO calibration area only) ② official load (areas publishing available capacity; Okinawa is the first,
  the Kyushu 31 zips/Chugoku PDF are the next candidates) ③ capacity × structural LF (the rest). A data upgrade, not a method fork.
- **Final report card: national capture [95,108]; 6/10 inside the physical band (102-108)** (Tohoku 105/Tokyo 108/Chubu 106/Kansai 108/Kyushu 103/Okinawa 104).
- **Tracks split** (the project lead's instruction): ESI = release-schema snapshot (v63_station_monthly{,_v5r} + run_meta; reproduction anchor = git tag) /
  paper = the full WLS and the like go to the paper worktree's track (judged unnecessary for ESI; ask at a fork in the road).
- Changes after the snapshot do not touch the ESI baseline (the v63 tables are frozen; the next baseline is v64).

## ★Coverage bug fixed + proposals 2-4 (2026-07-18 late night, commit 989102a, v6.2)
- **Coverage bug**: stations without coordinates (no master lat → no mesh allocation → no covariates) **silently dropped 406 stations/2.2GW nationally**.
  Tokyo CBD 620MW (Marunouchi/Ginza/Ochanomizu…, 33 stations really in the official truth list) = **the root cause (its main component) of the city-centre deviation -0.58**.
  Fix = an area-median covariate fallback in the engine (pv=0, conservative). Re-persisted for 6,270 stations nationally.
  Annual capture: **physical band 5/10** (Tohoku 105/Tokyo 108/Chubu 106/Kansai 108/Kyushu 103); low side 95-99; **Okinawa 113→126** (outlying-island stations
  adding 74MW made it worse = a known problem, its special case not yet started, grew; ⚠ on the report card). Tokyo est/truth total ratio 1.042 against truth 1.035 (+0.7pt).
  Truth verdict on the new CBD stations: median APE ~50% (better than the old 100% from dropping them, but the level is a flat capacity template of 57MW = only measurement will fix it).
  New contract baseline: **T1=1279** (old 1232+47).
- **Wedge model v1 (examiner_wedge.py)**: the level decomposition passes (EHV + losses give bias ±4%); the shape fails (TEPCO W measured 8,109MW =
  25% of OCCTO, corr0.48) → the constant-wedge version stays the formal reading. Root cause = **pumped-storage load** (a column not yet ingested) + the weekday structure of extra-high voltage → W v2 comes
  after the ETL of the detailed supply-demand columns. OCCTO magnitude indicators: hourly NRMSE 8.8-33%/daily mean 3.8-12.8% (occto_magnitude_check.csv, a conservative upper bound).
- **v5R harmonised delivery layer (build_v5r_reconciled.py)**: separate table estimated_demand_fy2024_v5r, all 10 areas,
  factor=1.035×EGC_cal (harmonised for meter reading)/Σv5; **no validation claim against EGC/METI** (noted in method_catalog). Okinawa median factor 0.82.
- **Three fixes to sync_canonical**: ① T1 derivation from the old val json removed (the 1584 regression incident) → val_daily_fy2024.json as the single source
  ② key_map (master) bridge + T1 fill-in projection + bridge fill-in ③ t2 protected for stage2/v5r. Running the old sync causes the regression; beware.

## Spatial diagnosis + P3 mapping v2 (2026-07-18, commit a14c3f4)
- **L03 land-use dasymetric = does not hold**: the partial correlation of METI spatial residual × land use (controlling for lv²) changes sign between areas
  (TEPCO−0.44/Tohoku+0.17/Okinawa+0.32) → no national rule. Census 1km weighting already saturates the allocation (landuse_residual_diag.csv).
- **P3 mapping v2 adopted**: station → municipality allocation weight = households + 8 × employees (the same conversion as the engine's residential index; no k sweep = no fitting to the examiner).
  corr no worse in any area; TEPCO0.946→**0.956** (low-voltage-dominated 0.979); Hokuriku 0.837→**0.869**. Spatial corr now [0.869,0.956].
- **★TEPCO urban deviation (named residual)**: in the low-voltage-dominated subset, partial r (household density) = −0.58 (still −0.58 after v2) = demand under-estimated at
  city-centre commercial stations. A problem of the level model (uniform LF), not of allocation. Demographic LF was rejected in P5 → the only cure = more measured-tier stations (A-matrix trunk lines/66kV zip).
## ★Physical outliers in the truth = contaminate the displayed APE (2026-07-25, commit 179a05c)
`validation.tepco_bank_fy2024_full` (TEPCO measured truth, raw table) contains sensor errors/sentinel values:
isolated spikes (e.g. Aoicho = **1904MW** at 2024-09-24 12:00, normally 15MW) and repeated sentinels (e.g. Sukegawa = **~9015MW**, median 10MW, dozens of times).
**In FY2024 ~349 hours / 180 stations (14% of 1279)** are affected. Truth is for validation only (information firewall), so **the estimate is unaffected**, but
it put spikes in the green line of the daily-mean profile and **contaminated the APE/correlation/load factor** of those stations (Aoicho r0.22, lft0.005 and so on).
- **Remedy**: `gen_val_daily_fy2024.py::mask_outliers` = robust per-station masking (NaN where |value|>150MW and over 15 times the station median).
  **The raw table is unchanged; masking happens at the consumer.** Real peaks (a few times the station median) are unharmed. Applied to all 10 areas.
- **Effect**: Aoicho r0.22→**0.94**, lft0.005→0.27 (the waveform was always good; the real picture, a level estimated about 2× high, came out) / Sukegawa APE86.7→**35.1**.
- ★**footgun**: the raw table `tepco_bank_fy2024_full` still holds the contaminated values. Every new consumer of the truth table (APE recomputation, new visualisation and so on)
  must go through the same masking. The same function is applied to the other utilities' `flow_lt_truth` (today it mostly concerns TEPCO). [[feedback-validation-firewall]]
