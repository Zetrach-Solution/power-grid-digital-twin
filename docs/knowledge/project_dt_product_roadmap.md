---
name: project-dt-product-roadmap
description: Where the project stands as an enterprise / government-grade DT (maturity L2.5-3 of 6), proposals A-F (decision-driven, trust layer, scenario algebra, federation, operations, governance), a three-stage roadmap, and what to stop doing
metadata: 
  node_type: memory
  type: project
  originSessionId: 16aca6d0-f637-451d-aa4c-c7c680bb96ca
---

**Where we stand against the expectations of the ESI sponsor companies, and the way forward** (2026-07-18; professional judgement; approved by the project lead = instructed to record it)

## Where we are (maturity; an honest self-assessment)
| stage | content | state |
|---|---|---|
| L1 data asset | national 6,270 stations × 8760h × net/gross/PV; one engine; traceable sources | ✅ |
| L2 trust (validation) | three examiners on four axes; blind discipline; caliber forensics | ✅ **the strongest item** |
| L3 decisions at area / consortium level | v5R reconciliation layer; annual physical band; monthly 4-7% | ✅ |
| L4 **decisions at single-station level** | per-station confidence intervals; usable peaks | ⚠️ not reached |
| L5 scenarios and counterfactuals (a true twin) | EV/HP/PV/DC scenarios | ❌ not started |
| L6 as a service | API; annual updates; SLA | ❌ not started |
⇒ **2.5-3 of 6 stages**. The sponsors' middle expectation = L4, the leading ones = L5.
Measured against the Gemini Principles (UK NDTP): trust = strongest / **purpose = the largest gap** (driven by data availability, not by decisions) / function (federation, evolution) = blank.

## Proposals A-F (worth most in this order)
- **A Turn it round to decision-back**: define the decision products DP1-4 and state for each "the resolution needed, the uncertainty allowed, the time span, the acceptance criterion" → derive the technical route backwards from them.
  DP1 connection screening (distribution substation level × annual peak × headroom MW; today's peak APE of 40% is the barrier) / DP2 curtailment risk (distribution substation level × hourly × spring midday; measured reverse flow 0.65-1.88% is an asset) /
  DP3 equipment renewal priority (load factor 0.463 vs ground truth 0.453 = usable) / DP4 electrification scenarios (**entirely blank**).
- **B Make the trust layer a product feature (the fastest to pay off)**: return not a value but the contract tuple {value, confidence[80%], tier, as_of, method}.
  Fill the missing uncertainty in 9 areas first with "tiered coarse intervals + a stated caliber" (far better than nothing). The shortest path from L3 to L4.
- **C Shadow → twin through a "scenario algebra" (do not build a simulation engine)**:
  `Twin(t,scenario) = Base_FY2024(t) ⊕ ΔEV ⊕ ΔHP ⊕ ΔPV ⊕ ΔBESS ⊕ ΔDC`
  Each Δ = an independent, physically grounded module that can be validated on its own. Spatial allocation by the existing covariates / mesh weights; uncertainty propagated algebraically.
  ★**The rejected degree-day model (R² 0.968) fails as a "correction term" but passes as a "scenario driver"** = an asset reused.
- **D A federation-ready data product**: ① publish a data product specification (schema / semantics / units / primary key / update frequency / SLA)
  ② align the primary keys with national identifiers (JIS mesh, municipality codes, OCCTO nodes) ③ state the contracted boundary (we supply demand and PV; we do not provide power-flow calculation).
- **E Operating model**: an update calendar (EGC/METI annually, OCCTO monthly, each utility's flows as published) + **regression CI** (run the existing contracts, T1 / drift 0 / Σ invariants, automatically on commit = make the hidden advantage visible) + versioning and a deprecation policy.
- **F Governance and risk**: an explicit rule on disclosure resolution (hourly values of a station dominated by one large customer are not published = similar to k-anonymity) / raise v5R misuse prevention into the terms of use / state in the governance documents that system diagram PDFs may not be redistributed.

## Three-stage roadmap
- **H1 (before the launch event, about 4 weeks)**: structure the trust layer (B) + ΔEV/ΔHP scenario demo (the minimal implementation of C) + 2 use-case walkthroughs + data product spec v0.1.
- **H2 (3 months)**: productise DP1/DP2 + API / export + update automation and CI.
- **H3 (6-12 months)**: complete the scenario algebra + WLS in production (a principled uncertainty covariance = complements L4) + compatibility with the sponsors' measured data + federation hookup.

## What to stop doing (stated as professional judgement)
1. **Stop chasing z2 corr** (a triple null = public covariates are saturated; the lowest marginal value)
2. **Do not build a distribution AC power-flow engine** (radial; impedances not published; not needed for a demand twin)
3. **Do not merge v5 and v5R** (the two-product architecture is right; merging would damage academic credibility and business usability at once)

## Naming discipline
The accurate name today is "**national distribution substation demand baseline model + scenario layer**". Until the feedback loop and the update loop are both in place in H2,
hold back from using "digital twin" across the board. **Placing ourselves accurately is itself part of credibility** (do not damage trust, our strongest asset).

**Why:** the sponsors buy not "accuracy" but "resolution that supports decisions". The real distance is not accuracy but
① uncertainty not shown (outside Tokyo) ② still a shadow (FY2024 hindcast only) ③ the delivery form (the explorer does not fit into a workflow).
**How to apply:** judge a new proposal first by which of DP1-4 it moves forward. An accuracy improvement that cannot say
"which DP's acceptance criterion it is for" goes to the back. [[project-dt-engine]] [[project-stage2-accuracy]] [[reference-dt-design]]
