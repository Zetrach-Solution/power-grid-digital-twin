# Member station-level export: route and audience (design note)

Platform, 2026-11-08. For the requirement `docs/product/proposals/station-level-export.md` ([Zetrach-Solution/power-grid-dt-history#1190](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/1190), the project lead's yes of 2026-11-08, decision 0027 class 6). This note names
the route, the audience change, the rules the file keeps and what is open. Nothing is built yet; the next step is to agree this, then the PM's copy rows, then the route.

> **Superseded in part, 2026-11-13.** The project lead decided that the public-data estimates are open data behind member login. The capacity floor, the daily-mean fallback and the
> "left out under the floor or with no capacity" rule described below are gone: every station with a series is exported hourly, and only a station with no series is left out and counted. The
> size limits, the audit record and the NDA protections stand. The text below is the record of the design as it was agreed on 2026-11-08.

## Finding that shapes the design: the member series is already on the register basis

The requirement says the internal hourly export is on the engine-id basis and a member export must map it through `validation.station_key_map` (`kind='master'`). That mapping
is already done where it belongs. `pub.station_series` (net, gross and PV as float16 runs of 8,760 hours) is keyed by the **register key** `UTILITY/station_id`. Its loader
(`db/pub/load_station_series.py`, `dt/publish/station_series.py`) reaches each register station through its card's engine id and loads a row only where the card draws a line; a
station with no series, or one that would be a sum of several, gets no row and never a summed or invented one. The member API already serves one station from that table
(`/v1/stations/{key}/series`, `series.bin`), behind the station-hourly gate (the capacity floor).

So the export **reads `pub`, as the member API does, and never reads `lab_data`, the hourly export's files or the engine-id basis.** The hourly export (`dt/publish/hourly_export.py`)
stays an internal writer; its audience does not change. The requirement's line "changing the hourly export's audience from internal to member" is met by the route reading
the publication tables, not by opening the writer. This departs from the requirement's wording and needs the PM's and the Lead's agreement.

Consequence for coverage: the export covers the stations that have a series row, a subset of the register coverage. The file says how many stations it holds and how many of
the request were left out and why (no series, or under the capacity floor), counted from the request and the file, never typed.

## The route

`GET /v1/export/series`, a byte route like `/v1/headroom/export`, member and internal audiences, no public tier (the public tier follows the end of ESI period 4).

| Query | Meaning |
|---|---|
| `scope=station&key=UTILITY/station_id` | one substation |
| `scope=area&area=UTILITY` | every substation of one area that has a series |
| `scope=keys` (POST, JSON `{"keys": [...]}`) | the grid's filtered list; a POST because a filtered list does not fit a URL |
| `vars=net,demand,pv` | which variables, default all three (the API's names; `demand` is the stored `gross`, which the file calls estimated total demand) |
| `lang=en` or `ja` | the language of the header block |

The grid's own filtered list (rows and columns, CSV and GeoJSON, `spec-station-grid.md` item 8) is a second, smaller export over `pub.station` and the card's tables; it carries no
hourly value. Open: whether the Product Engineer builds it from the bundle the page already holds, which needs no new route.

**Shape of the file.** One row per station and hour, long form: `station_key, hour_jst, estimated_net_mw, estimated_total_demand_mw, estimated_pv_mw, validation_tier, held_back, basis`
(the requested variables only, then the three designation columns of rule 5). The names are the PM's, from the copy row "Series export, columns" ([Zetrach-Solution/power-grid-dt-history#1203](https://github.com/Zetrach-Solution/power-grid-dt-history/issues/1203)), so they live in one place and a change to them changes that row in the route PR; they use the glossary's terms and say "estimated"; "demand" alone is not the glossary's word.
This route exports estimated series only. Measured flows are not in it: decision 0039 lets a member see them as data labelled with its basis, and the disclosure policy forbids
mixing measured and estimated values in one series without labels, so a measured-flow export is its own route with its own basis column, when the project lead wants it. `hour_jst` is the hour's start
as an ISO timestamp in JST, derived from the hour index and the fiscal year in the build, not typed. Positive is load, negative is reverse flow, as everywhere. Cell values go
through `dt/api/export.cell` (a leading `=`, `+`, `-` or `@` is prefixed), with the UTF-8 byte order mark the headroom file uses. A leading block of `#` lines carries the header:
the filters in force, the data date, the units, the station and row counts, the left-out count, the caveat and the terms line. The file is one CSV with this `#` header block (the PM's choice, 2026-11-08).

## Rules every file keeps, and how each is held

1. **Columns are fixed in code, not filtered afterwards.** A byte route is not run through the member disclosure middleware (`dt/api/export.py` says so for the headroom file), so
   the member column list is a constant and the rows are built from member-readable tables only. A test reads the header of the member and the internal file against the hidden
   names (as `test_api_export.py` does for the headroom file), and fails if a column is added without being classed.
2. **No internal fields.** Never a run id, estimate version or label, commit, build id, tier-notes hash, engine layer or series basis; the data date replaces them. An internal
   file may add the run id, as the headroom file does.
3. **`dt/disclosure` on every export, and the held-back rule on every column.** Each request goes through `dt.disclosure.release(audience, grain, what=...)`, which decides
   from the policy file and writes the audit line (who, what grain, when). The headroom route calls `rules.decide` and records nothing; this route records. Per request the call
   carries the audience, the grain `station_hourly`, the station's capacity **from the same function the series route uses** (one source for the floor, so the two routes cannot
   disagree) and the evidence class `estimated` with labelled true. It fails closed: a refusal is a 403 naming the rule, with the coarser grain on offer, and no row is read first.
   The audit path (`DT_AUDIT_PATH`) and the preflight that stops the API when it is unset or unwritable are a condition of switching the route on, not a later task.
4. **The station-hourly gate applies per station.** A station under the capacity floor, or with no capacity, is not exported at hourly grain (the series route refuses it with a
   403). In a list or area export such a station is left out and counted in the header's left-out line with its reason. It is never replaced by a daily mean; this note rules no
   daily fallback in.
5. **Three designation columns per station, and no others of this kind** (the Validator's ruling on this note; decisions 0038 and 0039). Each row carries, in the words the card
   uses, read from `pub.product_copy` and never typed: the **validation tier** (compared with measurements, checked against the area total, not yet validated, no validation tier
   yet), the **held-back designation** as yes or no, and the **basis marker** (built on a published flow, model estimate). Never the engine layer (z1, z1s, z2), the answer-key
   mapping (`validation.flow_truth_membership`, `flow_truth_rule`), a tier-notes hash, or anything NDA or Zenrin.
   **A station whose level was set from capacity** keeps its net series: "no published flow" is a reason for the load headroom value only. What marks it is the basis marker
   (model estimate), which is two-valued, already in the headroom export and allowed by 0038, not the engine layer. The header adds one sentence, from the PM's copy, for stations
   marked model estimate: no published flow sets their level; it rests on the station's capacity and on two constants fitted in Tokyo (the load factor and the closure factor, as the
   method page says). Without it a member reads a model number as a measured-flow estimate.
6. **The caveat, and no typed figure.** The caveat comes from `pub.product_copy` (the PM's rows, in the member's language), and every count in a header from the file or from
   `docs/key_numbers.json`. A placeholder nobody fills stops the export (`file_note` in `dt/api/export.py` already does this).
7. **Missing hours are empty cells, never zero.** The series can have hours with no value (the fault mask). The file writes an empty cell for them, and the header counts them per
   variable, from the file.
8. **Counts are on the register basis.** Everything in the header is counted from the request and the file, on the register key; no engine-id count appears.
9. **Authentication before any read.** An unauthenticated request gets 401 from the audience middleware before the route runs; a test asserts that no query is issued.

## Size and cost

A single station is 8,760 rows. An area is that times its stations with a series; the whole set is the stations with a series times 8,760. The API's middleware reads a byte route's whole body before it sends it, so the file is built in memory; the limit below is what bounds that. The route refuses a request above
a limit with a 413 that names the limit and the narrower scope to ask for. The limit is a setting in the disclosure policy (`series_export.max_stations`, rules not values), set
after Platform measures the largest area in the publication database; this note does not type it, and the route answers 503 until it is defined. Requests per member are limited at the gateway (Caddy), and each
export writes one audit line, so a member who pulls everything is visible.

## Tests that come with the route

Header against the hidden names for both audiences; exactly the three designation columns of rule 5 and no engine layer; the evidence label and the shared floor function; a model-estimate station keeps its net series and carries the basis marker; a missing hour is an empty cell and is counted; no run id and no engine id in a member body; the station-key basis (every `station_key` is in `pub.station`); a station without a
series is left out and counted, never filled; a station under the floor is refused alone and left out of a list; unauthenticated gets 401 with no query run; the audit line is
written, and a refusal writes one too; the size limit refuses with a 413; a formula-looking station name is prefixed; the counts in the header equal the rows.

## A station whose level was set from capacity

The grid card draws a net series wherever `station_card.draws_series` is true (the notes do not mark the series not available, and it is not a sum of several). "Level from capacity"
(`no-published-flow`) is a reason for the **load headroom** value only (`dt/publish/headroom.py`); it does not take the net series away. So such a station's net, demand and PV series are
exported exactly as the card draws them, no more and no less. What marks these stations is the basis marker (model estimate), the third designation column of rule 5, not the engine layer, which is an internal field that no member file
carries. The header adds the PM's one sentence for stations marked model estimate (rule 5), so a member does not read a model number as a measured-flow estimate.

## Open

- **Validator:** agreed on 2026-11-08 with the five changes above (designation columns, estimated-only, `release` conditions, capacity-set stations, empty cells). The Validator reads the route's PR for the three columns, the evidence label, the shared floor function, the audit setting and the empty-cell rule.
- **PM:** the copy rows (file header, terms line, left-out line, the model-estimate sentence, the three designation words) in `docs/product/copy/` before the route reads them; the filtered-list export from the bundle or from a route.
- **Terms:** the default line "for the member's own use, not to be redistributed" until the project lead decides the licence.
- **Platform:** the size limit, after the measurement above.

## Sequence

1. This note agreed (Lead, PM, Validator). 2. The PM's copy rows. 3. The route, the disclosure check, the audit setting with its preflight and the tests, one Platform PR, with the Validator on the disclosure check.
4. The Product Engineer's button and the Download tab against the route's OpenAPI entry.
