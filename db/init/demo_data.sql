-- Sample data for a demonstration
-- Run: docker exec "$PGDT_DB" psql -U postgres -d lab_database -f /docker-entrypoint-initdb.d/demo_data.sql

-- (1) Sample substations (TEPCO and Kansai areas, fictitious data)
INSERT INTO lab_data.substation_master
  (utility, station_id, station_name, voltage_kv, opcap_mva, station_type, lat, lon, geom, is_active, source)
VALUES
  ('TEPCO','TK-001','Shin-Tokyo',     500, 3000, 'transmission', 35.6281, 139.7740, ST_SetSRID(ST_MakePoint(139.7740,35.6281),4326), true,  'demo'),
  ('TEPCO','TK-002','Shin-Toyosu',     66,  300, 'distribution',  35.6504, 139.7956, ST_SetSRID(ST_MakePoint(139.7956,35.6504),4326), true,  'demo'),
  ('TEPCO','TK-003','Setagaya',        66,  200, 'distribution',  35.6464, 139.6531, ST_SetSRID(ST_MakePoint(139.6531,35.6464),4326), true,  'demo'),
  ('TEPCO','TK-004','Tama',            66,  250, 'distribution',  35.6367, 139.4467, ST_SetSRID(ST_MakePoint(139.4467,35.6367),4326), true,  'demo'),
  ('KEPCO','OS-001','Shin-Osaka',     500, 2500, 'transmission',  34.7334, 135.4997, ST_SetSRID(ST_MakePoint(135.4997,34.7334),4326), true,  'demo'),
  ('KEPCO','OS-002','Naniwa',          66,  280, 'distribution',  34.6937, 135.5022, ST_SetSRID(ST_MakePoint(135.5022,34.6937),4326), true,  'demo'),
  ('TEPCO','TK-005','Chofu',           66,  180, 'distribution',  35.6516, 139.5431, ST_SetSRID(ST_MakePoint(139.5431,35.6516),4326), false, 'demo')
ON CONFLICT DO NOTHING;

-- (2) Estimation runs (one published and one not, to show RLS at work)
INSERT INTO lab_data.estimation_run
  (run_id, utility, method, period_start, period_end, params, git_commit, created_by, is_published, notes)
VALUES
  ('run-2023-demo', 'TEPCO', 'regression_v2',
   '2023-04-01', '2023-09-30',
   '{"features":["temperature","holiday","prev_year"],"model":"XGBoost"}'::jsonb,
   'abc1234', 'demo', true,
   'Published demo data: TEPCO demand estimate, first half of FY2023'),
  ('run-2024-wip',  'TEPCO', 'regression_v3',
   '2024-04-01', '2024-06-30',
   '{"features":["temperature","holiday","prev_year","EV_ratio"],"model":"LightGBM"}'::jsonb,
   'def5678', 'demo', false,
   'Work in progress (unpublished): not visible to student_ro')
ON CONFLICT DO NOTHING;

-- (3) Demand time series (one week of July 2023 x 4 substations, hourly)
INSERT INTO lab_data.estimated_demand (run_id, utility, station_id, ts, demand_kwh, is_published)
SELECT
  'run-2023-demo',
  'TEPCO',
  s.station_id,
  ts_val,
  ROUND((
    CASE s.station_id
      WHEN 'TK-001' THEN 280000
      WHEN 'TK-002' THEN  45000
      WHEN 'TK-003' THEN  32000
      WHEN 'TK-004' THEN  28000
    END
    * (0.70 + 0.30 * SIN((EXTRACT(HOUR FROM ts_val AT TIME ZONE 'Asia/Tokyo') - 6) / 18.0 * PI()))
    + RANDOM() * 1000
  )::numeric, 1),
  true
FROM
  (VALUES ('TK-001'),('TK-002'),('TK-003'),('TK-004')) AS s(station_id),
  generate_series(
    '2023-07-01 00:00:00+09'::timestamptz,
    '2023-07-07 23:00:00+09'::timestamptz,
    '1 hour'::interval
  ) AS ts_val
ON CONFLICT DO NOTHING;

-- (4) Data catalog (the metadata dictionary)
INSERT INTO metadata.table_catalog
  (schema_name, table_name, description, source, sensitivity, update_freq, owner)
VALUES
  ('lab_data','substation_master', 'Substation register (location, voltage, capacity)', 'the utilities'' published material', 'lab', 'as needed', 'pgdt'),
  ('lab_data','estimated_demand',  'Hourly demand estimates (kWh)', 'the PGDT estimation pipeline', 'lab', 'per run', 'pgdt'),
  ('lab_data','estimation_run',    'Estimation run metadata and parameters', 'the PGDT estimation pipeline', 'lab', 'per run', 'pgdt')
ON CONFLICT DO NOTHING;
