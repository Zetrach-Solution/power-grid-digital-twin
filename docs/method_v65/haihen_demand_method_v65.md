# Distribution substation demand estimate: method overview (v6.5)

**Version**: v6.5 (one engine for every area, PV-aware) / **Fiscal year**: FY2024 (2024-04-01 to 2025-03-31, 8,760 hours) / **Scope**: all ten utility areas of Japan (TEPCO, Kansai, Chubu, Tohoku, Kyushu, Chugoku, Hokkaido, Hokuriku, Shikoku, Okinawa)

This document is the overview. The equations, the reasoning and the figures of each step are in its companion, "Distribution substation demand estimate: the estimation steps in detail (v6.5)" ([haihen_demand_pipeline_v65.md](haihen_demand_pipeline_v65.md)).

---

## 0. Summary

From public data alone, the estimate gives three hourly series for every distribution substation in Japan: net flow, total demand and PV generation. One engine serves all ten areas.

It first sets the annual mean net flow through each substation (the net-flow level) from the substation's capacity and the net-flow load factor. It then separates the known PV physically, learns the hourly shape of demand in the total-demand space (net flow with PV added back), and applies that shape to every substation. Where a substation's published transmission lines balance, its measured flow replaces the model. No utility-internal record, examiner statistic or measured ground truth enters the estimate; they are used for validation only (the method's input boundary, this method's research design under decision 0069, not a rule of the platform).

---

## 1. The input boundary

The estimate is built only from public quantities that can be observed from outside the distribution network. Utility-internal records, examiner statistics and measured ground truth do not enter it. The design shows how far a third party can get with public data alone, and it keeps the validation independent. The boundary is this method's research design under decision 0069, not a rule of the platform; the model card (`docs/MODEL_CARD.md`) names the inputs.

**Used by the estimate (inside the boundary)**, as "data → use":

- Published power flow on transmission lines (flow through distribution transformers is not published) → the difference between inflow and outflow (the residual), and learning the demand shape
- Nameplate and operating capacity (the register) → the net-flow level
- Population Census and Economic Census, 1 km mesh → local attributes (households, manufacturing, tertiary)
- FIT PV capacity (the capacity tables by municipality and the per-facility records) → PV generation and its allocation to substations
- PV generation from weather, plus the published curtailment → the hourly PV profile

**Used for validation only (outside the boundary)**:

- Sales statistics / municipal statistics / hourly area records / measured transformer flow (ground truth) → comparison only

---

## 2. The steps of the estimate

The estimate runs from step ⓪ to step ⑦. The point of each step is below; the companion document has the detail.

- **⓪ The input boundary**: inputs are limited to public data, and the answer is not looked at until validation.
- **① Purifying the register**: upstream substations, stations serving large customers and switching stations are removed, leaving the 6.6 kV distribution substations.
- **The residual method**: from the published transmission lines, Kirchhoff's current law gives each substation's net flow as a residual (inflow − outflow). A substation where this works is a "measured station"; measured stations are the basis of steps ④ and ⑥.
- **② The net-flow level**: the annual mean net flow through a substation is set to capacity × net-flow load factor × load probability. The net-flow load factor is the annual mean net flow ÷ equipment capacity; it is fixed on TEPCO, which has measurements, and carried to every area.
- **③ Separating PV**: PV is separated as a known quantity, and the work moves to the total-demand space, with PV added back.
- **④ The hourly shape**: the hourly variation of demand is learned by regression on the measured stations (households, manufacturing, tertiary).
- **⑤ Assembly**: the level, PV and shape are applied to every substation; total demand is built first, and PV is subtracted to return to net flow.
- **⑥ Replacing the model with measurement**: where the residual balances the net-flow level, the measurement replaces the model (z1: level and shape measured / z1s: shape measured only / z2: model).
- **⑦ Borrowing from neighbours**: a substation with no measurement (z2) borrows its shape from nearby measured substations with similar attributes.


---

## 3. Spatial aggregation and time resolution

In space, substations roll up to their service areas (a nearest-substation Voronoi tessellation), to municipalities and to prefectures. These are the same estimate summed on different units, and consistency is checked by whether the service-area, municipal and area totals agree. In time there are three layers: by area, hourly, for the full year (8,760 hours); by service area, municipality or prefecture, daily (365 days); and by mesh cell, hourly, for the four seasonal sample days. A day is represented by its maximum (the forward-flow peak), its minimum (the reverse-flow peak) or its mean. A peak is taken from the unit's own hourly total: substations do not peak at the same hour, so their peaks cannot simply be added.

---

## 4. Validation

The estimate is built without any ground truth, and ground truth is used only for comparison. Methods that leak, such as leave-one-out cross-validation, are not used. Per-substation accuracy holds in the seven areas whose measured transformer flow can be compared directly (TEPCO, Kansai, Kyushu, Chubu, Hokuriku, Chugoku, Shikoku). For a station with several banks, the prediction is split to match the published scope of the measurement.

- **Kyushu**: ground truth (FY2023) and the estimate (FY2024) are compared on a representative August week with the days of the week aligned (the change of fiscal year is stated).
- **Tohoku**: much renewable generation brings net flow close to zero, so the area is validated on its total (annual capture ratio 105%, against high- plus low-voltage sales; `capture_fy2024.by_region.TOHOKU`).
- **Hokkaido**: mostly inter-tie transformers, with a winter peak, so the area is validated on its total (annual capture ratio 95%, against high- plus low-voltage sales; `capture_fy2024.by_region.HOKKAIDO`).
- **Okinawa**: transformer flow is not published, so no accuracy is shown. What is published is a series that sums transmission lines, whose scope differs from distribution demand.

The APE in the tables is a median over stations with published truth, which is a
non-random sample, not an average over all stations. Area totals: the annual capture
ratio (summed estimate ÷ high- and low-voltage sales) is within 10% in 9 of 10 areas
(`capture_fy2024.within_10pct`, `regions`), and inside the physical band [102,108] in 4
(`capture_fy2024.in_band_102_108`). Monthly CV is being regenerated under the sample
standard deviation (decision 0004) and is not quoted until then. TEPCO's per-station
scores over the full-year window (H0) are in the model card's Accuracy section.

---

## 5. Limits

The indicative headroom for PV is a screening measure, not a network study. Calibration makes the net-flow level realistic, but the ranking of which substations reach their limit first has not been recomputed against Kyushu's official figures and stays indicative (not yet recomputed). A rigorous answer needs the impedance of the low-voltage network and a voltage-rise calculation (not published). TEPCO's net-flow level is fitted to published ground truth, so TEPCO is not a blind estimate (its agreement with sales statistics is independent support). The other nine areas apply coefficients calibrated on TEPCO, and no sales figure enters their equations. The estimate describes one year as it happened, not a counterfactual under changed conditions. Substations with no measurement (z2) lack that support: their shape is borrowed from neighbours and their net-flow level is capacity × net-flow load factor. On the map, the measured-support ring tells them apart.

---

## 6. Data sources

Population Census 2020 and Economic Census 2021 (e-Stat) / published FIT certification data (Agency for Natural Resources and Energy) / grid information each utility publishes (power flow, available capacity, system diagrams) / irradiance from the Japan Meteorological Agency's numerical weather prediction / sales statistics, hourly area records and municipal statistics (all for validation only).
