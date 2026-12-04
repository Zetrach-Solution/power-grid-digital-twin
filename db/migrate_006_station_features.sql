-- migrate_006: canonical.station_features, the per-station derived features materialised (2026-07-20)
--
-- Purpose (modernisation review P3-10): the HC engine, the decision products (DP1 connection feasibility, DP3 equipment renewal)
--   and the explorer all need the same derived quantities (annual peak, seasonal peaks, daytime minimum load, load factor,
--   reverse flow), and each scanned 55 million rows on every run. One materialised table gives
--   (1) no duplicated computation, (2) the layer rule "the decision layer reads L2/L3 only" held by construction,
--   (3) comparison across fiscal years.
--
-- Design:
--   - grain = (node_id, fiscal_year, product); product keeps the blind estimate (v5) beside the reconciled one (v5R)
--     ★v5R is a consumption product and takes EGC/METI as inputs: never use it for a validation claim (see method_catalog)
--   - confidence metadata travels with the values (src tier, confidence): proposal B's four-part contract, at table level
--   - the upstream run_id is kept, so provenance is not cut
--   - rebuilt deterministically (build_station_features.py); never edited by hand

CREATE TABLE IF NOT EXISTS canonical.station_features (
  node_id            text        NOT NULL,   -- utility:master_station_id (the same form as canonical.node)
  utility            text        NOT NULL,
  station_key        text        NOT NULL,   -- the estimate layer's key (norm2)
  fiscal_year        int         NOT NULL,
  product            text        NOT NULL,   -- 'v5_blind' | 'v5r_reconciled'
  run_id             text        NOT NULL,
  -- level (net = demand as the substation sees it)
  mean_mw            double precision,
  peak_mw            double precision,
  peak_ts            timestamptz,
  min_mw             double precision,
  load_factor        double precision,       -- mean/peak
  -- season (what capacity planning turns on)
  summer_peak_mw     double precision,       -- July to September
  winter_peak_mw     double precision,       -- December to February
  peak_month         int,
  -- input to PV headroom (the daytime minimum net load the HC engine needs)
  min_day_load_mw    double precision,       -- lowest net flow, 09:00-15:00
  -- gross / PV split
  gross_peak_mw      double precision,
  pv_mean_mw         double precision,
  pv_peak_mw         double precision,
  -- reverse flow (a measured proxy for PV surplus; input to DP2's curtailment risk)
  reverse_hours      int,                    -- hours with net < 0
  reverse_max_mw     double precision,       -- largest reverse flow (absolute value)
  -- confidence metadata (proposal B: return the confidence with the value)
  src                text,                   -- z1 (measured KCL) / z1s (measured shape) / z2 (model)
  confidence         text,                   -- high / med / low
  n_hours            int,
  computed_at        timestamptz DEFAULT now(),
  PRIMARY KEY (node_id, fiscal_year, product)
);

CREATE INDEX IF NOT EXISTS ix_station_features_utility ON canonical.station_features(utility, fiscal_year, product);
CREATE INDEX IF NOT EXISTS ix_station_features_key     ON canonical.station_features(utility, station_key);

-- cjk-ok-begin: data
COMMENT ON TABLE canonical.station_features IS
  '局別派生特徴量(年度×製品)。HC·決定プロダクト·explorerの共通入力。5,500万行の都度走査を廃し単一実体化。
   product: v5_blind=盲検版(検証claim可) / v5r_reconciled=調和版(EGC注入済·検証claim不可)。
   生成: analysis/decision/build_station_features.py (決定的·手編集禁止)。';
COMMENT ON COLUMN canonical.station_features.min_day_load_mw IS 'PV接続余地の律速: 9-15時の最小純負荷(逆潮開始点)';
COMMENT ON COLUMN canonical.station_features.confidence IS '提案B契約: high=z1実測KCL / med=z1s実測形状 / low=z2模型';
-- cjk-ok-end
