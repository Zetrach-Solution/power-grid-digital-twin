---
name: dt-integration-audit
description: A self-audit of the consistency of the national distribution-substation demand estimation digital twin (lab_database, the canonical layer, the map front end in web/) along five dimensions. Call it yourself as a periodic check after building or changing the DT, the estimate or the visualisation for a while; when the user asks you to review consistency, to look at the work again, for a health check or for the next direction; and after a large change (loading a new utility area, a change of method, a schema migration, a topology merge). It queries the real data, scores each dimension, and returns the evidence and a plan for the next stage.
---

# Digital twin consistency self-audit

This skill checks depth (integration), not breadth (rolling out to more areas). Its purpose is to detect **integration debt, the state in which several areas' pipelines have merely been placed under the same UI and database**, to score it along five dimensions, and to produce a plan for the next stage.

## Principles (how to approach the audit)
- **Judge from real data.** Query the current state with `docker exec -i "$PGDT_DB" psql`, not from memory or comments.
- **Be honest.** Mark what the data makes impossible (true date synchronisation, national public 6.6 kV data, capacities that are not published) as "not possible", and keep it apart from the consistency that can be achieved.
- **"Same display = same meaning"** is the pass condition for the visualisation (is a green dot, an APE or "distribution substation" a different thing from one area to another?).
- **Accuracy and validation are separate axes.** Always tell whether a high APE means "the estimate is bad" or "the ground truth is a partial measurement" (the Tohoku type: the partial-truth trap).

## Procedure: query, then score, each of the five dimensions

### 1. Database consistency (layering, dual models, drift)
```sql
SELECT table_schema,count(*) FROM information_schema.tables WHERE table_schema IN ('lab_data','public_data','canonical','validation','staging') GROUP BY 1;
-- is canonical a projection of lab_data (confirm zero drift):
SELECT count(*) FROM canonical.demand cd JOIN lab_data.estimated_demand e ON cd.node_id=e.utility||':'||e.station_id AND cd.ts=e.ts WHERE round(cd.demand_mw::numeric,2) IS DISTINCT FROM round(e.demand_mw::numeric,2);
```
Deduct for: drift > 0 between the dual models / LT_true (the validation schema) mixed into estimate tables / staging left behind in a production schema.

### 2. Data-structure consistency (grain, vocabulary, provenance)
```sql
-- inconsistent grain of "distribution substation" (TEPCO 6.6 kV / others 66 kV / misclassified 110 kV+):
SELECT grain,count(*) FROM canonical.node WHERE role IN ('leaf','transit','der','isolated') GROUP BY grain;
-- are the channel and provenance controls in effect:
SELECT count(*) FROM canonical.channel_map; SELECT coord_source_canon,count(*) FROM canonical.node GROUP BY 1;
-- opcap fill rate:
SELECT utility,count(*) tot,count(opcap_mva) cap FROM lab_data.substation_master WHERE node_type='haihen' GROUP BY utility;
```
Deduct for: grain not stated, so a green dot means different things in different areas / channel vocabulary inconsistent / opcap missing, so the level cannot be calibrated.

### 3. DT (national) consistency (time synchronisation, grain, topology completeness)
```sql
SELECT utility,season,fy,rep_week FROM lab_data.estimation_run ORDER BY utility;  -- there is no common week: no date synchronisation is the normal state
SELECT confidence,count(*) FROM canonical.topology GROUP BY 1;                     -- how well the multi-source merged topology is supported
SELECT utility,count(*) FILTER (WHERE measured=false) FROM canonical.pdf_edge GROUP BY utility; -- unmeasured lines (a source of overestimation)
```
Deduct for: an opaque time basis / topology not merged, or without provenance / unmeasured lines not accounted for.
Note: true date synchronisation is impossible in principle, because each utility's FY differs → the achievable goal is a unified season plus transparent metadata.

### 4. Estimation-method consistency (single engine, correction path, validation quality)
```sql
SELECT engine,count(*),string_agg(DISTINCT level_method,',') FROM lab_data.estimation_run GROUP BY engine; -- is every area on unified_residual_v1
SELECT valid_tier,count(DISTINCT node_id) FROM canonical.demand GROUP BY 1;  -- T1/T2/T3
```
- REGION_CONFIG in `analysis/unified/engine.py` is the canonical configuration. Check that the correction path (generator exclusion / inter-tie exclusion [on hard evidence from equipment names] / sign correction [on physics] / through-flow correction) is applied uniformly.
- **★ The validation-quality trap**: diagnose high-APE stations by truth / capacity. If the load factor (truth ÷ capacity) is below 0.05, it is **partial truth** (a problem with the validation data, not with the estimate). Do not mistake it for "the estimate is bad" (this is what Tohoku's 653% turned out to be).

### 5. Visualisation consistency (uniform meaning)
- Does a measured-station marker on the map (web/), meaning "station-level measurement exists for distribution (evidence-based, including single-unit and gateway cases)", mean the same in every area?
- Are the observation grain (6.6/66/110 kV), the time basis (season/FY), the method and the validation tier transparent in the map's station panel?
- Are inter-tie transformers (orange) identified on **hard evidence from equipment names** (and not flagged haphazardly from accuracy)?

## Scoring and output
Score each dimension from A to F (with the supporting figures alongside). Output a scorecard table → per dimension, what is achieved and what debt remains → **a plan for the next stage in priority order** (well-evidenced and safe items first).

Past reference point (as of 2026-06-29, for reference): DB A- / structure A- / DT B / method B+ / visualisation A-.
The kinds of real remaining debt: (1) refining the apportionment of the through-flow correction (the Chugoku type: genuine overestimation) and rolling it out to other areas; (2) flagging partial truth (the Tohoku type); (3) tying edges to geography with LINE geometry; (4) T2 for the remaining seven areas from the utilities' electricity forecast pages; (5) stating that non-public data (6.6 kV, Hokuriku's 66 kV capacities) cannot be obtained.

## Related memory
[[project-national-unification]] (the unification phases from P0 onwards, and everything that session produced) / [[project-tepco-pipeline]] / [[project-tepco-rules]] (the LT_true ban, leakage prevention).
