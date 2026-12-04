-- migrate_015: English columns for the metric catalogue (2026-08-01)
--
-- Why in the database and not in the display: canonical.metric_catalog is the single source of truth for the
--   vocabulary's definitions, and the map embeds it at build time. "Definitions and display cannot drift apart" is
--   what the consistency tab's caveat claims. English copied into a build script would make that claim true of
--   Japanese only. The columns were named name_ja / definition_ja / caveat_ja from the start: the place for this
--   extension was left open, and it only needs filling.
--
-- Reversibility: every added column is nullable; ALTER TABLE ... DROP COLUMN removes one. The existing _ja columns,
--   rows and keys are not touched.
--
-- How the English is written: composed, not translated word for word. The Japanese source is short and dense with
--   terms, and carried over literally into English it would not read. It is rewritten as English a grid engineer
--   reads; symbols (z1/z1s/z2, k̂, pt/bk/qt/dm) and numbers stay as they are, since they are identifiers, not text.

ALTER TABLE canonical.metric_catalog ADD COLUMN IF NOT EXISTS name_en       text;
ALTER TABLE canonical.metric_catalog ADD COLUMN IF NOT EXISTS grp_en        text;
ALTER TABLE canonical.metric_catalog ADD COLUMN IF NOT EXISTS definition_en text;
ALTER TABLE canonical.metric_catalog ADD COLUMN IF NOT EXISTS caveat_en     text;

UPDATE canonical.metric_catalog AS m SET
  grp_en = v.grp_en, name_en = v.name_en, definition_en = v.definition_en, caveat_en = v.caveat_en
FROM (VALUES
 ('tier.T1_measured','Validation tier','T1 measured comparison',
  'Compared directly against per-station measured distribution truth (including single-unit and gateway cases).',
  'The population behind the clean APE statistics. canonical, the validation tab and the map all use the same set, guaranteed by a build-time contract.'),
 ('tier.T2_aggregate','Validation tier','T2 aggregate energy balance',
  'Consistency is checked only against the regional total (area demand). Per-substation truth does not exist here.',
  'Tohoku: DER penetration drives net to about zero. Hokkaido: mostly inter-tie transformers.'),
 ('tier.T3_proxy','Validation tier','T3 proxy (unvalidated)',
  'No per-substation truth. Estimates are shown for reference only.',
  'Includes Okinawa, where transformer flows are not published (only bundled transmission lines).'),
 ('mq.station','Measurement quality','Per-station measurement',
  'A published transformer flow attaches to this station as distribution supply.',
  'Has passed the physical-limit guard (truth above 1.2x operating capacity indicates a mis-match).'),
 ('mq.tie','Measurement quality','Inter-tie transformer',
  'An inter-system tie, evidenced by the equipment name. Not demand truth.',
  'Judged by name alone, never by accuracy.'),
 ('mq.partial','Measurement quality','Partial truth',
  'The truth covers only part of the station, or a different caliber (per-substation references in Tohoku and Hokkaido).',
  'Separated out of the APE statistics by the pt flag.'),
 ('mq.proxy','Measurement quality','Bundled proxy',
  'Okinawa: only bundled line flows are published, which is a different caliber from demand.',
  'No accuracy (APE) is computed or displayed.'),
 ('flag.pt','Flag','Partial-truth flag',
  'Load factor (truth / capacity) below 0.05, or truth below 1 MW with an estimate-to-truth ratio above 5.',
  'A defect in the validation data, not an error in the estimate.'),
 ('flag.bk','Flag','Bank caliber proration',
  'At a multi-bank station the published flow covers only some banks, so the estimate is prorated k/n to compare like with like.',
  'Chubu: k-hat estimated as an integer. Chugoku: winding capacity evidenced. Not applied to the LOO regions (Kyushu, Kansai), where the estimate already carries the truth caliber.'),
 ('flag.qt','Flag','Quantization floor',
  'In regions that publish flows in 1 MW steps (detected by an integer rate at or above 90%), a truth mean below 2 MW makes APE dominated by rounding noise and meaningless.',
  'Separated from the clean statistics as pt is. Not applied to regions publishing at 0.1 MW granularity, such as Kansai.'),
 ('flag.dm','Flag','Generation-contaminated truth',
  'A negative rate of 20% or more in the truth: a net series carrying hydro or PV backfeed inside the bundle, not demand truth.',
  'Identified as class D in the July 2026 dissection (Takihara 95%, Okuryoke 23% and others). Separated from the clean statistics.'),
 ('metric.dist_capture','Metric','Distribution capture %',
  'Sigma over substations (estimated net, coalesced across all stations) divided by distribution demand (EGC high plus low voltage).',
  'Ideal is roughly 100-105% including distribution losses. The consistency tab, the caliber table and canonical share one definition, held by contract.'),
 ('metric.total_capture','Metric','Total capture %',
  'Sigma over substations divided by METI total demand, a denominator that includes extra-high-voltage direct supply to large customers.',
  'The remainder is large-customer and EHV direct supply. Above 100% signals transit being double counted.'),
 ('metric.ape','Metric','APE (vs measured)',
  'Absolute difference between the estimated mean and the truth mean, divided by the truth mean (representative week, level error).',
  'Computed after bank caliber proration (bk). Waveform quality is reported separately as r and CV-RMSE.'),
 ('metric.cv','Metric','CV-RMSE',
  'RMSE over the 168 hours of the week, divided by the truth mean.',
  'A combined shape-and-level error.'),
 ('metric.r','Metric','Waveform correlation r',
  'Pearson correlation over the 168 hours of the week: shape only, independent of level.',
  NULL),
 ('metric.lf','Metric','Regional load factor LF',
  'Distribution demand divided by the sum of operating capacity (after crosswalk), in the range 0.31-0.59.',
  'The basis of the level estimate (level = operating capacity x LF), and the basis of the bank caliber proration k-hat used in validation.'),
 ('metric.uband','Metric','Evidence band on level',
  'A multiplier band taken from the 25th-75th percentile of log10(estimate / truth) over clean T1 stations, applied to the estimated mean. Computed per region and correction path; with fewer than five stations it falls back from region to national.',
  'An observed distribution, not an invention. Stations with negative (reverse) flow are excluded. No LOO is used.'),
 ('hc.def','PV hosting capacity','PV hosting capacity',
  'How many more MW of new PV each substation can accept. HC = max(0, (operating capacity x PF x k_reverse + ml) x calib), with PF = 1.0 (MVA approximated as MW), k_reverse = 0.90 (allowable reverse thermal loading) and ml the minimum net load between 09:00 and 15:00 read off the demand profile (negative means the station already exports, so existing PV is folded in).',
  'A screening indicator, not a power-flow study: it says nothing about voltage rise or feeder flows.'),
 ('hc.calib','PV hosting capacity','Calibration factor calib = 0.27',
  'Pure thermal headroom ignores upstream constraints, existing connections and curtailment, and so overstates capacity by roughly 3.7x. Comparing against Kyushu, the one region that publishes official connectable capacity, gives a median of 0.27 (official divided by thermal), which sets the level everywhere.',
  'The level is calibrated but the rank correlation is only r = 0.37, which is coarse. Where an official published figure exists, trust it first.'),
 ('hc.tiers','PV hosting capacity','Computation tier (published / thermal_screen / loadproxy)',
  'published: the utility''s official connectable capacity (best; Kyushu). thermal_screen: thermal screening from operating capacity, calibrated. loadproxy: where operating capacity is not published, peak load stands in for capacity (weakest).',
  'The tier is stated in the popup and on the method tab. An exact figure would require low-voltage network data that is not public.'),
 ('ladder.1','Estimation method','Measured, KCL closes (z1)',
  'Kirchhoff closes on the public transmission lines, so the in-minus-out residual is this substation''s measured net flow. Both level and waveform come from measurement: the most direct tier.',
  'TEPCO measures 6.6 kV completely, giving bank-level resolution. Other regions reach only as far as the public lines close.'),
 ('ladder.2','Estimation method','Measured shape, transit-corrected (z1s)',
  'The time series is measured but carries transit flow. The diurnal shape is taken from the measured residual; only the level is anchored to operating capacity x load factor.',
  'Waveform measured, level modelled. The transit share is corrected out to leave this substation''s own load.'),
 ('ladder.3','Estimation method','Model estimate, capacity x transferred shape (z2)',
  'No measurement nearby. The diurnal shape is transferred by KNN (k = 5 in covariate space) from measured donor stations, and the level is estimated as operating capacity x structural load factor.',
  'Both shape and level are modelled. The most uncertain of the three tiers.'),
 ('ladder.4','Estimation method','Not estimated (shown for reference)',
  'This substation cannot be separated out of the published flows, so it is out of scope for estimation and masked on the map.',
  'Displayed only for reference, for example while coordinates are being completed.'),
 ('module.pv','Module','PV estimation module',
  'Existing PV output and a 24-hour profile per substation, derived from totalgen. In the PV and gross-demand views, marker colour and size carry the PV volume and the badge shows the PV sum and penetration.',
  'Validated at area level (sum against OCCTO actuals, T2). Station-level PV truth is not public. Running in all 10 areas since July 2026.'),
 ('module.gross','Module','Gross composition module',
  'Composed through the identity gross = net + PV. In the PV and gross-demand view, the gross colouring layer maps size to gross and colour to the PV share (grey to green); the duck curve shows the split on the customer side.',
  'The identity is composed at display time, so it holds by construction. Once M2 is separated out it will be asserted mechanically in the database layer.')
) AS v(key, grp_en, name_en, definition_en, caveat_en)
WHERE m.key = v.key;

-- A term with no English stops the migration loudly: a visible gap is better than a silent fall back to Japanese.
DO $$
DECLARE n int;
BEGIN
  SELECT count(*) INTO n FROM canonical.metric_catalog WHERE name_en IS NULL;
  IF n > 0 THEN
    RAISE EXCEPTION '% terms have no English: add them to this migration''s VALUES.', n;
  END IF;
  RAISE NOTICE 'metric catalogue: English loaded for % terms.', (SELECT count(*) FROM canonical.metric_catalog);
END $$;
