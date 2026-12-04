-- migrate_002_flow_measured.sql  (2026-07-16)
-- The canonical table of the TSOs' power-flow actuals (published, measured, never altered). Design rules of the twin:
--   (1) one table per kind of quantity (flow, demand and weather apart); (2) year and place are dimension columns and partitions,
--   never separate tables; (3) the measured layer is append-only, nothing estimated, provenance per row; (4) load time, source
--   and publication are kept bitemporally.
-- Partitions: LIST(utility), then RANGE(fiscal_year). One fiscal year reloads atomically, and pruning is automatic.
BEGIN;

DROP TABLE IF EXISTS public_data.flow_measured CASCADE;
CREATE TABLE public_data.flow_measured (
  utility            text    NOT NULL,          -- place dimension (no table per place)
  fiscal_year        int     NOT NULL,          -- year dimension (no table per year)
  equipment_type     text    NOT NULL,          -- 'line' | 'transformer'
  equipment_id       text    NOT NULL,          -- unique key (scope#column position; stable within (utility, fy))
  ts                 timestamptz NOT NULL,      -- valid time (the hour the value refers to)
  flow_mw            numeric,                   -- ★the raw value as published (NULL = missing, shown as a dash; no interpolation, no estimate)
  -- attributes, as written in the source:
  equipment_no       text,                      -- line or substation number (source text)
  equipment_name     text,                      -- line or substation name (source text)
  voltage_kv         int,                       -- voltage / primary voltage
  voltage_kv_sec     int,                       -- secondary voltage (transformers only)
  flow_positive_dir  text,                      -- positive flow direction, from -> to (where the sign comes from)
  -- provenance (transaction time):
  scope              text,                      -- 'kikan00', 'local10', ... (the source file's system class)
  source_file        text    NOT NULL,          -- source file name
  publication_tag    text,                      -- publication ('2024_07', ...; tracks revisions)
  source_sha256      text,                      -- hash of the source file (fidelity check)
  load_batch_id      bigint,                    -- FK to metadata.raw_ingestion(ingestion_id)
  ingested_at        timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (utility, fiscal_year, equipment_id, ts)
) PARTITION BY LIST (utility);

COMMENT ON TABLE public_data.flow_measured IS
  'TSO潮流実績(公開・実測・不変・推算不含)。1行=1機器×1時刻の生値[MW]。地点=utility列/年度=fiscal_year列でパーティション(別テーブルにしない)。出所=各社系統情報公開の年度別「過去分」。provenance: source_file/publication_tag/source_sha256/load_batch_id/ingested_at。符号の意味はflow_positive_dir(from→to)。'; -- cjk-ok: data

-- DEFAULT partition for an undeclared utility (takes a future area safely)
CREATE TABLE public_data.flow_measured_other PARTITION OF public_data.flow_measured DEFAULT;

COMMIT;
