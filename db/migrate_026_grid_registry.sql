-- migrate_026: the grid registry, the JIS 500 m half-mesh (IWA-154, decision 0019 §5.2)
--
-- Why. Phase 1 puts every variable on one grid, cell x hour, so results aggregate to
-- any boundary instead of being pinned to the ten haihen service areas the estimate
-- happens to use today. 500 m is the JIS half mesh (二分の一地域メッシュ, dt/grid/jis_mesh.py):  cjk-ok: source-term
-- chosen because the smart-meter and Zenrin inputs are already gridded at this size, not
-- for any property of the mesh itself. The mesh code is pure arithmetic -- no geometry
-- engine needed to place a point in its cell or find a cell's own bounds -- and it stays
-- the canonical key here; the h3 columns below are indexes over it, never a second key.
--
-- Extent: national in fact, not merely national in design. The union of
-- canonical.substation_voronoi -- the ten areas' actual combined service-area coverage --
-- is 378,146 km^2, essentially all of Japan's land area, so ~1.5M level-4 cells. Scope is
-- by that real coverage, never a bounding box (the bounding box of the Voronoi extent
-- reaches Okinotorishima and Minamitorishima and holds ~30M candidate cells, almost all
-- ocean).
--
-- The cells are the JIS cells, exactly. Every cell is generated from an integer lattice
-- index (i = floor(lat * 240), j = floor(lon * 160): the level-4 cell is 1/240 deg of
-- latitude by 1/160 deg of longitude), its mesh code is derived from those integers, and
-- its geometry is built from grid.mesh_bounds_sql(code), which performs dt/grid/
-- jis_mesh.py's mesh_bounds() in the same operations in the same order, in double
-- precision. The first draft stepped from the *unsnapped* minimum of the Voronoi extent
-- and took the code from each envelope's centre, so every cell was shifted off the real
-- grid; the cross-check against the Python module (tests/unit/test_grid_mesh_sql.py) is
-- what catches that class of error, on codes and on bounds.
--
-- Candidates are taken per Voronoi polygon, over that polygon's own lattice bounding
-- box, and kept when the cell's interior meets the polygon's (intersects and does not
-- merely touch). That is ~13.7M candidates instead of ~30M for the national box, and
-- a cell shared by two polygons is found twice and kept once (DISTINCT i, j).
--
-- Not atomic by default, so atomic here: the whole file is one transaction. A failure
-- anywhere leaves no grid schema behind and the file can be run again.
--
-- h3: decision 0019 §1 names H3 as the analytic index; the project lead ruled it goes in
-- now (2026-09-24). Two resolutions: res 8 (~0.74 km^2, the "1 km, coarser" analytic tier
-- decision 0019 names) and res 9 (~0.105 km^2, for joins against other H3-indexed data
-- whose resolution this project does not control). Both are the h3 cell containing the
-- mesh cell's own centroid -- one row, no polygon overlap, so resolution never creates a
-- many-to-one join ambiguity. h3-pg takes point(x = longitude, y = latitude); the order is
-- checked in the test, not assumed.
--
-- Requires: h3, h3_postgis (db/Dockerfile and the apply-window script create them). This
-- migration does not; if either is missing, CREATE TABLE below fails on the unknown
-- type, which is the correct failure.
--
-- Every reader of grid.* names its columns explicitly, never SELECT * (db/Dockerfile's
-- comment states why: after an h3-pg rollback SELECT * on a table with an h3index column
-- fails outright). governance/role_probes.py has no grid probe yet; adding one, with
-- named columns, is tracked on IWA-154.
--
-- Reversal (drops the registry; nothing downstream reads it yet):
--   DROP TABLE grid.cell_500m;
--   DROP FUNCTION grid.mesh_code_sql(double precision, double precision);
--   DROP FUNCTION grid.mesh_code_from_index(integer, integer);
--   DROP FUNCTION grid.mesh_bounds_sql(text);
--   DROP FUNCTION grid.cell_geom(text);
--   DROP SCHEMA grid;

BEGIN;

CREATE SCHEMA IF NOT EXISTS grid;
COMMENT ON SCHEMA grid IS
  'Phase 1 (decision 0019 §5.2, IWA-154): the JIS 500 m grid registry and its crosswalks. New surface, not a projection of the estimate -- kept off canonical on purpose.';

-- The JIS X0410 level-4 (half-mesh) code for (lat, lon), reimplementing
-- dt/grid/jis_mesh.py's mesh_code(lat, lon, 4). The fill below does not use it (it works
-- from lattice integers); it is the point-to-cell lookup consumers need, and
-- tests/unit/test_grid_mesh_sql.py checks it against the Python module.
CREATE OR REPLACE FUNCTION grid.mesh_code_sql(lat double precision, lon double precision)
RETURNS text LANGUAGE sql IMMUTABLE AS $$
  WITH p1c AS (SELECT floor(lat * 60 / 40)::int AS p1, floor(lon)::int - 100 AS u1),
       r1  AS (SELECT p1, u1, lat * 60 - p1 * 40 AS rem_lat, lon - (u1 + 100) AS rem_lon FROM p1c),
       p2c AS (SELECT p1, u1, floor(rem_lat / 5)::int AS p2, floor(rem_lon / 0.125)::int AS u2,
                     rem_lat, rem_lon FROM r1),
       r2  AS (SELECT p1, u1, p2, u2, rem_lat - p2 * 5 AS rem_lat, rem_lon - u2 * 0.125 AS rem_lon FROM p2c),
       p3c AS (SELECT p1, u1, p2, u2, floor(rem_lat / 0.5)::int AS p3, floor(rem_lon / 0.0125)::int AS u3,
                     rem_lat, rem_lon FROM r2),
       r3  AS (SELECT p1, u1, p2, u2, p3, u3,
                     rem_lat - p3 * 0.5 AS rem_lat, rem_lon - u3 * 0.0125 AS rem_lon FROM p3c),
       d4  AS (SELECT p1, u1, p2, u2, p3, u3,
                     1 + (CASE WHEN rem_lon < 0.00625 THEN 0 ELSE 1 END)
                       + 2 * (CASE WHEN rem_lat < 0.25 THEN 0 ELSE 1 END) AS digit4
                FROM r3)
  SELECT lpad(p1::text, 2, '0') || lpad(u1::text, 2, '0') || p2::text || u2::text
       || p3::text || u3::text || digit4::text
    FROM d4;
$$;
COMMENT ON FUNCTION grid.mesh_code_sql(double precision, double precision) IS
  'The same arithmetic as dt/grid/jis_mesh.py mesh_code(lat, lon, 4), in SQL. Agreement with the Python module is a test (tests/unit/test_grid_mesh_sql.py), not an assumption.';

-- The level-4 code of lattice cell (i, j), by integer arithmetic only: i = floor(lat * 240),
-- j = floor(lon * 160). 160 lattice rows make one level-1 row (40 minutes), 20 make a
-- level-2 row (5 minutes), 2 make a level-3 row (30 seconds); in longitude 160 columns
-- make one degree, 20 a level-2 column (0.125 deg), 2 a level-3 column (0.0125 deg).
CREATE OR REPLACE FUNCTION grid.mesh_code_from_index(i integer, j integer)
RETURNS text LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE
  p1 int := i / 160;  r_lat int := i % 160;
  u1 int := j / 160 - 100;  r_lon int := j % 160;
BEGIN
  IF i < 0 OR j < 0 OR p1 > 99 OR u1 < 0 OR u1 > 99 THEN
    RAISE EXCEPTION 'grid.mesh_code_from_index(%, %) is outside the JIS mesh''s own domain', i, j;
  END IF;
  RETURN lpad(p1::text, 2, '0') || lpad(u1::text, 2, '0')
      || (r_lat / 20)::text || (r_lon / 20)::text
      || ((r_lat % 20) / 2)::text || ((r_lon % 20) / 2)::text
      || (1 + (r_lon % 20) % 2 + 2 * ((r_lat % 20) % 2))::text;
END $$;
COMMENT ON FUNCTION grid.mesh_code_from_index(integer, integer) IS
  'Level-4 JIS mesh code of lattice cell (i = floor(lat*240), j = floor(lon*160)), integer arithmetic only. Raises outside the mesh''s two-digit level-1 domain.';

-- (lat_min, lat_max, lon_min, lon_max) of a level-4 code: dt/grid/jis_mesh.py's
-- mesh_bounds(), operation for operation. Floats accumulate in the same order, so the
-- values equal the Python module's to the last bit (tested on 10,000+ codes); every
-- literal is cast to double precision, because 0.5/60 as numeric would not be the double
-- Python computes.
CREATE OR REPLACE FUNCTION grid.mesh_bounds_sql(code text)
RETURNS TABLE (lat_min double precision, lat_max double precision,
               lon_min double precision, lon_max double precision)
LANGUAGE sql IMMUTABLE AS $$
  WITH c AS (SELECT substr(code, 1, 2)::int AS p1, substr(code, 3, 2)::int AS u1,
                    substr(code, 5, 1)::int AS p2, substr(code, 6, 1)::int AS u2,
                    substr(code, 7, 1)::int AS p3, substr(code, 8, 1)::int AS u3,
                    substr(code, 9, 1)::int AS d4),
       h AS (SELECT *, ((d4 - 1) / 2) AS half_lat, ((d4 - 1) % 2) AS half_lon FROM c),
       m AS (SELECT
               ((((p1 * 40)::float8 / 60::float8)
                  + ((p2 * 5)::float8 / 60::float8))
                  + ((p3::float8 * 0.5::float8) / 60::float8))
                  + ((half_lat::float8 * 0.25::float8) / 60::float8) AS la,
               ((((u1 + 100)::float8)
                  + (u2::float8 * 0.125::float8))
                  + (u3::float8 * 0.0125::float8))
                  + (half_lon::float8 * 0.00625::float8) AS lo
             FROM h)
  SELECT la, la + (0.25::float8 / 60::float8), lo, lo + 0.00625::float8 FROM m;
$$;
COMMENT ON FUNCTION grid.mesh_bounds_sql(text) IS
  'dt/grid/jis_mesh.py mesh_bounds(code) for a level-4 code, same operations in the same order in double precision; equal to the Python values bit for bit (tests/unit/test_grid_mesh_sql.py).';

CREATE OR REPLACE FUNCTION grid.cell_geom(code text)
RETURNS geometry LANGUAGE sql IMMUTABLE AS $$
  SELECT ST_MakeEnvelope(b.lon_min, b.lat_min, b.lon_max, b.lat_max, 4326) FROM grid.mesh_bounds_sql(code) b;
$$;
COMMENT ON FUNCTION grid.cell_geom(text) IS
  'The cell rectangle (SRID 4326) of a level-4 mesh code, from grid.mesh_bounds_sql().';

CREATE TABLE grid.cell_500m (
  mesh_code         text        PRIMARY KEY,
  geom              geometry(Polygon, 4326) NOT NULL,
  area_m2           double precision NOT NULL,
  prefecture_code   text,
  municipality_code text,
  h3_r8             h3index     NOT NULL,
  h3_r9             h3index     NOT NULL,
  generated_at      timestamptz NOT NULL DEFAULT now(),
  CHECK (mesh_code ~ '^[0-9]{9}$')
);
COMMENT ON TABLE grid.cell_500m IS
  'One row per JIS 500 m half-mesh cell whose interior meets the ten utility areas'' combined service-area coverage (national in fact; migrate_026, IWA-154). Generated entirely in SQL from the integer lattice against canonical.substation_voronoi; no file, per C17b provenance.';
COMMENT ON COLUMN grid.cell_500m.mesh_code IS
  'The JIS X0410 level-4 (half-mesh) code, 9 digits. Canonical key; agrees with dt/grid/jis_mesh.py by test.';
COMMENT ON COLUMN grid.cell_500m.geom IS
  'SRID 4326, matching lab_data.substation_master.geom -- one coordinate system per database until a repository-wide change rules otherwise. Redundant-by-construction with mesh_code (a materialisation for spatial indexing, never a second source of truth): grid.mesh_bounds_sql(mesh_code) rederives the same box.';
COMMENT ON COLUMN grid.cell_500m.prefecture_code IS
  'Prefecture of the municipality that contains the cell centroid; NULL for a cell whose centroid is outside every municipality polygon (coast, sea, small islands without a polygon). Not the same as "no data".';
COMMENT ON COLUMN grid.cell_500m.municipality_code IS
  'City code of the municipality polygon that contains the cell centroid (lowest code if the centroid sits exactly on a shared boundary, so the choice is deterministic); NULL as for prefecture_code.';
COMMENT ON COLUMN grid.cell_500m.h3_r8 IS
  'H3 cell (resolution 8, ~0.74 km^2) containing this cell''s own centroid. An index over mesh_code for joins at the "1 km, coarser" analytic tier -- never a second key.';
COMMENT ON COLUMN grid.cell_500m.h3_r9 IS
  'H3 cell (resolution 9, ~0.105 km^2) containing this cell''s own centroid. A finer index for joins where the other side''s resolution is not this project''s to choose.';

-- Municipality polygons, cut into pieces of at most 256 vertices: the 1,905 polygons hold
-- 15.4M vertices (the largest 247,445), and a point-in-polygon test against an uncut one
-- reads all of them. The pieces tile the polygon, so intersecting a point with the pieces
-- answers exactly what intersecting it with the polygon would.
CREATE TEMP TABLE _grid_admin ON COMMIT DROP AS
  SELECT city_code, pref_code, ST_Subdivide(geom, 256) AS geom FROM public_data.admin_boundaries;
CREATE INDEX ON _grid_admin USING gist (geom);
ANALYZE _grid_admin;

-- Lattice cells whose interior meets a Voronoi polygon's interior. The lattice range is
-- padded by one cell each way so a rounding step at the box edge cannot drop a cell; the
-- exact test is on the cell's own geometry.
CREATE TEMP TABLE _grid_hit ON COMMIT DROP AS
  SELECT DISTINCT li AS i, lj AS j
    FROM canonical.substation_voronoi p,
         LATERAL generate_series(floor(ST_YMin(p.geom) * 240)::int - 1, floor(ST_YMax(p.geom) * 240)::int + 1) AS li,
         LATERAL generate_series(floor(ST_XMin(p.geom) * 160)::int - 1, floor(ST_XMax(p.geom) * 160)::int + 1) AS lj
   WHERE ST_Intersects(p.geom, grid.cell_geom(grid.mesh_code_from_index(li, lj)))
     AND NOT ST_Touches(p.geom, grid.cell_geom(grid.mesh_code_from_index(li, lj)));

INSERT INTO grid.cell_500m (mesh_code, geom, area_m2, prefecture_code, municipality_code, h3_r8, h3_r9)
SELECT c.mesh_code, c.geom, ST_Area(c.geom::geography), a.pref_code, a.city_code,
       h3_lat_lng_to_cell(c.centroid::point, 8),
       h3_lat_lng_to_cell(c.centroid::point, 9)
  FROM (
    SELECT grid.mesh_code_from_index(h.i, h.j) AS mesh_code,
           grid.cell_geom(grid.mesh_code_from_index(h.i, h.j)) AS geom,
           ST_Centroid(grid.cell_geom(grid.mesh_code_from_index(h.i, h.j))) AS centroid
      FROM _grid_hit h
  ) c
  LEFT JOIN LATERAL (
    SELECT d.pref_code, d.city_code FROM _grid_admin d
     WHERE ST_Intersects(d.geom, c.centroid)
     ORDER BY d.city_code LIMIT 1
  ) a ON true;

CREATE INDEX cell_500m_geom_idx ON grid.cell_500m USING gist (geom);
CREATE INDEX cell_500m_h3_r8_idx ON grid.cell_500m (h3_r8);
CREATE INDEX cell_500m_h3_r9_idx ON grid.cell_500m (h3_r9);

-- Writers: the owner (the migration role) only. PUBLIC is revoked; pgdt_estimation and
-- pgdt_platform get SELECT. The closing block fails if anyone but the owner can write.
REVOKE ALL ON SCHEMA grid FROM PUBLIC;
REVOKE ALL ON grid.cell_500m FROM PUBLIC;
GRANT USAGE ON SCHEMA grid TO pgdt_estimation, pgdt_platform;
GRANT SELECT ON grid.cell_500m TO pgdt_estimation, pgdt_platform;
ALTER DEFAULT PRIVILEGES FOR ROLE pgdt_platform IN SCHEMA grid
  GRANT SELECT ON TABLES TO pgdt_estimation;

-- Modelled on migrate_025's own closing block (aclexplode against the table's real
-- ACL and owner), not reconstructed from a description of one.
DO $$
DECLARE
  writers text;
BEGIN
  SELECT string_agg(DISTINCT a.grantee::regrole::text || ':' || a.privilege_type, ' ')
    INTO writers
    FROM pg_class c, aclexplode(c.relacl) a
   WHERE c.oid = 'grid.cell_500m'::regclass AND a.grantee <> c.relowner
     AND a.privilege_type IN ('INSERT', 'UPDATE', 'DELETE', 'TRUNCATE');
  IF writers IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_026: grid.cell_500m grants a write to someone other than its owner: %', writers;
  END IF;
END $$;

DO $$
DECLARE n bigint; n_null bigint;
BEGIN
  SELECT count(*), count(*) FILTER (WHERE municipality_code IS NULL) INTO n, n_null FROM grid.cell_500m;
  RAISE NOTICE 'grid.cell_500m: % cells generated, % with no municipality (centroid outside every polygon)', n, n_null;
END $$;

COMMIT;
