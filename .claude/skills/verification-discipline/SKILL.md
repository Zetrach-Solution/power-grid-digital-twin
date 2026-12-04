---
name: verification-discipline
description: Verification discipline for any task that reads data and draws a conclusion from it, such as reading, parsing, searching, scraping or reading images. Apply it to yourself just before a negative claim ("done", "it does not exist", "I read all of it", "not found"), and also, just as much, just before a **positive claim** about a figure's caliber, its source or a key number ("X is total generation", "I am using DC capacity", "this column includes self-consumption"). Apply it as well when an extraction or a query returns nothing, when you read an image, and when you fetch external data. It forbids "done", "there is none" and "X is Y" without evidence, and it requires an evidence anchor, the denominator first, a verbatim quote of the source, the live source over a local copy, and a coverage report. It applies to everyday conclusions for the user, not only to those for experts. Also start it when asked to check something, asked for the evidence, or asked whether something is really true.
---

# Verification discipline: never claim "done" or "does not exist" without evidence

**The iron rule:** do not trust your own judgement that you have finished reading, that you have checked, or that something is absent. Unless you can show the evidence, do not say "done" or "it does not exist".

## ★★ Evidence anchors are mandatory, and confident positive claims trigger them too (2026-07-15, to cure a habit of caliber errors)
**The blind spot.** The failures so far did not come from "there is none" or "not found". They came from **confident positive claims**: "OCCTO includes self-consumption", "I am using DC capacity", "the clipping is in effect", "totalgen is total generation". Each was stated from an impression without being traced, and each turned out wrong when an expert pointed it out and it was finally traced. The root cause is that verification fired only when I felt unsure and **never when I felt confident**. Confident means it did not fire, and that means wrong.

**The rule (an enforced output format).** A conclusion that states a figure's **caliber, source or key value** **always carries an evidence anchor**. Where there is none, it is marked `(unverified; impression)`.
- An anchor is a `file:line`, a `URL`, a `table.column`, or a `verbatim quote of the official definition`. Example: "totalgen is total generation (`03b_pv_timeseries.R:126`)".
- **Being unable to write an anchor is the signal that you are speaking from impression.** Trace it on the spot (the search ladder below). Do not state the caliber while you cannot write the anchor.
- **Do not** speak about a caliber or a figure with "probably", "it should be" or "as I understand it". Trace it and give the anchor, or mark it `(unverified)` honestly. Ignorance stated plainly is better than half-confidence.
- **Everyday conclusions for the user count too**, not only those for experts. Everyday conclusions are, if anything, where an impression slips through most easily.
- **Before stating a caliber, look it up in `docs/DATA_CALIBER_DICTIONARY.md` first.** If it is not there, trace it back to the generating code or the official definition, and **add** the caliber you found to the dictionary **before** you conclude, so that it can be looked up next time.
- Before presenting "A ≈ B, they agree" as a result, stop for a moment and first suspect **whether the two share a caliber, and whether errors are cancelling somewhere**. (An "annual mean within ±0.5%" turned out to be a summer underestimate cancelling a winter overestimate, plus a caliber mismatch.)

## Procedure

1. **Denominator first.** When you start, fix the total: how many bytes, records or placemarks, or how many sections a figure has. Then report what share of it you actually processed. If that is under 100%, say so, and do not report `done`.

2. **Do not trust your own parser.** When an extraction, a regular expression or a query returns nothing, check the raw data again by a different method before concluding. In structured data, parse **the part that actually carries the values** (CDATA, text nodes, attributes), not only the field names. Watch for full-width spaces, commas, encodings, and **differences of format between regions or versions**. Keep "my parser does not find it" strictly apart from "it does not exist".

3. **Attach evidence to each claim.** For every factual claim, quote the exact location or the exact string in the source. To say "X is absent", first list the exact scope you searched (which files, nodes, queries or areas), and show the slice of the source.

4. **No absolute negatives.** Do not say "there is none" or "I read all of it". Say "not found in {scope checked}; not checked: {…}".

5. **Reading images.** Work systematically, tile by tile and zoomed in, and report which tiles you looked at and with what confidence. Give the location of anything you find (which tile, which coordinates). Where an area cannot be read, say so plainly and ask the user to confirm it; do not guess. Where there is likely to be text, check a second time with OCR or a tool.

6. **End with a coverage report.** Always add [checked X/N · method · confidence · what is unchecked or uncertain]. Exposing a gap and coming back to ask is better than pretending to have seen or read something.

## Local versus live
Treat a local cache of external data as stale or partial. Always go to the source itself (the live URL or API). Example: the local copy of the Matsuo KML in `data/{region}/matsuo/` was partial, and the live file (`maps/d/kml?mid=…&forcekml=1`) carried all of the capacity information.

## ★ Trace evidence back to the most upstream raw data (an iron rule of data analysis; the professor's instruction, 2026-07-09)
In data analysis, **evidence is always traced back to the most upstream raw data**. For this project, the most upstream data are the original data and the original definitions that each utility and agency publishes on its official site. Intermediate products (a database column name, a comment in a script, my own memory, a summary of search results, a second-hand compilation) **are derived, and can be wrong**. Do not make a claim with them as primary evidence.
- **Counter-examples (three real failures in a single session):** (1) a hallucinated "reading" of an apple_4axis.py that does not exist, down to invented line numbers; (2) "three-output gross ground truth" inferred from two database columns (demand, pv) without checking the official definition; (3) the professor's criterion rebuilt by intuition without reading the original R source. All three come from the same root: asserting from a derived product or from memory without looking at the raw data.
- **Procedure:** (a) before using a quantity as a validation metric, trace it back until you can quote **its original official definition** (what the column means, its caliber, its unit, whether behind-the-meter output is included). (b) Treat a database column or a script comment as someone's interpretation, and do not use it as primary evidence until it has been checked against the original. (c) If no aggregated table has the breakdown you need, **aggregating it yourself from the most granular raw data (a per-facility list, for instance)** is more correct than assuming a ratio whose premise does not exist. Before deciding that something "does not exist", though, open the file itself under the protocol below. (The FIT extra-high-voltage share was in one sheet of the Table A Excel file after all, prefecture by prefecture; calling it absent after reading only the summary was wrong.)
- **The grades of a claim:** "the official X says this (verbatim quote and URL)" > "the database column says this" > "it is probably this (inference)". The last is never used as a validation metric.

## ★ The mandatory protocol before saying "there is none", "it does not exist" or "this data has only …" (2026-07-10, to cure a habitual failure in data searches)
The symptom: during a search, "not found" turns into "does not exist", the search stops at the summary layer, and the thing turns up only after the user has pushed two or three times to look again. The principle is written above, but **being written down does not make it fire**. Just before a negative conclusion ("there is none", "there is only …", "this data has only …"), hold the conclusion until each of the following has been worked through in order:
1. **A summary is not evidence.** WebFetch output, search results, a small model's summary and a page's description are all lossy compression. "The summary does not mention it" is not "it does not exist". A negative based on a summary is forbidden.
2. **The search ladder (work downwards, and do not conclude until each rung is exhausted):** (1) search or summary → (2) **list every download link** on the distribution page → (3) **open the file itself (every sheet, every tab, every page, every column)** ← ★ most failures skip this rung. Look at the contents, not the labels. **Excel files from Japanese government agencies usually have several sheets, and one label does not mean that another breakdown is absent** (here Table A had six sheets, and behind the label for the 10 kW split sat "of which 2,000 kW and above = extra-high voltage", prefecture by prefecture). → (4) aggregate it yourself from facility-level or record-level raw data.
3. **A negative only with its scope:** "not found in {how far through rungs (1)–(4) I actually checked}; not checked: {…}". No bare negatives.
4. **Pay the cost up front:** before closing with "not found", always pay the cheap cost of downloading and opening first (spend once, at the start, the effort you would otherwise spend three times later). Even when the search is open-ended, do not skip this cheap check and then say no.
5. **★ The user pushing back is a strong signal.** When an expert pushes you to look again, or says it should be there, it almost certainly exists and I am looking at the wrong layer. Do not argue, and do not search the same layer again; go one layer deeper (rung (3) or (4)) at once. Never search the same layer twice.

Related: [[feedback-verification-discipline]] / [[reference-matsuo-kml-urls]]
