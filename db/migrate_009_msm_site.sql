-- migrate_009: the MSM weather site master, and the representative-day weather surfaces (2026-07-22)
-- Why: the cite-to-coordinate map of public_data.msm_weather (5.2 GB, FY2024 full year, 6,306 points) existed only in a CSV
--   outside the repository (zip_haihen.csv, TEPCO's 1,442 points, cp932) and in sites_national_ex_tepco_utf8.csv in an old
--   session's temporary folder (4,864 points nationally, at risk of loss). The coordinate master is rescued into the database
--   so the weather data describes itself.
-- Also a home for national_atlas's weather surfaces (4 representative days x 24 h x all 14,713 land grid points)
--   (until now a GRIB download from RISH on every run: reproducible only while the network was).

BEGIN;

-- (1) the cite coordinate master (msm_weather's master, in the manner of a foreign key)
CREATE TABLE IF NOT EXISTS public_data.msm_site (
  cite       integer PRIMARY KEY,
  lon        double precision NOT NULL,
  lat        double precision NOT NULL,
  site_name  text,
  area_code  smallint NOT NULL,   -- OCCTO area code (1..10): TEPCO zip points (cite 1..1442) = 3, national points = cite/10000
  src        text NOT NULL        -- 'zip_haihen' | 'national_ex_tepco'
);
-- cjk-ok-begin: data
COMMENT ON TABLE public_data.msm_site IS
  'MSM気象サイトマスタ(cite→座標)。msm_weather.citeの座標解決。src=zip_haihen(東電配変zip点1..1442·老師由来)/national_ex_tepco(全国4,864点)。2026-07-22にrepo外CSVから救出(migrate_009)';
COMMENT ON COLUMN public_data.msm_site.area_code IS '広域機関エリア1..10(cite 1..1442→3、他は cite/10000)';
-- cjk-ok-end

-- (2) representative-day weather surfaces (for national_atlas; every land grid point of the mesh)
CREATE TABLE IF NOT EXISTS public_data.msm_surface_repday (
  rep_day    date        NOT NULL,   -- seasonal representative day (2024-04-15/07-15/10-15/2025-01-15)
  hour_jst   smallint    NOT NULL,   -- 0..23 JST
  msm_lat    real        NOT NULL,   -- MSM grid (0.05°)
  msm_lon    real        NOT NULL,   -- MSM grid (0.0625°)
  tmp_c      real,                   -- surface air temperature [deg C]
  dswrf      real,                   -- downward shortwave radiation [W/m²]
  PRIMARY KEY (rep_day, hour_jst, msm_lat, msm_lon)
);
-- cjk-ok-begin: data
COMMENT ON TABLE public_data.msm_surface_repday IS
  'MSM-GPV地上解析の季節代表日気象面(JST時別·陸格点=canonical.mesh_msmの近傍格点集合)。national_atlasの気象modeの持久化(従来はRISH都度DL)。出典: 気象庁MSM-GPV(京大RISHアーカイブ)·migrate_009';
-- cjk-ok-end

COMMIT;
