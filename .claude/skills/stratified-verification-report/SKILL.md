---
name: stratified-verification-report
description: A reporting contract for quantitative results - break them down by stratum, and reconcile the count and the accuracy within each stratum before reporting. Apply it to yourself just before reporting any task that evaluates N items and sums them up, such as an estimate, a classification, an accuracy check or a coverage count. Start it when you are about to make do with one overall figure, when you give a breakdown by stratum (voltage, area, method, class), and just before saying "accuracy is XX%" or "YY stations are possible". It enforces the denominator first, a persisted evidence table, a reconciliation of the strata against the total, an analysis of the causes of outliers, and an explicit count of what was not computed, so that the hallucinations and omissions of "giving the result without the evidence" are prevented by structure. It is the quantitative, reporting-focused version of verification-discipline.
---

# Stratified verification report: a reporting contract that exposes the contradictions behind one overall figure

**Why it is needed:** a single "overall accuracy XX%" is a breeding ground for hallucination and omission. Split by stratum, and it comes out that the strata do not add up to the total, that one stratum alone is abnormal, or that a denominator that was never validated is hidden. A real example (2026-07): with TEPCO's residual method, "694 stations estimated individually" was about to be reported. Forcing a breakdown by voltage stratum and a ratio distribution showed that only 168 stations could be checked numerically and only 14 (8%) could truly be recovered individually; the rest were overestimates caused by shared feeders. Without stratification, the conclusion would have been the wrong one: "694 stations, accuracy 186%".

## The six-point contract (meet every point before writing the report)

1. **Denominator first.** First fix the total N and write it down. Then always add how many of the N could actually be evaluated. What could not be evaluated (missing data, no ground truth, not reached) is not thrown away but **counted as stock**: for example, "of 694 stations, reached numerical validation = 168, not reached = 526 (of which: no measurement 433 / no ground truth 84 / ground truth ≈ 0, 9)". Evaluating 100% is rare. If you have not, say so.

2. **Persist the evidence table first.** The report quotes figures **only** from the table (a TSV, a query result, a DataFrame). Do not make figures up in your head. Each row is one unit of evaluation, with the columns {identifier, stratum key, metric, cause, reference to the source data}; write it to a file, then aggregate. Every figure in the report must be reproducible by re-aggregating that file.

3. **Reconcile: the strata sum to the total.** When you give a breakdown by stratum, check by machine that the counts in the strata add up to the total (and to the evaluated count). If they do not, do not report: something is being dropped somewhere. The strata must be mutually exclusive and exhaustive (set up an "unknown" stratum explicitly as well).

4. **Give the metrics per stratum.** Not only the overall median: for each stratum give {count, accuracy metric, variance or quartiles, share within the threshold}. Do not rely on a single metric (the level APE and the shape r are different things: a high r with a high APE is a sign of a level bug). A large difference in a metric between strata is a finding in itself.

5. **Analyse the causes of outliers with concrete examples.** Do not stop at "poor" for the poor group. Sort it into rule-based buckets, and for each bucket **open representative examples in the real data** and write down the cause (ratio > 1.3 = overestimate → shared feeder; r < 0.3 = wrong linkage; ground truth < 2 MW = amplification of small values; and so on). The cause rests not on a guess but on the raw values of one to three concrete examples.

6. **An artefact reference for every claim.** Make each figure traceable to the file, the query and the rows it came from. A definite statement ("possible individually", "accuracy XX%") always carries the scope checked and the source. Keep structural possibility and numerical demonstration strictly apart, under separate labels ("structure A" against "truly recovered individually, by numerical validation").

## Report template

> **{classification} is possible for {N} stations in total** (of which {M} reached numerical validation and {N-M} did not: {breakdown of those not reached}), **overall {metric} = {value}**.
> The {n1} stations at voltage {v1} have {metric} = {val1}, the {n2} stations at voltage {v2} have {metric} = {val2}… (Σnᵢ = M confirmed).
> Causes for the {k} stations whose {metric} is unsatisfactory: {bucket A} = {a} stations (representative example {station name}: raw values {…} → {interpretation}), {bucket B} = {b} stations…
> Source: {artifact}. The gap between structural possibility and numerical demonstration = {what the gap consists of}.

## Anti-patterns (doing any of these breaks the contract)
- Closing on one overall figure (no strata).
- Giving only "XX%" without the denominator. Keeping quiet about what could not be evaluated.
- Strata counts that do not add up to the total, or that were never checked.
- Stopping at "some stations have poor accuracy" without opening the causes with concrete examples.
- Speaking of a structurally possible count as though it were a numerically demonstrated one.

Related: [[feedback-verification-discipline]] / verification-discipline (the qualitative version) / validation-under-imperfect-truth (evaluating accuracy under partial ground truth)
