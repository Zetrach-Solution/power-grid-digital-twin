-- migrate_005: rescue TEPCO FY2023 and prepare to retire the old utility_flow (2026-07-20)
--
-- Background (audit of 2026-07-20):
--   public_data.utility_flow (13 GB, no partitions, no provenance) is the previous generation's table, FY2023, 2024 and 2025 mixed.
--   ingest_flow_measured_fy2024.py declares itself the successor of the old utility_flow: the change of generation is by design.
--   FY2024 is complete in flow_measured for all 10 areas, 8,760 h, fill rate 100.0% (so nothing keeps the old table).
--   ★The exception: TEPCO FY2023 alone is complete (1,251 devices x 8,784 h, fill rate 100.0%), and TEPCO now publishes FY2024
--     only, so it cannot be fetched again. That part is rescued into flow_measured; the rest is dropped (project lead's ruling, 2026-07-20).
--
-- Cold archive (the insurance before an irreversible step, taken first):
--   data/archive/utility_flow/tepco_fy2023_utility_flow.csv.gz
--   10,988,784 rows / 38,366,705 bytes / sha256 61baa540fa191ac6fac1175c4248bd6a8d41061f63cdb3a75de0078ce11e5d1a
--
-- ★The firewall (no LT truth in the estimate) applied: channels are classed conservatively, by the meaning in canonical.channel_map.
--   KT   = main transformer (bank) ... the substation's demand itself; matched 117 roster stations -> is_lt_truth=TRUE
--   LL6  = 6 kV distribution line ... below the substation (the demand side). Some share a name with a 66 kV line, so the
--                              meaning is ambiguous: **on the safe side**, is_lt_truth=TRUE (over-masking costs nothing; a leak is fatal)
--   KL66 = 66 kV line            ... the upstream system, the same standing as FY2024's line columns -> is_lt_truth=FALSE
--   An estimate for FY2023 in future must check this classing again rather than inherit it (scope keeps the source channel).
--
-- Provenance, stated honestly: the old table has no source_file or sha256, so publication_tag says the source file is lost.

INSERT INTO public_data.flow_measured
  (utility, fiscal_year, equipment_type, equipment_id, ts, flow_mw,
   equipment_no, equipment_name, voltage_kv, voltage_kv_sec, flow_positive_dir,
   scope, source_file, publication_tag, source_sha256, load_batch_id, ingested_at, is_lt_truth)
SELECT
  'TEPCO', 2023,
  CASE WHEN channel = 'KT' THEN 'transformer' ELSE 'line' END,
  equipment_id, ts, flow_mw,
  NULL, equipment_id,
  CASE channel WHEN 'KL66' THEN 66 WHEN 'LL6' THEN 6 ELSE NULL END,
  NULL, NULL,
  channel,                                   -- the source channel, kept for checking its meaning again
  'utility_flow(legacy·原本ファイル喪失)', -- cjk-ok: data
  'FY2023·旧utility_flowから救出·東電公式は現在FY2024のみ公開のため再取得不可·冷凍アーカイブ有', -- cjk-ok: data
  '61baa540fa19',                            -- the first 12 hex digits of the archive file's sha256
  45,                                        -- load_batch_id (bigint; the next after the highest, 44; stands for migrate_005)
  now(),
  (channel IN ('KT','LL6'))                  -- ★conservative masking
FROM public_data.utility_flow
WHERE utility = 'TEPCO';

-- cjk-ok-begin: data
COMMENT ON TABLE public_data.flow_measured IS
  '潮流実績(生層·保真)。FY2024=全10区域·充填率100%(公式CSV由来·manifest完備)。
   FY2023=TEPCOのみ(migrate_005で旧utility_flowから救出·原本喪失·再取得不可·冷凍アーカイブ有)。
   migrate_004: 九州local00のFY2024 1-2月年ラベル誤記はview層で補正(生層は保真)。';
-- cjk-ok-end
