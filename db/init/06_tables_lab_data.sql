-- ===========================================================================
-- 06_tables_lab_data.sql: base tables of the research tier (v0 baseline)
--
-- Data the project produced and curated. Researchers write; students read only published rows (RLS).
-- ===========================================================================

-- ---------------------------------------------------------------------------
-- Substation and distribution-substation register (one schema for TEPCO and Kyushu)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS lab_data.substation_master (
  utility       TEXT NOT NULL,           -- 'TEPCO' | 'KYUSHU'
  station_id    TEXT NOT NULL,           -- substation or distribution-substation id
  station_name  TEXT,                    -- name
  voltage_kv    INT,                     -- voltage class (66 / 154 / 220, ...)
  opcap_mva     NUMERIC,                 -- operating capacity (MVA), as the utility files it; not the equipment capacity
  station_type  TEXT,                    -- 'haihen' | 'substation' | 'backbone', ...
  lat           DOUBLE PRECISION,        -- latitude (WGS84)
  lon           DOUBLE PRECISION,        -- longitude (WGS84)
  geom          geometry(Point, 4326),   -- position (PostGIS)
  crs_source    INT,                     -- projected CRS of the source data (TEPCO = 6677, Kyushu = 6670)
  is_active     BOOLEAN NOT NULL DEFAULT TRUE,
  source        TEXT,                    -- source (supplied by the utility / parsed from KML, ...)
  updated_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (utility, station_id)
);
CREATE INDEX IF NOT EXISTS idx_substation_geom ON lab_data.substation_master USING GIST (geom);
CREATE INDEX IF NOT EXISTS idx_substation_util ON lab_data.substation_master (utility, voltage_kv);
COMMENT ON TABLE lab_data.substation_master IS '変電所/配変マスタ。座標・設備容量・電圧階級。東電/九電共通スキーマ。'; -- cjk-ok: data

-- ---------------------------------------------------------------------------
-- Estimation run register (the key to reproducibility: when, who, which method and parameters)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS lab_data.estimation_run (
  run_id        TEXT PRIMARY KEY,        -- unique run id (e.g. kyushu_ipf_20260601)
  utility       TEXT NOT NULL,
  method        TEXT NOT NULL,           -- '3D_IPF' | 'residual' | 'bottom_up', ...
  period_start  DATE,                    -- start of the period (e.g. 2023-04-01)
  period_end    DATE,                    -- end of the period (e.g. 2024-03-31)
  params        JSONB,                   -- every parameter needed to reproduce the run (the config)
  git_commit    TEXT,                    -- commit hash of the analysis code (reproducibility)
  created_by    TEXT,                    -- who ran it
  created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
  is_published  BOOLEAN NOT NULL DEFAULT FALSE,  -- published to students (drives RLS)
  notes         TEXT
);
COMMENT ON TABLE lab_data.estimation_run IS '推計ランの登録簿。手法・期間・パラメータ・コミットを記録し再現性を担保。'; -- cjk-ok: data

-- ---------------------------------------------------------------------------
-- Estimated demand (time series; the first candidate for a TimescaleDB hypertable)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS lab_data.estimated_demand (
  run_id        TEXT NOT NULL REFERENCES lab_data.estimation_run(run_id) ON DELETE CASCADE,
  utility       TEXT NOT NULL,
  station_id    TEXT NOT NULL,
  ts            TIMESTAMPTZ NOT NULL,    -- time (JST, usually hourly)
  demand_kwh    NUMERIC,                 -- estimated energy demand (kWh)
  is_published  BOOLEAN NOT NULL DEFAULT FALSE,  -- for RLS (kept consistent with the run)
  PRIMARY KEY (run_id, utility, station_id, ts)
);
CREATE INDEX IF NOT EXISTS idx_estdem_station_ts ON lab_data.estimated_demand (utility, station_id, ts);
CREATE INDEX IF NOT EXISTS idx_estdem_published  ON lab_data.estimated_demand (is_published);
COMMENT ON TABLE lab_data.estimated_demand IS 'IPF等による配変別推計需要。時系列。run_idで版管理。規模次第でhypertable化。'; -- cjk-ok: data

-- ---------------------------------------------------------------------------
-- Grid topology (the digital twin's connections)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS lab_data.grid_topology (
  id            BIGSERIAL PRIMARY KEY,
  utility       TEXT NOT NULL,
  from_node     TEXT NOT NULL,           -- upstream equipment id
  to_node       TEXT NOT NULL,           -- downstream equipment id
  voltage_kv    INT,
  edge_type     TEXT,                    -- 'line' | 'transformer', ...
  geom          geometry(LineString, 4326),
  notes         TEXT
);
CREATE INDEX IF NOT EXISTS idx_topo_geom ON lab_data.grid_topology USING GIST (geom);
CREATE INDEX IF NOT EXISTS idx_topo_nodes ON lab_data.grid_topology (utility, from_node, to_node);
COMMENT ON TABLE lab_data.grid_topology IS '送配電トポロジー（上位-下位の接続）。DTのネットワーク構造。'; -- cjk-ok: data

-- ---------------------------------------------------------------------------
-- Data dictionary entries
-- ---------------------------------------------------------------------------
-- cjk-ok-begin: data
INSERT INTO metadata.table_catalog (schema_name, table_name, description, source, sensitivity, update_freq, owner) VALUES
  ('lab_data','substation_master','変電所/配変マスタ','電力会社提供+KML','lab','随時','PI'),
  ('lab_data','estimation_run','推計ラン登録簿','ラボ推計','lab','ラン毎','PI'),
  ('lab_data','estimated_demand','配変別推計需要(時系列)','ラボ推計(IPF等)','lab','ラン毎','PI'),
  ('lab_data','grid_topology','送配電トポロジー','KML/設備情報','lab','随時','PI')
ON CONFLICT (schema_name, table_name) DO NOTHING;

INSERT INTO metadata.column_catalog (schema_name, table_name, column_name, description, unit, notes) VALUES
  ('lab_data','substation_master','opcap_mva','operating capacity, as the utility files it (not the equipment capacity)','MVA','The large-customer exclusion threshold is 80 MW and above'),
  ('lab_data','substation_master','crs_source','元データ投影CRS',NULL,'東電=6677(Zone9), 九電=6670(Zone2)'),
  ('lab_data','substation_master','geom','位置(点)',NULL,'EPSG:4326。投影はST_Transformで都度'),
  ('lab_data','estimated_demand','demand_kwh','推計需要電力量','kWh','run_idごとに異なる版'),
  ('lab_data','estimated_demand','is_published','学生公開フラグ',NULL,'RLSで学生はtrueのみ閲覧'),
  ('lab_data','estimation_run','params','再現用パラメータ',NULL,'JSONB。config_*.R相当')
ON CONFLICT (schema_name, table_name, column_name) DO NOTHING;
-- cjk-ok-end

\echo 'lab_data tables created'
