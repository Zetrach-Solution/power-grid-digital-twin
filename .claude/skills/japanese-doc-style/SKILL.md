---
name: japanese-doc-style
description: Character and vocabulary rules for Japanese material written for the professor and the laboratory (docx, xlsx, pdf, md, and frontend interface text). It keeps out simplified Chinese characters and casual English words, and writes in plain Japanese technical vocabulary. Apply it to yourself just before creating or revising a Japanese Word, Excel or PDF file, a manual, delivered material, slides or an interface label, and again when checking the output. Start it when the user asks for Japanese, says the material is going to the professor, says not to mix Chinese or English in, or asks for a Japanese document, and also when you are working in Chinese but the deliverable is in Japanese.
---

# Character and vocabulary rules for Japanese-only deliverables (documents, interface text, product display)

**Scope (not documents alone):** the rules apply not only to documents in docx, xlsx, pdf and md, but equally to **all display text in the digital twin and its frontend**: tab names, buttons, legends, tooltips, labels, empty-state messages and error messages. Interface text is short, every user is sure to see it, and no context can hide it, so **unnaturalness shows there most. It comes first, and it gets steady, careful work**. The trigger is not "when writing a document" but "whenever you place even one character in a Japanese deliverable".

**The iron rule:** a Japanese deliverable (a document, interface text, product display, slides, delivered material) **mixes in no Chinese (simplified characters or Chinese vocabulary) and no casual English words**. Write it in plain Japanese technical vocabulary. Even when the working language is Chinese, none of it is carried into the Japanese of the deliverable.

## Two ways to fail (surface and structure)
When the Japanese in a deliverable reads as dubious or not quite natural, the cause lies at one of two levels. Unless both are dealt with, it reads as unnatural to the client and to the professor.
1. **Surface contamination**: simplified characters, Chinese vocabulary or casual English words left in as they are. → Caught by the mechanical check (grep) below.
2. **Structural translationese (calque)**: no simplified characters at all, but a Chinese or English sentence in one's head was swapped into Japanese as it stood, so the word order, particles and phrasing read like a translation and sound unnatural. **grep does not catch it.** This is what an earlier reader pointed out: the text read like AI output, not like something an ordinary Japanese writer would produce.

## The core rule: do not translate; compose in Japanese
- **The language of the conversation is not the language of the deliverable.** A conversation with the user may mix Chinese, English and Japanese (speed comes first, and the user may mix them freely). But **every sentence that goes into a deliverable (interface text, a docx, the product, a delivered document) is fixed to Japanese alone**. Keeping the conversation's language out of the deliverable is always this side's responsibility.
- **Write in Japanese directly from the concept.** Do not translate a sentence you thought out in Chinese or English. Start from how a Japanese practitioner or researcher would name the thing and say it. Translation keeps the structure of the source language and breeds calques; composition comes out in the native language's own patterns.
- Examples: rather than translating 「捆绑估计」 and putting the result in place, name the equipment in distribution practitioners' terms, from what it actually is. For 「做一个渐变」, do not render it word for word; describe in Japanese how colour shows larger and smaller values. <!-- cjk-ok: professor -->

## Criteria

### What to exclude
<!-- cjk-ok-begin: professor -->
1. **Simplified characters** (forms that differ from the Japanese ones): 网/复/现/较/单/优/类/应/边/组/队/样/产/严/细/则/总/门/间/关/闭/问/题/据/处/规/图/拓扑(扑) and the like. Always use the Japanese form: 網・複・現・較・単・優・類・応・辺・組・様・産・厳・細・総・問・題・処・図.
2. **Chinese vocabulary** (replace with native Japanese or Sino-Japanese words): 网站→公式サイト, 里面→内, 做了什么→何をしたか, 复现→再現, 这个/那个→この/その, 然后→次に, 文件→ファイル, 参考 (acceptable).
3. **Casual English words** (replace them with written Japanese terms): topology→トポロジ/系統接続, Voronoi→ボロノイ図, reproduce→再現, download→取得/ダウンロード.

### What is allowed (do not force a Japanese rendering)
- **Units and notation**: MW, kV, kWh, MVA, % (universal technical notation).
- **Established abbreviations (with the full name alongside at first use)**: OCR(光学文字認識), IPF(反復比例調整法), CSV/PDF/ZIP, URL, Shift-JIS.
- **Proper nouns and identifiers**: organisation names (METI=資源エネルギー庁, EGC, OCCTO), product names (Google マイマップ, Nominatim), KML MID strings, file names and domains.

<!-- cjk-ok-end -->

In short, the words that make up a sentence are Japanese, and symbols, proper nouns and established abbreviations stay as they are. When an English word is a borderline case, fall back to a native Japanese word or a katakana technical term.

## Mechanical check before output (mandatory)
After generating a docx or similar file, extract the body text, grep it for simplified characters and Chinese vocabulary, and confirm zero hits before delivering it. Also remove control characters hidden in text runs (0x0B and the like).
<!-- cjk-ok-begin: professor -->
```python
t = extracted_body_text
simp = "网复现较单优类応边组队样产严细则总门间关闭问题据処規図扑做站维净剧"
assert not [c for c in set(t) if c in simp]              # zero simplified characters
assert not [w for w in ["网站","里面","这个","文件里","复现","然后"] if w in t]  # zero Chinese vocabulary
```
<!-- cjk-ok-end -->
If anything is found, correct it into Japanese and regenerate. Do not ship on "it is probably fine" (the denominator-first and evidence-first rules of [[feedback-verification-discipline]]).

The mechanical check **catches only the surface** (simplified characters and known Chinese vocabulary). Once zero simplified characters is confirmed, go on to **read the text through with a native speaker's eye**: would a Japanese reader meeting it for the first time snag on the word order, the particles, redundancy, katakana used as literal translation, or phrasing that reads as translated? If so, start again from the composition (translating again does not remove translationese). For high-risk text, such as a presentation or material for the professor, the chosen terms and phrasing may be put once to the user's judgement as a native speaker (a human gate for the remaining risk).

## Common replacements
<!-- cjk-ok-begin: professor -->
| Chinese / English | Japanese |
|---|---|
| 网站 | 公式サイト / ウェブサイト |
| 数据来源 | データ来源 (or 出典) |
| 复现 / reproduce | 再現 |
| 拓扑 / topology | トポロジ / 系統接続 |
| Voronoi | ボロノイ図 |
| 做了什么 | 何をしたか |
| 列 / 字段 | 列 / 欄 |
| 精度 | 精度 (acceptable) |
<!-- cjk-ok-end -->

Related: [[feedback-latex]] [[feedback-paper-format]] [[feedback-verification-discipline]]
