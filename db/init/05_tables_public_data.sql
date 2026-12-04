-- ===========================================================================
-- 05_tables_public_data.sql: base tables of the public tier (v0 baseline)
--
-- Sources: e-Stat / METI electric power statistics / OCCTO / National Land Numerical Information (N03)
-- All public data. Every member, students included, can read them.
-- The meaning of each column is also registered in metadata.column_catalog.
-- ===========================================================================

-- ---------------------------------------------------------------------------
-- Administrative boundaries (National Land Numerical Information N03)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public_data.admin_boundaries (
  city_code   TEXT PRIMARY KEY,          -- local government code (5 digits)
  pref_code   TEXT NOT NULL,             -- prefecture code (2 digits)
  pref_name   TEXT NOT NULL,             -- prefecture name
  city_name   TEXT,                      -- municipality name
  year        INT  NOT NULL DEFAULT 2024,-- data year (N03-20240101, ...)
  geom        geometry(MultiPolygon, 4326) -- boundary polygon (WGS84)
);
CREATE INDEX IF NOT EXISTS idx_admin_geom ON public_data.admin_boundaries USING GIST (geom);
CREATE INDEX IF NOT EXISTS idx_admin_pref ON public_data.admin_boundaries (pref_code);
COMMENT ON TABLE public_data.admin_boundaries IS 'N03 行政界。市区町村ポリゴン。投影は各プロジェクトでST_Transform。'; -- cjk-ok: data

-- ---------------------------------------------------------------------------
-- Population mesh (e-Stat population census, 500 m mesh)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public_data.mesh_population (
  mesh_code    TEXT NOT NULL,            -- standard area mesh code (500 m)
  census_year  INT  NOT NULL,            -- census year (e.g. 2020)
  population   INT,                       -- population (persons)
  households   INT,                       -- households
  geom         geometry(Polygon, 4326),   -- mesh extent (WGS84)
  PRIMARY KEY (mesh_code, census_year)
);
CREATE INDEX IF NOT EXISTS idx_meshpop_geom ON public_data.mesh_population USING GIST (geom);
COMMENT ON TABLE public_data.mesh_population IS 'e-Stat 500mメッシュ人口/世帯。2020国勢調査。要 e-Stat APPID で取得。'; -- cjk-ok: data

-- ---------------------------------------------------------------------------
-- Economic mesh (e-Stat economic census, 500 m mesh)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public_data.mesh_economic (
  mesh_code        TEXT NOT NULL,
  census_year      INT  NOT NULL,        -- e.g. 2016 (the 2016 economic census)
  n_establishments INT,                   -- establishments
  n_employees      INT,                   -- employees (persons)
  geom             geometry(Polygon, 4326),
  PRIMARY KEY (mesh_code, census_year)
);
CREATE INDEX IF NOT EXISTS idx_meshecon_geom ON public_data.mesh_economic USING GIST (geom);
COMMENT ON TABLE public_data.mesh_economic IS 'e-Stat 500mメッシュ経済センサス。2016(H28)。'; -- cjk-ok: data

-- ---------------------------------------------------------------------------
-- METI electric power statistics (table 6-1 demand by municipality / table 6-2 PV reverse flow)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public_data.meti_demand_stats (
  id              BIGSERIAL PRIMARY KEY,
  utility         TEXT NOT NULL,         -- utility (TEPCO / KYUSHU, ...)
  year_month      DATE NOT NULL,         -- month (as its first day)
  municipality_code TEXT,                -- municipality code
  municipality_name TEXT,
  demand_mwh      NUMERIC,               -- energy demand (MWh)
  pv_reverse_mwh  NUMERIC,               -- PV reverse flow (MWh, table 6-2)
  table_source    TEXT NOT NULL          -- '6-1' or '6-2'
                    CHECK (table_source IN ('6-1','6-2'))
);
CREATE INDEX IF NOT EXISTS idx_meti_util_ym ON public_data.meti_demand_stats (utility, year_month);
COMMENT ON TABLE public_data.meti_demand_stats IS 'METI電力調査統計 表6-1/6-2。市町村別の需要・PV逆潮流。月次。'; -- cjk-ok: data

-- ---------------------------------------------------------------------------
-- OCCTO area supply-and-demand record
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public_data.occto_supply_demand (
  area_code     INT  NOT NULL,           -- area code (Kyushu = 9, Tokyo = 3, ...)
  ts            TIMESTAMPTZ NOT NULL,    -- time (JST)
  demand_mw     NUMERIC,                 -- area demand (MW)
  pv_actual_mw  NUMERIC,                 -- PV generation record (MW)
  PRIMARY KEY (area_code, ts)
);
COMMENT ON TABLE public_data.occto_supply_demand IS 'OCCTOエリア需給実績。エリア単位の需要・PV実績。時系列。'; -- cjk-ok: data

-- ---------------------------------------------------------------------------
-- Data dictionary entries (an excerpt: only the columns most often looked up)
-- ---------------------------------------------------------------------------
-- cjk-ok-begin: data
INSERT INTO metadata.table_catalog (schema_name, table_name, description, source, sensitivity, update_freq, owner) VALUES
  ('public_data','admin_boundaries','N03市区町村行政界ポリゴン','国土数値情報 N03','public','年次','PI'),
  ('public_data','mesh_population','500mメッシュ人口/世帯','e-Stat 国勢調査','public','5年','PI'),
  ('public_data','mesh_economic','500mメッシュ経済センサス','e-Stat 経済センサス','public','5年','PI'),
  ('public_data','meti_demand_stats','市町村別需要・PV逆潮流','METI 電力調査統計 6-1/6-2','public','月次','PI'),
  ('public_data','occto_supply_demand','エリア需給実績','OCCTO','public','月次','PI')
ON CONFLICT (schema_name, table_name) DO NOTHING;

INSERT INTO metadata.column_catalog (schema_name, table_name, column_name, description, unit, notes) VALUES
  ('public_data','mesh_population','mesh_code','基準地域メッシュコード(500m)',NULL,'census_yearと複合主キー'),
  ('public_data','mesh_population','population','人口','人','2020国勢調査時点'),
  ('public_data','meti_demand_stats','demand_mwh','需要電力量','MWh','表6-1由来'),
  ('public_data','meti_demand_stats','pv_reverse_mwh','PV逆潮流量','MWh','表6-2由来'),
  ('public_data','occto_supply_demand','area_code','OCCTOエリアコード',NULL,'九州=9, 東京=3'),
  ('public_data','occto_supply_demand','demand_mw','エリア需要','MW',NULL)
ON CONFLICT (schema_name, table_name, column_name) DO NOTHING;
-- cjk-ok-end

\echo 'public_data tables created'
