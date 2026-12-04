-- =============================================================================
-- migrate_001_tepco_etl.sql
-- 2026-06-19  TEPCO distribution-substation LT estimation project: schema extension
-- =============================================================================

-- 1. lab_data.substation_master: the columns specific to distribution substations
ALTER TABLE lab_data.substation_master
  ADD COLUMN IF NOT EXISTS pref            TEXT,
  ADD COLUMN IF NOT EXISTS jp              TEXT,
  ADD COLUMN IF NOT EXISTS sub             TEXT,
  ADD COLUMN IF NOT EXISTS sub_norm        TEXT,
  ADD COLUMN IF NOT EXISTS motif           TEXT,
  ADD COLUMN IF NOT EXISTS sub_motif       TEXT,
  ADD COLUMN IF NOT EXISTS source_bus      TEXT,
  ADD COLUMN IF NOT EXISTS kt_col          TEXT,
  ADD COLUMN IF NOT EXISTS kl66_out_cols   TEXT,
  ADD COLUMN IF NOT EXISTS kl66_in_cols    TEXT,
  ADD COLUMN IF NOT EXISTS ll6_col         TEXT,
  ADD COLUMN IF NOT EXISTS n_on_bus        INT,
  ADD COLUMN IF NOT EXISTS n_on_feeder     INT,
  ADD COLUMN IF NOT EXISTS cap_kva         NUMERIC,
  ADD COLUMN IF NOT EXISTS lt_true_mw      DOUBLE PRECISION,
  ADD COLUMN IF NOT EXISTS lt_pred_v0_mw   DOUBLE PRECISION,
  ADD COLUMN IF NOT EXISTS lt_waveform_r   DOUBLE PRECISION;  -- Pearson r vs. v0 prediction (dimensionless)

CREATE INDEX IF NOT EXISTS idx_sub_motif   ON lab_data.substation_master (motif);
CREATE INDEX IF NOT EXISTS idx_sub_norm    ON lab_data.substation_master (sub_norm);

-- 2. lab_data.grid_topology: line attributes
ALTER TABLE lab_data.grid_topology
  ADD COLUMN IF NOT EXISTS line_name       TEXT,
  ADD COLUMN IF NOT EXISTS pref            TEXT,
  ADD COLUMN IF NOT EXISTS n_circuits      INT,
  ADD COLUMN IF NOT EXISTS cap_mva         DOUBLE PRECISION,
  ADD COLUMN IF NOT EXISTS constraint_type TEXT,
  ADD COLUMN IF NOT EXISTS yoso_mw         DOUBLE PRECISION,
  ADD COLUMN IF NOT EXISTS kuyo_mw         DOUBLE PRECISION,
  ADD COLUMN IF NOT EXISTS from_bus_norm   TEXT,
  ADD COLUMN IF NOT EXISTS to_bus_norm     TEXT,
  ADD COLUMN IF NOT EXISTS source_table    TEXT;

-- 3. public_data.utility_flow: TEPCO's published power flows
CREATE TABLE IF NOT EXISTS public_data.utility_flow (
  id           BIGSERIAL,
  utility      TEXT              NOT NULL,
  channel      TEXT              NOT NULL,
  equipment_id TEXT              NOT NULL,
  ts           TIMESTAMPTZ       NOT NULL,
  flow_mw      DOUBLE PRECISION
);
CREATE INDEX IF NOT EXISTS idx_uflow_equip_ts ON public_data.utility_flow (utility, channel, equipment_id, ts);
CREATE INDEX IF NOT EXISTS idx_uflow_ts_brin  ON public_data.utility_flow USING BRIN (ts);

-- cjk-ok-begin: data
COMMENT ON TABLE public_data.utility_flow IS
  'TEPCO公開潮流実績 (KT=154kV母線, KL66=66kV線路, LL6=6.6kVフィーダ, LT_measured=配変実測)。
   出所: TEPCO年報(公開)。単位: MW。周期: 1時間。';
-- cjk-ok-end

INSERT INTO metadata.table_catalog
  (schema_name, table_name, description, source, sensitivity, update_freq, owner)
VALUES
  ('public_data','utility_flow','TEPCO公開潮流実績 (KT/KL66/LL6/LT_measured)','TEPCO年報(公開)','public','年次','PI') -- cjk-ok: data
ON CONFLICT (schema_name, table_name) DO NOTHING;

INSERT INTO metadata.column_catalog
  (schema_name, table_name, column_name, description, unit, notes)
VALUES
  ('public_data','utility_flow','channel','データチャンネル',NULL,'KT=154kV母線 / KL66=66kV線路 / LL6=6.6kVフィーダ / LT_measured=配変実測'), -- cjk-ok: data
  ('public_data','utility_flow','equipment_id','設備識別子',NULL,'parquetの列名と1対1対応'), -- cjk-ok: data
  ('public_data','utility_flow','flow_mw','潮流実績','MW','NaN = 当該設備での計測なし') -- cjk-ok: data
ON CONFLICT (schema_name, table_name, column_name) DO NOTHING;
