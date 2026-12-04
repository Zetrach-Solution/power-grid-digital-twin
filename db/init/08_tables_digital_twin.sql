-- ===========================================================================
-- 08_tables_digital_twin.sql: the digital twin serving tier (v0 baseline)
--
-- The tier the front end (map UI / API) reads directly.
-- Built from views as a rule, derived from the originals (lab_data and others).
-- When an aggregate gets heavy, it becomes a materialized view or a physical table.
-- ===========================================================================

-- ---------------------------------------------------------------------------
-- Latest-state view: the estimated demand of the latest published run, joined to substation positions
--   For the DT front end to show each substation's latest estimated demand on the map.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW digital_twin.v_latest_demand AS
WITH latest_run AS (
  -- pick the latest published run for each utility
  SELECT DISTINCT ON (utility) run_id, utility, method, period_start, period_end
  FROM lab_data.estimation_run
  WHERE is_published = TRUE
  ORDER BY utility, created_at DESC
)
SELECT
  s.utility,
  s.station_id,
  s.station_name,
  s.voltage_kv,
  s.opcap_mva,
  s.lat,
  s.lon,
  s.geom,
  lr.run_id,
  lr.method,
  d.ts,
  d.demand_kwh
FROM latest_run lr
JOIN lab_data.estimated_demand d
  ON d.run_id = lr.run_id AND d.utility = lr.utility AND d.is_published = TRUE
JOIN lab_data.substation_master s
  ON s.utility = d.utility AND s.station_id = d.station_id;

COMMENT ON VIEW digital_twin.v_latest_demand IS
  'DT配信用: 各utilityの最新公開ランの推計需要を変電所位置に結合。地図UIの主データ源。'; -- cjk-ok: data

-- ---------------------------------------------------------------------------
-- Equipment summary view: capacity and connection count per substation (from the topology)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW digital_twin.v_station_summary AS
SELECT
  s.utility,
  s.station_id,
  s.station_name,
  s.voltage_kv,
  s.opcap_mva,
  s.geom,
  COUNT(t.id) AS downstream_edges
FROM lab_data.substation_master s
LEFT JOIN lab_data.grid_topology t
  ON t.utility = s.utility AND t.from_node = s.station_id
WHERE s.is_active = TRUE
GROUP BY s.utility, s.station_id, s.station_name, s.voltage_kv, s.opcap_mva, s.geom;

COMMENT ON VIEW digital_twin.v_station_summary IS
  'DT配信用: 稼働中変電所の容量+下流接続数サマリ。'; -- cjk-ok: data

\echo 'digital_twin views created'
