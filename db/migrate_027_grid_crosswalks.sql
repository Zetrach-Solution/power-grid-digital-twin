-- migrate_027: the grid crosswalks (IWA-154, decision 0019 §5.2)
--
-- Why. A grid variable is useless until it can be aggregated onto a boundary someone
-- actually asks for -- a substation's service area, a municipality, a utility area.
-- Each crosswalk is (mesh_code, boundary_id, overlap_area_m2): the area-weighted
-- overlap between one grid cell and one boundary polygon, so
-- SUM(value * overlap_area_m2 / cell_area) aggregates any grid.* variable onto any
-- boundary. Kept as tables, not derived joins, so an edge case (a cell split across
-- two boundaries near a coastline or a service-area seam) is computed once, not
-- rediscovered by every consumer.
--
-- The substation crosswalk's basis, stated plainly (docs/DATA_CONTRACT.md §2's fifth
-- entry, riding in this PR for the project lead's approval): 6,105 substations with a
-- service-area polygon (canonical.substation_voronoi), internal only, never published,
-- agreeing with none of the register/estimate/headline/decision-layer counts on
-- purpose -- its job is geometric coverage, not count agreement. 6,048 of the 6,105
-- (99.1%) bridge to validation.station_key_map (kind='master') on (utility, station_id
-- = src_name); the 57 that do not (56 of TOHOKU's 664, 1 of KYUSHU's 589, every one
-- with a purely numeric station id and no station_key_map counterpart) are the same
-- shape as the 6,270->5,968 gap: geometric coverage without a validation-layer
-- counterpart. Kept in the crosswalk with station_key = NULL, never dropped, so the
-- gap stays visible to any later consumer rather than disappearing silently -- the
-- "checker that shrank" failure CLAUDE.md records as case law, in table form.
--
-- How the overlaps are computed. Both polygon sets are cut into pieces of at most 256
-- vertices first (ST_Subdivide): the Voronoi polygons and the municipality polygons are
-- large (the municipality set alone holds 15.4M vertices), and intersecting a half-km
-- cell with an uncut polygon reads every vertex of it. The pieces tile their polygon
-- without overlap, so the overlap with a polygon is the sum of the overlaps with its
-- pieces; the SUM below is that, grouped back to (cell, boundary). Areas are geodesic
-- (the intersection cast to geography), the same measure grid.cell_500m.area_m2 uses.
--
-- The utility crosswalk is derived from the substation crosswalk, not from a per-cell
-- ST_Union of Voronoi polygons: the Voronoi polygons do not overlap (the sum of their
-- areas equals the area of their union, 378,146 km^2), so a utility's share of a cell is
-- the sum of its stations' shares. Each cell goes to the utility with the largest share.
--
-- One transaction (the file is not re-runnable half-done otherwise), and it fails, rather
-- than reports, if the crosswalks are inconsistent with the grid: every cell has a utility;
-- a cell's overlaps never exceed its own area (beyond rounding); every cell has at least
-- one substation row.
--
-- Requires: migrate_026 (grid.cell_500m, mesh_code FK target).
--
-- Every reader of grid.* names its columns explicitly, never SELECT * -- see
-- migrate_026 and db/Dockerfile's own comment for why an h3-pg rollback makes that a
-- correctness requirement, not a style preference, on any table in this schema (even
-- though these three tables carry no h3index column of their own).
--
-- Reversal (drops the crosswalks; nothing downstream reads them yet):
--   DROP TABLE grid.crosswalk_substation, grid.crosswalk_municipality, grid.crosswalk_utility_area;

BEGIN;

CREATE TEMP TABLE _grid_vor ON COMMIT DROP AS
  SELECT utility, station_id, ST_Subdivide(geom, 256) AS geom FROM canonical.substation_voronoi;
CREATE INDEX ON _grid_vor USING gist (geom);
CREATE TEMP TABLE _grid_adm ON COMMIT DROP AS
  SELECT city_code, ST_Subdivide(geom, 256) AS geom FROM public_data.admin_boundaries;
CREATE INDEX ON _grid_adm USING gist (geom);
ANALYZE _grid_vor;
ANALYZE _grid_adm;

CREATE TABLE grid.crosswalk_substation (
  mesh_code        text             NOT NULL REFERENCES grid.cell_500m (mesh_code),
  utility          text             NOT NULL,
  station_id       text             NOT NULL,
  station_key      text,            -- validation.station_key_map's key; NULL when unresolved (kept, never dropped)
  overlap_area_m2  double precision NOT NULL CHECK (overlap_area_m2 > 0),
  PRIMARY KEY (mesh_code, utility, station_id)
);
COMMENT ON TABLE grid.crosswalk_substation IS
  'Area-weighted overlap between each grid cell and each substation''s service-area polygon (canonical.substation_voronoi, migrate_027, IWA-154). Basis: 6,105 substations with service-area geometry -- internal only, never published (docs/DATA_CONTRACT.md §2). One substation can own several cells; a cell near a boundary can split across two, hence no uniqueness on mesh_code alone.';
COMMENT ON COLUMN grid.crosswalk_substation.station_key IS
  'validation.station_key_map (kind=master) key, resolved on (utility, station_id=src_name). NULL for the 57 of 6,105 with no validation-layer counterpart (56 TOHOKU, 1 KYUSHU, all purely numeric station ids) -- kept visible, never dropped, per CLAUDE.md''s "checker that shrank" case law.';

INSERT INTO grid.crosswalk_substation (mesh_code, utility, station_id, station_key, overlap_area_m2)
SELECT o.mesh_code, o.utility, o.station_id, skm.key, o.overlap
  FROM (
    SELECT c.mesh_code, v.utility, v.station_id,
           SUM(ST_Area(ST_Intersection(c.geom, v.geom)::geography)) AS overlap
      FROM grid.cell_500m c
      JOIN _grid_vor v ON ST_Intersects(c.geom, v.geom)
     GROUP BY c.mesh_code, v.utility, v.station_id
  ) o
  LEFT JOIN validation.station_key_map skm
    ON skm.utility = o.utility AND skm.kind = 'master' AND skm.src_name = o.station_id
 WHERE o.overlap > 0;

CREATE INDEX crosswalk_substation_mesh_idx ON grid.crosswalk_substation (mesh_code);
CREATE INDEX crosswalk_substation_key_idx ON grid.crosswalk_substation (station_key) WHERE station_key IS NOT NULL;

CREATE TABLE grid.crosswalk_municipality (
  mesh_code         text             NOT NULL REFERENCES grid.cell_500m (mesh_code),
  municipality_code text             NOT NULL,
  overlap_area_m2   double precision NOT NULL CHECK (overlap_area_m2 > 0),
  PRIMARY KEY (mesh_code, municipality_code)
);
COMMENT ON TABLE grid.crosswalk_municipality IS
  'Area-weighted overlap between each grid cell and each municipality (migrate_027, IWA-154). Mostly redundant with cell_500m.municipality_code for a cell fully inside one municipality; this table is the exact overlap for cells that straddle a boundary or a coastline.';

INSERT INTO grid.crosswalk_municipality (mesh_code, municipality_code, overlap_area_m2)
SELECT c.mesh_code, a.city_code, SUM(ST_Area(ST_Intersection(c.geom, a.geom)::geography))
  FROM grid.cell_500m c
  JOIN _grid_adm a ON ST_Intersects(c.geom, a.geom)
 GROUP BY c.mesh_code, a.city_code
HAVING SUM(ST_Area(ST_Intersection(c.geom, a.geom)::geography)) > 0;

CREATE INDEX crosswalk_municipality_mesh_idx ON grid.crosswalk_municipality (mesh_code);

CREATE TABLE grid.crosswalk_utility_area (
  mesh_code     text NOT NULL REFERENCES grid.cell_500m (mesh_code),
  utility_area  text NOT NULL,
  PRIMARY KEY (mesh_code)
);
COMMENT ON TABLE grid.crosswalk_utility_area IS
  'Grid cell to utility area (migrate_027, IWA-154): the utility whose stations'' service-area polygons cover the largest share of the cell (ties to the lower name). One row per cell. Derived from grid.crosswalk_substation, which is valid because the Voronoi polygons do not overlap.';

INSERT INTO grid.crosswalk_utility_area (mesh_code, utility_area)
SELECT DISTINCT ON (s.mesh_code) s.mesh_code, s.utility
  FROM (SELECT mesh_code, utility, SUM(overlap_area_m2) AS share
          FROM grid.crosswalk_substation GROUP BY mesh_code, utility) s
 ORDER BY s.mesh_code, s.share DESC, s.utility;

CREATE INDEX crosswalk_utility_area_mesh_idx ON grid.crosswalk_utility_area (mesh_code);

REVOKE ALL ON grid.crosswalk_substation, grid.crosswalk_municipality, grid.crosswalk_utility_area FROM PUBLIC;
GRANT SELECT ON grid.crosswalk_substation, grid.crosswalk_municipality, grid.crosswalk_utility_area
  TO pgdt_estimation, pgdt_platform;

-- Modelled on migrate_025's own closing block (aclexplode against each table's real
-- ACL and owner), not reconstructed from a description of one.
DO $$
DECLARE
  t text;
  writers text;
BEGIN
  FOREACH t IN ARRAY ARRAY['grid.crosswalk_substation', 'grid.crosswalk_municipality', 'grid.crosswalk_utility_area']
  LOOP
    SELECT string_agg(DISTINCT a.grantee::regrole::text || ':' || a.privilege_type, ' ')
      INTO writers
      FROM pg_class c, aclexplode(c.relacl) a
     WHERE c.oid = t::regclass AND a.grantee <> c.relowner
       AND a.privilege_type IN ('INSERT', 'UPDATE', 'DELETE', 'TRUNCATE');
    IF writers IS NOT NULL THEN
      RAISE EXCEPTION 'migrate_027: % grants a write to someone other than its owner: %', t, writers;
    END IF;
  END LOOP;
END $$;

-- The crosswalks must be consistent with the grid they hang off. Each failure stops the
-- migration; a count that is only logged is a count nobody reads.
DO $$
DECLARE n_cells bigint; n_util bigint; n_nosub bigint; n_over bigint;
BEGIN
  SELECT count(*) INTO n_cells FROM grid.cell_500m;
  SELECT count(*) INTO n_util FROM grid.crosswalk_utility_area;
  IF n_util <> n_cells THEN
    RAISE EXCEPTION 'migrate_027: % cells but % utility_area rows', n_cells, n_util;
  END IF;
  SELECT count(*) INTO n_nosub FROM grid.cell_500m c
   WHERE NOT EXISTS (SELECT 1 FROM grid.crosswalk_substation s WHERE s.mesh_code = c.mesh_code);
  IF n_nosub > 0 THEN
    RAISE EXCEPTION 'migrate_027: % cells have no substation overlap row', n_nosub;
  END IF;
  SELECT count(*) INTO n_over FROM (
    SELECT s.mesh_code FROM grid.crosswalk_substation s JOIN grid.cell_500m c USING (mesh_code)
     GROUP BY s.mesh_code, c.area_m2 HAVING SUM(s.overlap_area_m2) > c.area_m2 * 1.0001) x;
  IF n_over > 0 THEN
    RAISE EXCEPTION 'migrate_027: % cells have substation overlaps summing past the cell''s own area', n_over;
  END IF;
END $$;

-- ── verification counts (informational; the migration engine logs this output) ──
DO $$
DECLARE n_total int; n_resolved int;
BEGIN
  SELECT count(*), count(station_key) INTO n_total, n_resolved FROM grid.crosswalk_substation;
  RAISE NOTICE 'grid.crosswalk_substation: % rows, % resolved to a station_key_map key (% unresolved, kept with NULL)',
    n_total, n_resolved, n_total - n_resolved;
END $$;

COMMIT;
