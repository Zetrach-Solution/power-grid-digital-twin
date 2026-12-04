-- migrate_000: the migration ledger (2026-07-20, introduced after the fact)
--
-- Problem (modernisation review P2-6): db/migrate_001 to 008 exist as files, but nothing records which of them have been
--   applied, so nothing guarantees that a new environment reaches the same state: a gap in reproducibility.
-- Fix: a ledger of applied migrations, with the existing ones registered after the fact. From now on every migration
--   is applied through apply_migrations.py.
--
-- Numbered 000 because the ledger itself is needed first. Idempotent: a version already recorded is skipped.

CREATE TABLE IF NOT EXISTS metadata.schema_migrations (
  version      text        PRIMARY KEY,        -- the migrate_XXX part of the file name
  filename     text        NOT NULL,
  sha256       text,                           -- the file's content when applied (detects tampering and later edits)
  applied_at   timestamptz NOT NULL DEFAULT now(),
  applied_by   text        DEFAULT current_user,
  note         text
);

-- cjk-ok-begin: data
COMMENT ON TABLE metadata.schema_migrations IS
  'スキーマ変更の適用台帳。python scripts/apply_migrations.py で適用·記録する。
   sha256は適用時点の内容。既存ファイルを後から編集すると検出できる(再現性の担保)。';
-- cjk-ok-end

-- The existing migrations, registered after the fact (applied as they were then; no sha256 is recorded for them)
-- cjk-ok-begin: data
INSERT INTO metadata.schema_migrations(version, filename, note) VALUES
  ('001','migrate_001_tepco_etl.sql','TEPCO ETL基盤(遡及登録)'),
  ('002','migrate_002_flow_measured.sql','潮流実績の正準表·パーティション(遡及登録)'),
  ('003','migrate_003_estimated_demand_fy2024.sql','FY2024推計表(遡及登録·migrate_008で年度非依存化)'),
  ('004','migrate_004_kyushu_datefix.sql','九州の年ラベル誤記をview層で補正(遡及登録)'),
  ('005','migrate_005_tepco_fy2023_rescue.sql','TEPCO FY2023救出+旧utility_flow廃止(遡及登録)'),
  ('006','migrate_006_station_features.sql','局別派生特徴量の実体化=決定層の土台(遡及登録)'),
  ('008','migrate_008_year_agnostic_demand.sql','推計表の年度非依存化+timestamptz統一(遡及登録)')
ON CONFLICT (version) DO NOTHING;
-- cjk-ok-end
