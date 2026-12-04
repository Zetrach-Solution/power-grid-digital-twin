# Copy: claims

Product manager, 2026-10-23, for Platform's `/v1/claims/{claimId}` route, which reads this file through the product
text loader (`dt/publish/product_text.py`). A claim is what the product says one kind of value is, and its limits
(glossary, "claim"). Each claim has an identifier with no version in it (decision 0026), a one-line text and a caveat.

**Who wrote what.** The English rows are the Validator's, word for word, from
`PGDT_state/validator/headroom_claim_text_2026-10-23.md` (as amended after [Zetrach-Solution/power-grid-dt-history#850](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/850)). The Japanese rows are composed by the product manager from
the glossary's terms, not translated word for word. The Validator checks the Japanese against the English.

**Rules the text follows.**
- A row key is `<claim id>.text` or `<claim id>.caveat`. The id is the build definition's (`headroom_claim_id`), and
  stays when the wording changes; a change of wording goes in the changelog.
- The caveat here is the member caveat, which carries the load-side sentence again since decision 0038 (Validator's
  amendment of 2026-10-27, adopted by the Lead). The id `headroom-indicative` is unchanged; the change of wording is in
  the grid changelog.
- No figure, no estimate version and no run id.

## Indicative headroom

| Key | EN |
|---|---|
| headroom-indicative.text | Indicative headroom is a screening value from each substation's operating capacity and this project's estimated hourly net flow; it is not an engineering study and not the available capacity a utility publishes. |
| headroom-indicative.caveat | Indicative headroom is a screening value from each substation's operating capacity and this project's estimated hourly net flow. It is a screening bound on thermal capacity only. It does not test voltage, which on a long feeder can limit connection first, so the value may overstate what can be connected; it also leaves out the thermal limits of lines, protection and loss of a circuit (N-1), and it is not at feeder level. It is least reliable for substations with large, sparsely populated estimated service areas. It is not the available capacity a utility publishes, and it does not replace the utility's connection study. Outside the Tokyo area the estimated levels rest on two constants fitted in Tokyo, whose inputs cannot be rebuilt or checked today. Where no published flow set a substation's level, its estimated level comes from its equipment capacity, so its load headroom would only restate that capacity: no load headroom is shown for it. |

JA UI copy:

```text
| headroom-indicative.text | 接続余地の目安は、各配変の運用容量と、本プロジェクトが推計した時間別のネット潮流から求めたスクリーニング用の値です。工学的な検討ではなく、電力会社が公開している空容量でもありません。 |
| headroom-indicative.caveat | 接続余地の目安は、各配変の運用容量と、本プロジェクトが推計した時間別のネット潮流から求めたスクリーニング用の値です。熱容量だけを見た上限で、電圧は確かめていません。配電線が長いと電圧が先に接続を制約することがあるため、この値は接続できる量を多めに示すことがあります。線路の熱容量、保護、1回線故障(N-1)も考慮しておらず、配電線単位の値でもありません。推定供給区域が広く人口がまばらな配変では、最も当てになりません。電力会社が公開している空容量ではなく、電力会社の接続検討に代わるものでもありません。東京エリア以外の推計の水準は、東京で求めた2つの定数に基づいており、その入力は現在、作り直すことも確かめることもできません。公開された潮流で水準が決まっていない配変では、推計の水準が設備容量から来ているため、需要の余地は容量を言い直すだけになります。そのため、その配変には需要の余地を表示しません。 |
```

## Open

- None. The two differences from `headroom.md` that the first draft recorded were settled by the Validator on
  2026-10-23: `headroom.md` is the reference. The caveat here is "Headroom, caveat, member" without its parenthetical
  ("an estimate under development, built {built}"), so the claim route and the card say one thing.
