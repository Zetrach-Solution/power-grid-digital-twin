-- migrate_008: a year-agnostic estimate table, and one timestamp type (2026-07-20)
--
-- Problems (modernisation review P3-9 / P1-1):
--   (1) the fiscal year is baked into the table name (`estimated_demand_fy2024`), so loading FY2025 would force a new table
--       and changes to every consumer (16 scripts and the explorer): a brake on extension.
--   (2) `ts` is a naive timestamp, unlike the timestamptz of the raw layer `flow_measured` and the canonical `canonical.demand`.
--       A join across layers casts implicitly and depends on the session's TimeZone (creating views failed twice today).
--
-- Fix: a new `lab_data.estimated_demand`, on the pattern flow_measured has proven:
--   LIST(utility), each utility sub-partitioned by RANGE(fiscal_year); ts is timestamptz.
--
-- ★Migration by expand-contract (parallel change): the old name stays as a **view**, so the 16 reading scripts and the
--   explorer keep working **unchanged**; only the one writer (persist) changes. Downtime and regression risk stay minimal.

CREATE TABLE IF NOT EXISTS lab_data.estimated_demand (
  run_id           text      NOT NULL,
  utility          text      NOT NULL,
  fiscal_year      int       NOT NULL,
  station_id       text      NOT NULL,
  ts               timestamptz NOT NULL,
  demand_net_mw    real,
  demand_gross_mw  real,
  pv_mw            real,
  src              text,
  PRIMARY KEY (utility, fiscal_year, station_id, ts)
) PARTITION BY LIST (utility);

DO $$
DECLARE u text; y int;
BEGIN
  FOREACH u IN ARRAY ARRAY['TEPCO','KANSAI','CHUBU','TOHOKU','KYUSHU','CHUGOKU','HOKKAIDO','HOKURIKU','SHIKOKU','OKINAWA']
  LOOP
    EXECUTE format('CREATE TABLE IF NOT EXISTS lab_data.estimated_demand_%s
                    PARTITION OF lab_data.estimated_demand FOR VALUES IN (%L)
                    PARTITION BY RANGE (fiscal_year)', lower(u), u);
    -- FY2023 to FY2026 made ahead (a later year is added the same way; no table is renamed)
    FOR y IN 2023..2026 LOOP
      EXECUTE format('CREATE TABLE IF NOT EXISTS lab_data.estimated_demand_%s_fy%s
                      PARTITION OF lab_data.estimated_demand_%s FOR VALUES FROM (%s) TO (%s)',
                     lower(u), y, lower(u), y, y+1);
    END LOOP;
  END LOOP;
END $$;

-- cjk-ok-begin: data
COMMENT ON TABLE lab_data.estimated_demand IS
  '配変需要推計(年度非依存)。LIST(utility)→RANGE(fiscal_year)の二層パーティション·ts=timestamptz(JST)。
   新年度は partition を足すだけで表名·消費側の改修が不要。旧名 estimated_demand_fy2024 は
   FY2024を返す後方互換ビュー(migrate_008)。';
COMMENT ON COLUMN lab_data.estimated_demand.src IS 'z1=実測KCL / z1s=実測形状 / z2=模型形状(信頼度の一次指標)';
-- cjk-ok-end
