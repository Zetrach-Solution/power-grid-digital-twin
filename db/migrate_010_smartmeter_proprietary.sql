-- migrate_010: register the smart-meter standard statistics (per mesh) in proprietary
--
-- Rules (GOVERNANCE.md §4 / DECISIONS D-01):
--   - ★No bulk: gold/energy_30min (11.4 billion rows) is not materialised in Postgres (500 GB to 1 TB as a row store,
--     scans 10-100x slower: unfit for the engine). The catalogue points at the parquet files (storage='parquet@D:/smartmeter/...').
--   - Only the small assets of a size to join become tables (mesh register, prefecture 30-minute, mesh monthly, meter attributes);
--     they join with canonical.
--   - Confidential: sensitivity='proprietary', not visible to students (as the existing utility_flow and large_customer).
--   - ★Firewall: the estimate itself (the path that builds lab_data.estimated_demand) never reads proprietary.sm_*;
--     contract C12 of check_contracts.py holds this by machine.
--
-- Loading the data and filling the catalogue rows: D:\smartmeter\src\register_to_lab_db.py (generated from manifest.json, the
-- single source of truth). This file is the structure (DDL) only, and idempotent.

BEGIN;

-- ============ 1) the in-database manifest: what there is, how it was made, how to use it ============
CREATE TABLE IF NOT EXISTS proprietary.sm_catalog (
  dataset            text PRIMARY KEY,
  layer              text NOT NULL,              -- bronze/silver/gold/rollup/mart
  grain              text,
  unit               text,
  lineage            text,                       -- bronze -> silver -> gold, in brief
  provenance_script  text,                       -- the script that made it
  as_of              date,
  storage            text,                       -- 'postgres:proprietary.sm_x' | 'parquet@D:/smartmeter/...'
  row_count          bigint,
  authoritative      boolean NOT NULL DEFAULT true,
  nda                boolean NOT NULL DEFAULT true,
  caveats            text,
  usage_hint         text,
  doc_path           text,
  updated_at         timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE proprietary.sm_catalog IS
 'スマメ標準統計のDB内マニフェスト(manifest.jsonのSQL版)。機密NDA。まずこの表をSELECTして所在·来歴·使い方·注意を把握すること。バルク(gold/energy_30min 114億行)はPostgres外のparquet実体を指す。'; -- cjk-ok: data

-- ============ 2) caveats and canonical definitions, readable from SQL ============
CREATE TABLE IF NOT EXISTS proprietary.sm_readme (
  topic     text NOT NULL,
  seq       int  NOT NULL,
  note      text NOT NULL,
  PRIMARY KEY (topic, seq)
);
COMMENT ON TABLE proprietary.sm_readme IS
 'スマメデータの罠·正典定義·firewall則。誤集計防止のため必ず一読すること(SELECT * FROM proprietary.sm_readme ORDER BY topic,seq)。'; -- cjk-ok: data

-- ============ 3) the tables of a size to join (small; join with canonical) ============
CREATE TABLE IF NOT EXISTS proprietary.sm_mesh_registry (
  mesh_code        text PRIMARY KEY,
  level            text,          -- 500m/1km/5km/10km
  lat_c            double precision,
  lon_c            double precision,
  lat_sw           double precision,
  lon_sw           double precision,
  dlat             double precision,
  dlon             double precision,
  mesh_1km_parent  text,
  mesh_5km_parent  text,
  mesh_10km_parent text,
  city_code        text,
  appears_in_prefs text,          -- the prefectures a mesh spans (a JSON array as text)
  n_prefs          int,
  owner_pref       text           -- ★the key that makes a mesh count once in a sum (meshes are not clipped at prefecture borders)
);
COMMENT ON TABLE proprietary.sm_mesh_registry IS
 'メッシュ台帳(機密NDA)。緯度経度はJIS X0410から決定的算出。★owner_pref=県跨り重複(低圧エネルギーの60%)を一意化するキー。city_codeでcanonicalと結合可。来歴: silver/_meta/mesh_registry.parquet (build_registry.py)'; -- cjk-ok: data

CREATE TABLE IF NOT EXISTS proprietary.sm_pref_30min (
  pref       text        NOT NULL,
  v          text        NOT NULL,   -- 1 = low voltage / 2 = high voltage / 3 = extra-high voltage
  dir        text        NOT NULL,   -- fwd = consumption / rev = reverse flow
  ts         timestamp   NOT NULL,   -- JST
  energy_kwh double precision,
  meter_n    bigint,
  n_mesh     int,
  n_masked   int,
  PRIMARY KEY (pref, v, dir, ts)
);
COMMENT ON TABLE proprietary.sm_pref_30min IS
 '県×電圧×方向の30分集計(機密NDA·rollup=決定的集約キャッシュ·正典ではない)。★需要比較は dir=fwd。net=fwd-rev は特高IPP注入の過剰控除で誤り。未計器cls9は本表に含まない(=合計軸のみ)。来歴: gold/rollup/pref_30min.parquet'; -- cjk-ok: data

CREATE TABLE IF NOT EXISTS proprietary.sm_mesh_month (
  mesh           text NOT NULL,
  v              text NOT NULL,
  ym             text NOT NULL,
  fwd_kwh        double precision,
  rev_kwh        double precision,
  meter_n        bigint,
  pv_export_kwh  double precision,
  pv_capacity_kw double precision,
  pv_meter_n     bigint,
  PRIMARY KEY (mesh, v, ym)
);
COMMENT ON TABLE proprietary.sm_mesh_month IS
 'メッシュ×月の要約(機密NDA·rollup)。pv_*は太陽光再掲(輸出)分。★rev_kwhは全分類(非再掲)·pv_export_kwhは再掲=別概念(合算禁止)。来歴: gold/rollup/mesh_month.parquet'; -- cjk-ok: data

CREATE TABLE IF NOT EXISTS proprietary.sm_mesh_meter_attr (
  mesh        text NOT NULL,
  ym          text NOT NULL,
  n_meters    bigint,
  n_suspended bigint,
  n_house     bigint,
  n_apartment bigint,
  n_bld_other bigint,
  n_new10y    bigint,
  n_tenure10y bigint,
  PRIMARY KEY (mesh, ym)
);
COMMENT ON TABLE proprietary.sm_mesh_meter_attr IS
 'メッシュ×月の計器属性(機密NDA·rollup)。建物分類(戸建/集合/その他)·新設10年未満·託送継続10年未満は「再掲」=部分集合。空間配分の共変量に有用だが★公開推計の入力にしないこと(firewall)。来歴: gold/rollup/mesh_meter_attr.parquet'; -- cjk-ok: data

CREATE INDEX IF NOT EXISTS ix_sm_pref_30min_ts   ON proprietary.sm_pref_30min (ts);
CREATE INDEX IF NOT EXISTS ix_sm_mesh_month_ym   ON proprietary.sm_mesh_month (ym);
CREATE INDEX IF NOT EXISTS ix_sm_mesh_reg_city   ON proprietary.sm_mesh_registry (city_code);
CREATE INDEX IF NOT EXISTS ix_sm_mesh_reg_owner  ON proprietary.sm_mesh_registry (owner_pref);

COMMIT;
