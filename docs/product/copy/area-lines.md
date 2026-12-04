# Copy: the station card's area lines

Product manager, for Platform. One line per utility area, in EN and JA, read by
`dt/publish/area_lines.py` into the card's `area_lines` field. It replaces
`PGDT_state/pm/grid-0.2.0_area_lines.md`, which was outside the repository and carried a release
version in its name (grid-0.2.0 consistency audit, S3; decision 0026). The file outside keeps the
served wording until this text is approved; then Platform repoints `area_lines.py` here and the
file outside is retired.

**Sources.**
- **Wording:** the validation account (`docs/product/claims/validation-account.md`). Nothing here
  claims more than the account. This is claims wording: Validator, Reviewer, then the Lead (D55).
- **Terms:** the glossary's: "compared with measurements", "checked against the area total",
  "not yet validated", calibration area, published sales to high- and low-voltage customers,
  reload, scored again.
- **Figures:** a `{kn:<key>}` placeholder each, filled from `docs/key_numbers.json` at build time.
  No number is typed.

**Rules the lines follow.**
- Basis: the register (the published headline), stated once on the card.
- A tier with a zero count has no clause. The build checks that every count it fills is non-zero
  and stops otherwise; if a later run changes which counts are zero, the clauses change with it.
- Tokyo carries the calibration-area line. Kansai, Chubu and Hokuriku carry the as-of note until
  they are scored again (D48).
- The area-total figure is annual (corrected 2026-10-17, audit B1, Validator): over FY2024, the
  estimate's mean net flow summed over every substation the estimate covers in the area, which includes some not listed in the register, against the area's mean published
  sales to high- and low-voltage customers over the same year (`dt/validate/coverage_reconcile.py`).
  It is never called a representative week or the government's demand statistic.
- Every line ends with the same sentence: no hourly or daily accuracy is stated (decision 0004).
- Area names follow the glossary pattern: "<name> area" in EN, and the glossary's area name in
  JA. Never the upper-case code.

## EN

| Key | EN |
|---|---|
| HOKKAIDO | Hokkaido area. Substations by validation tier — checked against the area total only: {kn:tiers.register.by_area.HOKKAIDO.T2}. No substation here has its own measurement to compare with. Over FY2024 (April 2024 to March 2025), the estimate's mean net flow, summed over every substation the estimate covers in the area, which includes some not listed in the register, is {kn:capture_fy2024.by_region.HOKKAIDO} percent of the area's mean published sales to high- and low-voltage customers over the same year; that statistic never enters the estimate. No hourly or daily accuracy is stated. |
| TOHOKU | Tohoku area. Substations by validation tier — compared with measurements: {kn:tiers.register.by_area.TOHOKU.T1}; checked against the area total only: {kn:tiers.register.by_area.TOHOKU.T2}; no validation tier yet: {kn:tiers.register.by_area.TOHOKU.none}. Over FY2024 (April 2024 to March 2025), the estimate's mean net flow, summed over every substation the estimate covers in the area, which includes some not listed in the register, is {kn:capture_fy2024.by_region.TOHOKU} percent of the area's mean published sales to high- and low-voltage customers over the same year; that statistic never enters the estimate. No hourly or daily accuracy is stated. |
| TEPCO | Tokyo area, the calibration area (calibrated against measurements, not a blind estimate). Substations by validation tier — compared with measurements: {kn:tiers.register.by_area.TEPCO.T1}; not yet validated: {kn:tiers.register.by_area.TEPCO.T3}. The comparisons show how well the method fits where it was tuned, not how well it works elsewhere. Over FY2024 (April 2024 to March 2025), the estimate's mean net flow, summed over every substation the estimate covers in the area, which includes some not listed in the register, is {kn:capture_fy2024.by_region.TEPCO} percent of the area's mean published sales to high- and low-voltage customers over the same year; that statistic never enters the estimate. No hourly or daily accuracy is stated. |
| CHUBU | Chubu area. Substations by validation tier — not yet validated: {kn:tiers.register.by_area.CHUBU.T3}; no validation tier yet: {kn:tiers.register.by_area.CHUBU.none}. Over FY2024 (April 2024 to March 2025), the estimate's mean net flow, summed over every substation the estimate covers in the area, which includes some not listed in the register, is {kn:capture_fy2024.by_region.CHUBU} percent of the area's mean published sales to high- and low-voltage customers over the same year; that statistic never enters the estimate. The flows were reloaded on 2026-10-13 and this area has not been scored again; these counts are from before the reload. No hourly or daily accuracy is stated. |
| HOKURIKU | Hokuriku area. Substations by validation tier — not yet validated: {kn:tiers.register.by_area.HOKURIKU.T3}. Over FY2024 (April 2024 to March 2025), the estimate's mean net flow, summed over every substation the estimate covers in the area, which includes some not listed in the register, is {kn:capture_fy2024.by_region.HOKURIKU} percent of the area's mean published sales to high- and low-voltage customers over the same year; that statistic never enters the estimate. The flows were reloaded on 2026-10-14 and this area has not been scored again; these counts are from before the reload. No hourly or daily accuracy is stated. |
| KANSAI | Kansai area. Substations by validation tier — compared with measurements: {kn:tiers.register.by_area.KANSAI.T1}; not yet validated: {kn:tiers.register.by_area.KANSAI.T3}; no validation tier yet: {kn:tiers.register.by_area.KANSAI.none}. Over FY2024 (April 2024 to March 2025), the estimate's mean net flow, summed over every substation the estimate covers in the area, which includes some not listed in the register, is {kn:capture_fy2024.by_region.KANSAI} percent of the area's mean published sales to high- and low-voltage customers over the same year; that statistic never enters the estimate. The flows were reloaded on 2026-10-13 and this area has not been scored again; these counts are from before the reload. No hourly or daily accuracy is stated. |
| CHUGOKU | Chugoku area. Substations by validation tier — not yet validated: {kn:tiers.register.by_area.CHUGOKU.T3}; no validation tier yet: {kn:tiers.register.by_area.CHUGOKU.none}. Over FY2024 (April 2024 to March 2025), the estimate's mean net flow, summed over every substation the estimate covers in the area, which includes some not listed in the register, is {kn:capture_fy2024.by_region.CHUGOKU} percent of the area's mean published sales to high- and low-voltage customers over the same year; that statistic never enters the estimate. No hourly or daily accuracy is stated. |
| SHIKOKU | Shikoku area. Substations by validation tier — not yet validated: {kn:tiers.register.by_area.SHIKOKU.T3}. Over FY2024 (April 2024 to March 2025), the estimate's mean net flow, summed over every substation the estimate covers in the area, which includes some not listed in the register, is {kn:capture_fy2024.by_region.SHIKOKU} percent of the area's mean published sales to high- and low-voltage customers over the same year; that statistic never enters the estimate. No hourly or daily accuracy is stated. |
| KYUSHU | Kyushu area. Substations by validation tier — not yet validated: {kn:tiers.register.by_area.KYUSHU.T3}. Over FY2024 (April 2024 to March 2025), the estimate's mean net flow, summed over every substation the estimate covers in the area, which includes some not listed in the register, is {kn:capture_fy2024.by_region.KYUSHU} percent of the area's mean published sales to high- and low-voltage customers over the same year; that statistic never enters the estimate. No hourly or daily accuracy is stated. |
| OKINAWA | Okinawa area. Substations by validation tier — compared with measurements: {kn:tiers.register.by_area.OKINAWA.T1}; not yet validated: {kn:tiers.register.by_area.OKINAWA.T3}. Over FY2024 (April 2024 to March 2025), the estimate's mean net flow, summed over every substation the estimate covers in the area, which includes some not listed in the register, is {kn:capture_fy2024.by_region.OKINAWA} percent of the area's mean published sales to high- and low-voltage customers over the same year, outside the tolerance band of {kn:capture.tolerance_lower_pct} to {kn:capture.tolerance_upper_pct} percent; that statistic never enters the estimate. No hourly or daily accuracy is stated. |

## JA UI copy (composed with the glossary's terms)

JA UI copy:

```text
| HOKKAIDO | 北海道エリア:配変{kn:tiers.register.by_area.HOKKAIDO.T2}はすべてエリア合計とのみ照合しており、個々の配変を実測と照合したものはありません。2024年度(2024年4月〜2025年3月)を通して、推計の対象となるエリア内のすべての配変(台帳に載っていない配変を含む)の推計ネット潮流の平均を合計した値は、同じ年度のエリアの公表されている高圧・低圧の販売電力量の平均の{kn:capture_fy2024.by_region.HOKKAIDO}%です。この統計は推計には使っていません。時間別・日別の精度は示していません。 |
| TOHOKU | 東北エリア:実測と照合した配変が{kn:tiers.register.by_area.TOHOKU.T1}、エリア合計とのみ照合した配変が{kn:tiers.register.by_area.TOHOKU.T2}、検証区分が未付与の配変が{kn:tiers.register.by_area.TOHOKU.none}です。2024年度(2024年4月〜2025年3月)を通して、推計の対象となるエリア内のすべての配変(台帳に載っていない配変を含む)の推計ネット潮流の平均を合計した値は、同じ年度のエリアの公表されている高圧・低圧の販売電力量の平均の{kn:capture_fy2024.by_region.TOHOKU}%です。この統計は推計には使っていません。時間別・日別の精度は示していません。 |
| TEPCO | 東京エリア(標定区域。実測で標定済みで、盲検の推計ではありません):実測と照合した配変が{kn:tiers.register.by_area.TEPCO.T1}、未検証の配変が{kn:tiers.register.by_area.TEPCO.T3}です。実測との照合は、手法を合わせた区域での当てはまりを示すもので、他エリアでの性能を示すものではありません。2024年度(2024年4月〜2025年3月)を通して、推計の対象となるエリア内のすべての配変(台帳に載っていない配変を含む)の推計ネット潮流の平均を合計した値は、同じ年度のエリアの公表されている高圧・低圧の販売電力量の平均の{kn:capture_fy2024.by_region.TEPCO}%です。この統計は推計には使っていません。時間別・日別の精度は示していません。 |
| CHUBU | 中部エリア:未検証の配変が{kn:tiers.register.by_area.CHUBU.T3}、検証区分が未付与の配変が{kn:tiers.register.by_area.CHUBU.none}です。2024年度(2024年4月〜2025年3月)を通して、推計の対象となるエリア内のすべての配変(台帳に載っていない配変を含む)の推計ネット潮流の平均を合計した値は、同じ年度のエリアの公表されている高圧・低圧の販売電力量の平均の{kn:capture_fy2024.by_region.CHUBU}%です。この統計は推計には使っていません。潮流データは2026年10月13日に再取込し、その後の再評価はまだです。件数は再取込前のものです。時間別・日別の精度は示していません。 |
| HOKURIKU | 北陸エリア:配変{kn:tiers.register.by_area.HOKURIKU.T3}はすべて未検証です。2024年度(2024年4月〜2025年3月)を通して、推計の対象となるエリア内のすべての配変(台帳に載っていない配変を含む)の推計ネット潮流の平均を合計した値は、同じ年度のエリアの公表されている高圧・低圧の販売電力量の平均の{kn:capture_fy2024.by_region.HOKURIKU}%です。この統計は推計には使っていません。潮流データは2026年10月14日に再取込し、その後の再評価はまだです。件数は再取込前のものです。時間別・日別の精度は示していません。 |
| KANSAI | 関西エリア:実測と照合した配変が{kn:tiers.register.by_area.KANSAI.T1}、未検証の配変が{kn:tiers.register.by_area.KANSAI.T3}、検証区分が未付与の配変が{kn:tiers.register.by_area.KANSAI.none}です。2024年度(2024年4月〜2025年3月)を通して、推計の対象となるエリア内のすべての配変(台帳に載っていない配変を含む)の推計ネット潮流の平均を合計した値は、同じ年度のエリアの公表されている高圧・低圧の販売電力量の平均の{kn:capture_fy2024.by_region.KANSAI}%です。この統計は推計には使っていません。潮流データは2026年10月13日に再取込し、その後の再評価はまだです。件数は再取込前のものです。時間別・日別の精度は示していません。 |
| CHUGOKU | 中国エリア:未検証の配変が{kn:tiers.register.by_area.CHUGOKU.T3}、検証区分が未付与の配変が{kn:tiers.register.by_area.CHUGOKU.none}です。2024年度(2024年4月〜2025年3月)を通して、推計の対象となるエリア内のすべての配変(台帳に載っていない配変を含む)の推計ネット潮流の平均を合計した値は、同じ年度のエリアの公表されている高圧・低圧の販売電力量の平均の{kn:capture_fy2024.by_region.CHUGOKU}%です。この統計は推計には使っていません。時間別・日別の精度は示していません。 |
| SHIKOKU | 四国エリア:配変{kn:tiers.register.by_area.SHIKOKU.T3}はすべて未検証です。2024年度(2024年4月〜2025年3月)を通して、推計の対象となるエリア内のすべての配変(台帳に載っていない配変を含む)の推計ネット潮流の平均を合計した値は、同じ年度のエリアの公表されている高圧・低圧の販売電力量の平均の{kn:capture_fy2024.by_region.SHIKOKU}%です。この統計は推計には使っていません。時間別・日別の精度は示していません。 |
| KYUSHU | 九州エリア:配変{kn:tiers.register.by_area.KYUSHU.T3}はすべて未検証です。2024年度(2024年4月〜2025年3月)を通して、推計の対象となるエリア内のすべての配変(台帳に載っていない配変を含む)の推計ネット潮流の平均を合計した値は、同じ年度のエリアの公表されている高圧・低圧の販売電力量の平均の{kn:capture_fy2024.by_region.KYUSHU}%です。この統計は推計には使っていません。時間別・日別の精度は示していません。 |
| OKINAWA | 沖縄エリア:実測と照合した配変が{kn:tiers.register.by_area.OKINAWA.T1}、未検証の配変が{kn:tiers.register.by_area.OKINAWA.T3}です。2024年度(2024年4月〜2025年3月)を通して、推計の対象となるエリア内のすべての配変(台帳に載っていない配変を含む)の推計ネット潮流の平均を合計した値は、同じ年度のエリアの公表されている高圧・低圧の販売電力量の平均の{kn:capture_fy2024.by_region.OKINAWA}%で、許容帯({kn:capture.tolerance_lower_pct}〜{kn:capture.tolerance_upper_pct}%)の外です。この統計は推計には使っていません。時間別・日別の精度は示していません。 |
```
