-- The unified engine's stage 2 (PV-aware) national distribution-substation estimate, FY2024 full year.
-- Design:
--   (1) a new table beside the legacy lab_data.estimated_demand (representative week, 168 h), which stays until its consumers move
--   (2) net, gross and PV on one row, so the four-part product can be queried as it is
--   (3) LIST(utility) partitions: one area is rebuilt or dropped in O(1) (54 million rows nationally)
--   (4) real, for space over 54M rows (an estimate has three significant digits; numeric would be waste)
--   (5) provenance normalised through run_id to lab_data.estimation_run (git_commit, params, created_at, metrics)

CREATE TABLE IF NOT EXISTS lab_data.estimated_demand_fy2024 (
  run_id          text NOT NULL,
  utility         text NOT NULL,
  station_id      text NOT NULL,   -- norm2 key (from canonical.haihen_roster.name)
  ts              timestamp NOT NULL,
  demand_net_mw   real,            -- the substation's net flow (sending end); the same basis as the truth and EGC
  demand_gross_mw real,            -- gross consumption = net + PV below the substation
  pv_mw           real,            -- PV generation below the substation (pv1 x curtailment x visible share)
  src             text NOT NULL,   -- 'z1' = measured KCL residual used / 'z2' = prior (capacity x LF x sector curves)
  PRIMARY KEY (utility, station_id, ts)
) PARTITION BY LIST (utility);

CREATE TABLE IF NOT EXISTS lab_data.estimated_demand_fy2024_tepco    PARTITION OF lab_data.estimated_demand_fy2024 FOR VALUES IN ('TEPCO');
CREATE TABLE IF NOT EXISTS lab_data.estimated_demand_fy2024_kansai   PARTITION OF lab_data.estimated_demand_fy2024 FOR VALUES IN ('KANSAI');
CREATE TABLE IF NOT EXISTS lab_data.estimated_demand_fy2024_chubu    PARTITION OF lab_data.estimated_demand_fy2024 FOR VALUES IN ('CHUBU');
CREATE TABLE IF NOT EXISTS lab_data.estimated_demand_fy2024_tohoku   PARTITION OF lab_data.estimated_demand_fy2024 FOR VALUES IN ('TOHOKU');
CREATE TABLE IF NOT EXISTS lab_data.estimated_demand_fy2024_kyushu   PARTITION OF lab_data.estimated_demand_fy2024 FOR VALUES IN ('KYUSHU');
CREATE TABLE IF NOT EXISTS lab_data.estimated_demand_fy2024_chugoku  PARTITION OF lab_data.estimated_demand_fy2024 FOR VALUES IN ('CHUGOKU');
CREATE TABLE IF NOT EXISTS lab_data.estimated_demand_fy2024_hokkaido PARTITION OF lab_data.estimated_demand_fy2024 FOR VALUES IN ('HOKKAIDO');
CREATE TABLE IF NOT EXISTS lab_data.estimated_demand_fy2024_hokuriku PARTITION OF lab_data.estimated_demand_fy2024 FOR VALUES IN ('HOKURIKU');
CREATE TABLE IF NOT EXISTS lab_data.estimated_demand_fy2024_shikoku  PARTITION OF lab_data.estimated_demand_fy2024 FOR VALUES IN ('SHIKOKU');
CREATE TABLE IF NOT EXISTS lab_data.estimated_demand_fy2024_okinawa  PARTITION OF lab_data.estimated_demand_fy2024 FOR VALUES IN ('OKINAWA');

CREATE INDEX IF NOT EXISTS idx_ed_fy2024_ts  ON lab_data.estimated_demand_fy2024 (ts);
CREATE INDEX IF NOT EXISTS idx_ed_fy2024_src ON lab_data.estimated_demand_fy2024 (utility, src);

-- cjk-ok-begin: data
COMMENT ON TABLE lab_data.estimated_demand_fy2024 IS
'統一エンジンStage2(PV-aware) 全国配変推計 FY2024通年8760h。net/gross/PVの三分解。
 情報防火壁: EGC/METI/OCCTO/LT真値は推計に不使用(検証専用)。
 生成: analysis/unified/persist_stage2_fy2024.py (定義の正本=analysis/unified/stage2_engine.py)。
 provenance は run_id → lab_data.estimation_run を参照。';
COMMENT ON COLUMN lab_data.estimated_demand_fy2024.demand_net_mw   IS '配変net潮流(送電端·MW)。真値(validation.*)およびEGC(高+低)と同一口径。';
COMMENT ON COLUMN lab_data.estimated_demand_fy2024.demand_gross_mw IS 'gross消費(MW)= net + 配変下流PV。PV分離前の需要。';
COMMENT ON COLUMN lab_data.estimated_demand_fy2024.pv_mw           IS '配変下流PV発生(MW)= 局PV容量 × 区域PV発生率(pv1−出力制御)×可見率。';
COMMENT ON COLUMN lab_data.estimated_demand_fy2024.src             IS 'z1=可観測KCL残差を採用(門0.6-1.4) / z2=prior(純化容量×構造LF×部門曲線)。';
-- cjk-ok-end
