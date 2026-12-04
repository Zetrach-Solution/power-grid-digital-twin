# 0039. Members see measured flows; the data is the product

- Date: 2026-11-02
- Decided by: project lead
- Status: accepted, amended by 0049 (§3, dataset version only: members see a dataset version; the run id, the estimate
  version and the build id stay internal)
- Amends:
  - 0038 point 2, the sentence "They do not see the measured values at held-back substations." It is withdrawn;
  - 0038 point 4, the measured values in the validation schema, as far as members are concerned. The answer-key mapping (`validation.flow_truth_membership`, `validation.flow_truth_rule`) and the NDA and Zenrin data stay inside the platform, unchanged.

## Context

0038 let signed-in members see every module's content and the hold-out designation, but kept the measured flow values at held-back substations from them, as "truth, not product content". The integrity of any hold-out already rests on the engine fence (C17 and `docs/HOLDOUT_CONTRACT.md`), not on members not knowing the values. On 2026-11-02 SO-5 put every public source under one rule: load, show, serve and redistribute. The measured flows are public data published by the utilities, and they were the one class of loaded public data that the platform still hid.

On 2026-11-02, in the Lead session and in their decision panel (item 0038-2), the project lead ruled. Paraphrased: members of course see the measured data. The measured data is what the data platform sells to companies. Analysis built on that data is the next step, and the two steps are kept apart.

## Decision

1. **Signed-in members see measured flow data,** at every substation, held-back ones included, like any other public data the platform serves.
2. **Two steps.** The data platform serves the data itself: measured flows, estimates and their sources, each labelled with its basis. New analysis on that data is the next step, built and released on its own.
3. **Unchanged:**
   - the modules members see today (0038 point 1), the headroom module included;
   - the engine fence: class R under C17, and S, F and W under the hold-out contract;
   - the answer-key mapping stays inside the platform;
   - NDA and Zenrin data and their derivatives never reach members;
   - the utilities' terms: 0038 point 3, which this decision extends to the measured values;
   - the open, unauthenticated pages keep decision 0030's scope;
   - members still get no run id, estimate version or build id.

## Consequences

- Platform changes the disclosure middleware and its tests so that measured flows are member content.
- The Product Engineer changes the member build and its tests.
- The product role changes the copy ([Zetrach-Solution/power-grid-dt-history#972](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/972) and anything that says members cannot see the measured values).
- Each change is its own pull request after this record merges. The first member release that serves measured flows carries that copy.
