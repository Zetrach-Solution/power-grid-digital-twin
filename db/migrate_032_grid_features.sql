-- migrate_032: grid feature tables on the 500 m cell, each row labelled with where its value came from
-- (IWA-154, decision 0019 phase 1, grid step 2 / A3)
--
-- Why. The demand side's public covariates (population, households, dwellings, land use, climate) sit on 1 km
-- meshes. Step 2 puts them on the 500 m grid so they roll up to any boundary like the PV capacity of migrate_031.
-- Where the source is finer than 500 m (dwellings from 250 m, land use from 100 m) the 500 m value is the exact sum
-- of the source's own cells: JIS meshes nest. Where the source is 1 km (census population, climate normals) the
-- only way to a 500 m value is to split it (extensive: population) or copy it (intensive: a mean temperature), and
-- that is not an observation at 500 m. So every row says which it is, and the database enforces it:
--   native_resolution  100m | 250m | 500m | 1km         the resolution of the data the value came from
--   derivation         nested_sum | nested_mean | equal_split | replicated | undefined_zero_weight
-- Both NOT NULL, and a CHECK ties them together (a nested value has a native resolution of 500 m or finer, a split
-- or copied one is 1 km). No one may read a smooth 500 m surface of a 1 km source as an observation.
--
-- What it adds. Five EMPTY tables and nothing else: grid.feature_dwelling_500m, feature_landuse_500m,
-- feature_census_500m, feature_climate_500m and grid.feature_report. The agent roles get SELECT only. The data is
-- loaded by `dt/grid/features.py --apply` (a window step: ALLOW_DB_WRITE=1 DT_DB_SUPERUSER=1, the
-- database lock, the geometry hard stop first), which uses the same tested code as the --check of A2 (#191). The
-- loader is separate on purpose: the raw files are not in the database, and the migration must not depend on them.
--
-- What it feeds. NOTHING. Feature tables only: no engine input changes, no estimate or published figure reads them.
--
-- Catalog. A row per new table (sensitivity public, usage reference) and one for public_data.landuse_mesh_1km, whose
-- counts are exactly doubled (n100 = 200 on every row; found by A2, IWA-154): usage reference, and its description
-- says shares only until it is rebuilt. `reference` is what a public covariate the engine does not read is; it is
-- never `estimation_input` without a decision. The usage column is migrate_028's, so this stops with a message if
-- 028 has not been applied.
--
-- Provenance. Dwellings: e-Stat T001198 (250 m). Land use: KSJ L03-b-16 (100 m). Census: e-Stat T001140 (1 km).
-- Climate: KSJ G02 normals (1 km). Public data; the firewall is untouched.
--
-- Needs migrate_026 (grid.cell_500m) and migrate_028 (catalog usage). One transaction.
--
-- Reversible: DROP TABLE grid.feature_report, grid.feature_climate_500m, grid.feature_census_500m,
-- grid.feature_landuse_500m, grid.feature_dwelling_500m; DELETE FROM metadata.table_catalog WHERE
-- (schema_name = 'grid' AND table_name IN ('feature_dwelling_500m', 'feature_landuse_500m', 'feature_census_500m',
-- 'feature_climate_500m', 'feature_report')) OR (schema_name = 'public_data' AND table_name = 'landuse_mesh_1km');
-- DELETE FROM metadata.schema_migrations WHERE version = '032'.
-- (The landuse_mesh_1km catalog row did not exist before this migration, so undoing it is a DELETE, not a restore.
-- If one is ever added first, the ON CONFLICT clause below overwrites its usage and description: restore it from the
-- backup taken before the window.)

BEGIN;

DO $$
BEGIN
  IF to_regclass('grid.cell_500m') IS NULL THEN
    RAISE EXCEPTION 'migrate_032 needs migrate_026 (grid.cell_500m)';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                  WHERE table_schema = 'metadata' AND table_name = 'table_catalog' AND column_name = 'usage') THEN
    RAISE EXCEPTION 'migrate_032 needs migrate_028 (the usage column of metadata.table_catalog)';
  END IF;
END $$;

-- the two labels, shared by every feature table: a domain would hide them in a type; plain CHECKs are readable
CREATE TABLE grid.feature_dwelling_500m (
  mesh_code          text             PRIMARY KEY REFERENCES grid.cell_500m (mesh_code),
  detached_hh        double precision,
  total_hh           double precision,
  n_suppressed       double precision NOT NULL DEFAULT 0,
  n_source_cells     integer          NOT NULL CHECK (n_source_cells >= 0),
  native_resolution  text             NOT NULL CHECK (native_resolution IN ('100m', '250m', '500m', '1km')),
  derivation         text             NOT NULL CHECK (derivation IN ('nested_sum', 'nested_mean', 'equal_split', 'replicated', 'undefined_zero_weight')),
  CONSTRAINT feature_dwelling_labels CHECK (
    (derivation IN ('nested_sum', 'nested_mean') AND native_resolution IN ('100m', '250m', '500m'))
    OR (derivation IN ('equal_split', 'replicated') AND native_resolution = '1km')
    OR derivation = 'undefined_zero_weight')
);
CREATE TABLE grid.feature_landuse_500m (
  mesh_code          text             PRIMARY KEY REFERENCES grid.cell_500m (mesh_code),
  n100               double precision NOT NULL,
  paddy double precision NOT NULL, agri double precision NOT NULL, forest double precision NOT NULL,
  waste double precision NOT NULL, building double precision NOT NULL, road double precision NOT NULL,
  rail double precision NOT NULL, other double precision NOT NULL, water double precision NOT NULL,
  beach double precision NOT NULL, sea double precision NOT NULL, golf double precision NOT NULL,
  n_source_cells     integer          NOT NULL CHECK (n_source_cells >= 0),
  native_resolution  text             NOT NULL CHECK (native_resolution IN ('100m', '250m', '500m', '1km')),
  derivation         text             NOT NULL CHECK (derivation IN ('nested_sum', 'nested_mean', 'equal_split', 'replicated', 'undefined_zero_weight')),
  CONSTRAINT feature_landuse_labels CHECK (
    (derivation IN ('nested_sum', 'nested_mean') AND native_resolution IN ('100m', '250m', '500m'))
    OR (derivation IN ('equal_split', 'replicated') AND native_resolution = '1km')
    OR derivation = 'undefined_zero_weight')
);
CREATE TABLE grid.feature_census_500m (
  mesh_code          text             PRIMARY KEY REFERENCES grid.cell_500m (mesh_code),
  population         double precision,
  households         double precision,
  native_resolution  text             NOT NULL CHECK (native_resolution IN ('100m', '250m', '500m', '1km')),
  derivation         text             NOT NULL CHECK (derivation IN ('nested_sum', 'nested_mean', 'equal_split', 'replicated', 'undefined_zero_weight')),
  CONSTRAINT feature_census_labels CHECK (
    (derivation IN ('nested_sum', 'nested_mean') AND native_resolution IN ('100m', '250m', '500m'))
    OR (derivation IN ('equal_split', 'replicated') AND native_resolution = '1km')
    OR derivation = 'undefined_zero_weight')
);
CREATE TABLE grid.feature_climate_500m (
  mesh_code          text             PRIMARY KEY REFERENCES grid.cell_500m (mesh_code),
  solar_annual_mj    double precision,
  temp_annual_c      double precision,
  temp_aug_c         double precision,
  temp_jan_c         double precision,
  snow_max_cm        double precision,
  native_resolution  text             NOT NULL CHECK (native_resolution IN ('100m', '250m', '500m', '1km')),
  derivation         text             NOT NULL CHECK (derivation IN ('nested_sum', 'nested_mean', 'equal_split', 'replicated', 'undefined_zero_weight')),
  CONSTRAINT feature_climate_labels CHECK (
    (derivation IN ('nested_sum', 'nested_mean') AND native_resolution IN ('100m', '250m', '500m'))
    OR (derivation IN ('equal_split', 'replicated') AND native_resolution = '1km')
    OR derivation = 'undefined_zero_weight')
);
CREATE TABLE grid.feature_report (
  item   text             PRIMARY KEY,
  value  double precision NOT NULL,
  note   text
);

COMMENT ON TABLE grid.feature_dwelling_500m IS
  'Households and detached households per 500 m cell: the exact sum of the e-Stat T001198 250 m cells (native_resolution 250m, derivation nested_sum). n_suppressed counts the fields e-Stat withholds (read as zero, as the 1 km table does). Loaded by dt/grid/features.py in its apply mode (migrate_032, IWA-154). A feature table: nothing reads it.';
COMMENT ON TABLE grid.feature_landuse_500m IS
  'Land-use cell counts per 500 m cell: the exact count of the KSJ L03-b-16 100 m cells (native_resolution 100m, derivation nested_sum), so n100 is at most 25. Rebuilt from the raw files; public_data.landuse_mesh_1km, built from the same files, is doubled. A feature table: nothing reads it (migrate_032, IWA-154).';
COMMENT ON TABLE grid.feature_census_500m IS
  '2020 census population and households per 500 m cell from the 1 km table: an equal split among the registry children (native_resolution 1km, derivation equal_split). Not an observation at 500 m. A feature table (migrate_032, IWA-154).';
COMMENT ON TABLE grid.feature_climate_500m IS
  'Climate normals per 500 m cell from the 1 km table: each value copied to every child (native_resolution 1km, derivation replicated); an intensive value is not divided. Not an observation at 500 m. A feature table (migrate_032, IWA-154).';
COMMENT ON TABLE grid.feature_report IS
  'What the loader recorded: rows loaded per table, 500 m cells of the source outside the registry (not loaded), 1 km meshes with no registry child, rows with an undefined weighted mean, and the source totals the contract compares with (migrate_032, IWA-154).';

-- read-only for the agent roles; only the loader (superuser, in a window) writes
REVOKE ALL ON grid.feature_dwelling_500m, grid.feature_landuse_500m, grid.feature_census_500m,
              grid.feature_climate_500m, grid.feature_report FROM PUBLIC;
GRANT SELECT ON grid.feature_dwelling_500m, grid.feature_landuse_500m, grid.feature_census_500m,
                grid.feature_climate_500m, grid.feature_report TO pgdt_estimation, pgdt_platform;

DO $$
DECLARE t text; writers text;
BEGIN
  FOREACH t IN ARRAY ARRAY['grid.feature_dwelling_500m', 'grid.feature_landuse_500m', 'grid.feature_census_500m',
                           'grid.feature_climate_500m', 'grid.feature_report']
  LOOP
    SELECT string_agg(DISTINCT a.grantee::regrole::text || ':' || a.privilege_type, ' ') INTO writers
      FROM pg_class c, aclexplode(c.relacl) a
     WHERE c.oid = t::regclass AND a.grantee <> c.relowner AND a.privilege_type IN ('INSERT', 'UPDATE', 'DELETE', 'TRUNCATE');
    IF writers IS NOT NULL THEN
      RAISE EXCEPTION 'migrate_032: % grants a write to someone other than its owner: %', t, writers;
    END IF;
  END LOOP;
END $$;

-- catalog: usage reference, sensitivity public (public data; a covariate the engine does not read)
INSERT INTO metadata.table_catalog (schema_name, table_name, description, source, sensitivity, owner, usage)
VALUES
  ('grid', 'feature_dwelling_500m', 'Households and detached households per 500 m cell, summed from the 250 m e-Stat cells (nested_sum). A feature table.', 'migrate_032', 'public', 'platform', 'reference'),
  ('grid', 'feature_landuse_500m',  'Land-use 100 m cell counts per 500 m cell (nested_sum). A feature table.',                                            'migrate_032', 'public', 'platform', 'reference'),
  ('grid', 'feature_census_500m',   'Population and households per 500 m cell, an equal split of the 1 km census (not an observation at 500 m). A feature table.', 'migrate_032', 'public', 'platform', 'reference'),
  ('grid', 'feature_climate_500m',  'Climate normals per 500 m cell, copied from the 1 km normals (not an observation at 500 m). A feature table.',          'migrate_032', 'public', 'platform', 'reference'),
  ('grid', 'feature_report',        'What the grid feature loader recorded (rows, losses, source totals).',                                                  'migrate_032', 'public', 'platform', 'reference'),
  ('public_data', 'landuse_mesh_1km', 'KSJ L03-b-16 land use on a 1 km mesh. COUNTS ARE EXACTLY DOUBLED (n100 = 200 on every row, not 100): use shares (building / n100) only, until it is rebuilt from the raw files (IWA-154 finding, D28).', 'migrate_032', 'public', 'platform', 'reference')
ON CONFLICT (schema_name, table_name) DO UPDATE
  SET usage = EXCLUDED.usage, description = EXCLUDED.description, updated_at = now();

DO $$
DECLARE n int;
BEGIN
  SELECT count(*) INTO n FROM metadata.table_catalog
   WHERE usage = 'reference' AND ((schema_name = 'grid' AND table_name LIKE 'feature\_%') OR (schema_name = 'public_data' AND table_name = 'landuse_mesh_1km'));
  IF n <> 6 THEN RAISE EXCEPTION 'migrate_032: expected 6 catalog rows, found %', n; END IF;
  RAISE NOTICE 'migrate_032: five empty grid feature tables, 6 catalog rows (usage reference)';
END $$;

COMMIT;
