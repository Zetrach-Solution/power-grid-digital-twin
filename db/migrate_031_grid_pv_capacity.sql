-- migrate_031: PV capacity on the 500 m grid, and the area-weighted substation roll-up as a comparison table
-- (IWA-154, decision 0019 phase 1)
--
-- Why. The grid is only worth having if a variable placed on it rolls up to the boundaries people ask for and
-- agrees with what the project already publishes. PV capacity is the first variable: the FIT capacity tables
-- sit on 1 km meshes, one mesh to one substation (canonical.mesh_substation_allocation, then
-- canonical.substation_pv). This puts the same capacity on the 500 m cells and rolls it up through
-- grid.crosswalk_substation by overlap area, so the two can be compared station by station.
--
-- What it feeds. NOTHING. canonical.substation_pv stays exactly as it is and no estimate, published figure or
-- map reads the new tables (the Lead's ruling: a comparison table only). Reading it is how the grid earns its
-- place; replacing the old roll-up is a separate decision.
--
-- Method (dt/grid/rollup.py is the pure-Python twin of this SQL, tested on synthetic frames):
--   1. split_equal: a 1 km mesh's capacity is divided equally among its 500 m children present in the registry
--      (areal weighting under the assumption that capacity is homogeneous inside the mesh; a dasymetric split
--      waits for 500 m ancillary data). The JIS code is hierarchical: the 9-digit cell is its 8-digit parent
--      plus a digit 1..4, so no geometry is needed.
--   2. rollup: a cell's capacity goes to the stations covering it in proportion to the overlap, NORMALISED by the
--      cell's covered share (sum of its overlaps), so a cell's value is conserved. The raw-area variant
--      (overlap / cell area) loses the uncovered part of a border cell; it is computed here as a diagnostic and
--      stored in grid.pv_rollup_report, never used.
--   3. the movement against the old allocation, by class of 1 km mesh: a mesh whose children all have the same
--      main station (largest overlap) does not straddle; one whose children differ does. The decomposition is
--      stored in grid.pv_rollup_movement. It is a finding, not a defect: the old allocation gave a whole mesh
--      to one station; the area split gives it to the stations that cover it.
--
-- Inputs and their provenance. public_data.pv_mesh_1km and pv_com_mesh_1km are the public FIT-capacity tables
-- allocated to 1 km meshes by this project. They are not outputs of the integrated pv1 method (decision 0013),
-- not an examiner statistic and not validation data; the firewall is untouched.
--
-- Needs migrate_026 and 027 (it stops with a message if they are missing). Independent of 028 to 030. One
-- transaction. It fails, rather than reports, when: the equal split does not conserve the 1 km mesh capacity
-- (beyond the mass of meshes with no registry child, which is stored); the roll-up does not conserve a cell's
-- value; or a station that has PV in canonical.substation_pv has none in the new table.
--
-- Reversible: DROP TABLE grid.pv_rollup_movement, grid.pv_rollup_report, grid.substation_pv_area_weighted,
-- grid.pv_capacity_cell; DELETE FROM metadata.schema_migrations WHERE version = '031'.

BEGIN;

DO $$
BEGIN
  IF to_regclass('grid.crosswalk_substation') IS NULL OR to_regclass('grid.cell_500m') IS NULL THEN
    RAISE EXCEPTION 'migrate_031 needs migrate_026 and migrate_027 (grid.cell_500m, grid.crosswalk_substation)';
  END IF;
END $$;

-- The 1 km parents the registry has children for, with how many (a primary key: left(mesh_code, 8) has no index).
CREATE TEMP TABLE _kids ON COMMIT DROP AS SELECT left(mesh_code, 8) AS parent, count(*)::bigint AS n FROM grid.cell_500m GROUP BY 1;
ALTER TABLE _kids ADD PRIMARY KEY (parent);

-- 1. capacity per cell ------------------------------------------------------------------------------------
CREATE TABLE grid.pv_capacity_cell (
  mesh_code  text             PRIMARY KEY REFERENCES grid.cell_500m (mesh_code),
  pv_res_kw  double precision NOT NULL CHECK (pv_res_kw >= 0),
  pv_com_kw  double precision NOT NULL CHECK (pv_com_kw >= 0)
);
COMMENT ON TABLE grid.pv_capacity_cell IS
  'PV capacity (kW) on the 500 m grid: each 1 km mesh''s capacity divided equally among its 500 m children in grid.cell_500m (areal weighting, homogeneous inside the mesh). Residential from public_data.pv_mesh_1km, commercial from pv_com_mesh_1km. A comparison table: nothing reads it (migrate_031, IWA-154).';

INSERT INTO grid.pv_capacity_cell (mesh_code, pv_res_kw, pv_com_kw)
SELECT c.mesh_code,
       coalesce(r.pv_res_kw, 0)::double precision / k.n,
       coalesce(m.pv_com_kw, 0)::double precision / k.n
  FROM grid.cell_500m c
  JOIN _kids k ON k.parent = left(c.mesh_code, 8)
  LEFT JOIN public_data.pv_mesh_1km r ON r.mesh_1km = left(c.mesh_code, 8)
  LEFT JOIN public_data.pv_com_mesh_1km m ON m.mesh_1km = left(c.mesh_code, 8)
 WHERE r.mesh_1km IS NOT NULL OR m.mesh_1km IS NOT NULL;

-- 2. the roll-up to substations (normalised by covered share) ---------------------------------------------
CREATE TEMP TABLE _cov ON COMMIT DROP AS
  SELECT mesh_code, sum(overlap_area_m2) AS covered FROM grid.crosswalk_substation GROUP BY 1;
ALTER TABLE _cov ADD PRIMARY KEY (mesh_code);

CREATE TABLE grid.substation_pv_area_weighted (
  utility      text             NOT NULL,
  station_id   text             NOT NULL,
  station_key  text,
  pv_res_kw    double precision NOT NULL,
  pv_com_kw    double precision NOT NULL,
  pv_total_kw  double precision NOT NULL,
  PRIMARY KEY (utility, station_id)
);
COMMENT ON TABLE grid.substation_pv_area_weighted IS
  'PV capacity (kW) rolled up from grid.pv_capacity_cell to each substation''s service area by overlap area, normalised by the cell''s covered share so a cell''s value is conserved (migrate_031, IWA-154). Compared with canonical.substation_pv, which stays the table everything reads.';

INSERT INTO grid.substation_pv_area_weighted (utility, station_id, station_key, pv_res_kw, pv_com_kw, pv_total_kw)
SELECT s.utility, s.station_id, max(s.station_key),
       sum(v.pv_res_kw * s.overlap_area_m2 / cv.covered),
       sum(v.pv_com_kw * s.overlap_area_m2 / cv.covered),
       sum((v.pv_res_kw + v.pv_com_kw) * s.overlap_area_m2 / cv.covered)
  FROM grid.crosswalk_substation s
  JOIN grid.pv_capacity_cell v USING (mesh_code)
  JOIN _cov cv USING (mesh_code)
 GROUP BY s.utility, s.station_id;

-- 3. the numbers the comparison is judged by, computed here and stored -----------------------------------
CREATE TABLE grid.pv_rollup_report (
  item       text             PRIMARY KEY,
  pv_res_kw  double precision NOT NULL,
  pv_com_kw  double precision NOT NULL,
  note       text
);
COMMENT ON TABLE grid.pv_rollup_report IS
  'Totals behind grid.substation_pv_area_weighted, computed by migrate_031: input mass, mass with no registry child, mass on cells, rolled-up mass, and the raw-area (overlap / cell area) roll-up with its border loss. Derived quantities are computed and recorded, never configured.';

INSERT INTO grid.pv_rollup_report (item, pv_res_kw, pv_com_kw, note)
SELECT 'mesh_1km_total', (SELECT coalesce(sum(pv_res_kw), 0) FROM public_data.pv_mesh_1km),
       (SELECT coalesce(sum(pv_com_kw), 0) FROM public_data.pv_com_mesh_1km), 'the input';
INSERT INTO grid.pv_rollup_report (item, pv_res_kw, pv_com_kw, note)
SELECT 'no_registry_child',
       (SELECT coalesce(sum(r.pv_res_kw), 0) FROM public_data.pv_mesh_1km r WHERE NOT EXISTS (SELECT 1 FROM _kids k WHERE k.parent = r.mesh_1km)),
       (SELECT coalesce(sum(m.pv_com_kw), 0) FROM public_data.pv_com_mesh_1km m WHERE NOT EXISTS (SELECT 1 FROM _kids k WHERE k.parent = m.mesh_1km)),
       '1 km meshes with no 500 m child in the registry (cannot be placed)';
INSERT INTO grid.pv_rollup_report (item, pv_res_kw, pv_com_kw, note)
SELECT 'on_cells', coalesce(sum(pv_res_kw), 0), coalesce(sum(pv_com_kw), 0), 'grid.pv_capacity_cell'
  FROM grid.pv_capacity_cell;
INSERT INTO grid.pv_rollup_report (item, pv_res_kw, pv_com_kw, note)
SELECT 'uncovered_cells', coalesce(sum(v.pv_res_kw), 0), coalesce(sum(v.pv_com_kw), 0), 'cells no station''s service area touches'
  FROM grid.pv_capacity_cell v WHERE NOT EXISTS (SELECT 1 FROM _cov c WHERE c.mesh_code = v.mesh_code);
INSERT INTO grid.pv_rollup_report (item, pv_res_kw, pv_com_kw, note)
SELECT 'normalised_rollup', coalesce(sum(pv_res_kw), 0), coalesce(sum(pv_com_kw), 0), 'grid.substation_pv_area_weighted'
  FROM grid.substation_pv_area_weighted;
INSERT INTO grid.pv_rollup_report (item, pv_res_kw, pv_com_kw, note)
SELECT 'raw_area_rollup', coalesce(sum(v.pv_res_kw * s.overlap_area_m2 / c.area_m2), 0),
       coalesce(sum(v.pv_com_kw * s.overlap_area_m2 / c.area_m2), 0), 'overlap / cell area: loses the uncovered part of a border cell; a diagnostic, never used'
  FROM grid.crosswalk_substation s JOIN grid.pv_capacity_cell v USING (mesh_code) JOIN grid.cell_500m c USING (mesh_code);
INSERT INTO grid.pv_rollup_report (item, pv_res_kw, pv_com_kw, note)
SELECT 'raw_area_border_loss', n.pv_res_kw - r.pv_res_kw, n.pv_com_kw - r.pv_com_kw, 'normalised minus raw: what the raw weighting would lose at border cells'
  FROM grid.pv_rollup_report n, grid.pv_rollup_report r WHERE n.item = 'normalised_rollup' AND r.item = 'raw_area_rollup';

-- 4. the movement against the old one-mesh-one-station allocation, by class of 1 km mesh ------------------
CREATE TEMP TABLE _cell_main ON COMMIT DROP AS
  SELECT DISTINCT ON (mesh_code) mesh_code, left(mesh_code, 8) AS parent, utility, station_id
    FROM grid.crosswalk_substation ORDER BY mesh_code, overlap_area_m2 DESC, utility, station_id;
CREATE TEMP TABLE _cell_nsub ON COMMIT DROP AS SELECT mesh_code, count(*) AS n FROM grid.crosswalk_substation GROUP BY 1;
ALTER TABLE _cell_nsub ADD PRIMARY KEY (mesh_code);
CREATE TEMP TABLE _parent_class ON COMMIT DROP AS
  SELECT m.parent, count(DISTINCT (m.utility, m.station_id)) AS n_main,
         min(m.utility) AS main_utility, min(m.station_id) AS main_station,     -- the one main station when n_main = 1
         max(n.n) AS max_stations_per_cell
    FROM _cell_main m JOIN _cell_nsub n USING (mesh_code) GROUP BY 1;
ALTER TABLE _parent_class ADD PRIMARY KEY (parent);
CREATE TEMP TABLE _parent_share ON COMMIT DROP AS
  SELECT left(s.mesh_code, 8) AS parent, s.utility, s.station_id, sum(s.overlap_area_m2 / cv.covered) / k.n AS share
    FROM grid.crosswalk_substation s JOIN _cov cv USING (mesh_code) JOIN _kids k ON k.parent = left(s.mesh_code, 8)
   GROUP BY 1, 2, 3, k.n;
ALTER TABLE _parent_share ADD PRIMARY KEY (parent, utility, station_id);
ANALYZE _parent_share;
ANALYZE _parent_class;

CREATE TABLE grid.pv_rollup_movement (
  class          text             PRIMARY KEY,
  meshes         bigint           NOT NULL,
  pv_res_kw      double precision NOT NULL,
  pv_res_moved   double precision NOT NULL,
  pv_com_kw      double precision NOT NULL,
  pv_com_moved   double precision NOT NULL
);
COMMENT ON TABLE grid.pv_rollup_movement IS
  'How much PV capacity the area-weighted roll-up put on a different substation than canonical.mesh_substation_allocation did, by class of 1 km mesh: straddling (its 500 m children have different main stations); not straddling, in three kinds (the old station is not the children''s main station; a child cell is shared with another station; every child cell lies wholly in the old station, which moves exactly nothing); or not in the old allocation. The classes sum to the whole (migrate_031, IWA-154).';

INSERT INTO grid.pv_rollup_movement (class, meshes, pv_res_kw, pv_res_moved, pv_com_kw, pv_com_moved)
WITH m AS (
  SELECT u.mesh_1km, coalesce(p.pv_res_kw, 0)::double precision AS res, coalesce(c.pv_com_kw, 0)::double precision AS com,
         (a.mesh_code IS NOT NULL) AS in_old,
         coalesce(pc.n_main, 1) AS n_main,
         (a.utility IS DISTINCT FROM pc.main_utility OR a.station_id IS DISTINCT FROM pc.main_station) AS old_is_not_main,
         coalesce(pc.max_stations_per_cell, 1) AS max_cell_stations,
         coalesce((SELECT sum(ps.share) FROM _parent_share ps
                    WHERE ps.parent = u.mesh_1km AND ps.utility = a.utility AND ps.station_id = a.station_id), 0) AS stay
    FROM (SELECT mesh_1km FROM public_data.pv_mesh_1km UNION SELECT mesh_1km FROM public_data.pv_com_mesh_1km) u
    LEFT JOIN public_data.pv_mesh_1km p USING (mesh_1km)
    LEFT JOIN public_data.pv_com_mesh_1km c USING (mesh_1km)
    LEFT JOIN canonical.mesh_substation_allocation a ON a.mesh_code = u.mesh_1km
    LEFT JOIN _parent_class pc ON pc.parent = u.mesh_1km
   WHERE EXISTS (SELECT 1 FROM _kids k WHERE k.parent = u.mesh_1km)
)
SELECT CASE WHEN NOT in_old THEN 'not in the old allocation'
            WHEN n_main > 1 THEN 'straddling'
            WHEN old_is_not_main THEN 'not straddling: the old station is not the children''s main station'
            WHEN max_cell_stations > 1 THEN 'not straddling: a child cell is shared with another station'
            ELSE 'not straddling: every child cell lies wholly in the old station' END,
       count(*), sum(res), sum(res * (1 - stay)), sum(com), sum(com * (1 - stay))
  FROM m GROUP BY 1;

-- 5. it must conserve, and lose no station: fail, not report ----------------------------------------------
DO $$
DECLARE
  t_in double precision; t_lost double precision; t_cells double precision; t_norm double precision; t_unc double precision;
  c_in double precision; c_lost double precision; c_cells double precision; c_norm double precision; c_unc double precision;
  n_lost bigint; n_mov bigint;
BEGIN
  SELECT pv_res_kw, pv_com_kw INTO t_in, c_in FROM grid.pv_rollup_report WHERE item = 'mesh_1km_total';
  SELECT pv_res_kw, pv_com_kw INTO t_lost, c_lost FROM grid.pv_rollup_report WHERE item = 'no_registry_child';
  SELECT pv_res_kw, pv_com_kw INTO t_cells, c_cells FROM grid.pv_rollup_report WHERE item = 'on_cells';
  SELECT pv_res_kw, pv_com_kw INTO t_norm, c_norm FROM grid.pv_rollup_report WHERE item = 'normalised_rollup';
  SELECT pv_res_kw, pv_com_kw INTO t_unc, c_unc FROM grid.pv_rollup_report WHERE item = 'uncovered_cells';
  IF abs(t_in - t_lost - t_cells) > 1e-6 * t_in OR abs(c_in - c_lost - c_cells) > 1e-6 * c_in THEN
    RAISE EXCEPTION 'migrate_031: the equal split does not conserve capacity (res % vs %, com % vs %)', t_in - t_lost, t_cells, c_in - c_lost, c_cells;
  END IF;
  IF abs(t_cells - t_unc - t_norm) > 1e-6 * t_cells OR abs(c_cells - c_unc - c_norm) > 1e-6 * c_cells THEN
    RAISE EXCEPTION 'migrate_031: the normalised roll-up does not conserve a cell''s value (res % vs %, com % vs %)', t_cells - t_unc, t_norm, c_cells - c_unc, c_norm;
  END IF;
  SELECT count(*) INTO n_lost FROM canonical.substation_pv p
   WHERE coalesce(p.pv_total_kw, 0) > 0
     AND NOT EXISTS (SELECT 1 FROM grid.substation_pv_area_weighted w
                      WHERE w.utility = p.utility AND w.station_id = p.station_id AND w.pv_total_kw > 0);
  IF n_lost > 0 THEN
    RAISE EXCEPTION 'migrate_031: % stations with PV in canonical.substation_pv have none in the area-weighted roll-up', n_lost;
  END IF;
  SELECT count(*) INTO n_mov FROM grid.pv_rollup_movement;
  IF n_mov = 0 THEN RAISE EXCEPTION 'migrate_031: the movement decomposition is empty'; END IF;
  -- a mesh whose children lie wholly in the station the old allocation chose must move nothing; if it does,
  -- the roll-up and the old allocation disagree for a reason the classes do not name
  IF EXISTS (SELECT 1 FROM grid.pv_rollup_movement
              WHERE class = 'not straddling: every child cell lies wholly in the old station'
                AND (abs(pv_res_moved) > 1e-6 * greatest(pv_res_kw, 1) OR abs(pv_com_moved) > 1e-6 * greatest(pv_com_kw, 1))) THEN
    RAISE EXCEPTION 'migrate_031: meshes lying wholly in their old station moved value';
  END IF;
END $$;

-- 6. read-only for the agent roles; nothing but the owner writes -----------------------------------------
REVOKE ALL ON grid.pv_capacity_cell, grid.substation_pv_area_weighted, grid.pv_rollup_report, grid.pv_rollup_movement FROM PUBLIC;
GRANT SELECT ON grid.pv_capacity_cell, grid.substation_pv_area_weighted, grid.pv_rollup_report, grid.pv_rollup_movement
  TO pgdt_estimation, pgdt_platform;

DO $$
DECLARE t text; writers text;
BEGIN
  FOREACH t IN ARRAY ARRAY['grid.pv_capacity_cell', 'grid.substation_pv_area_weighted', 'grid.pv_rollup_report', 'grid.pv_rollup_movement']
  LOOP
    SELECT string_agg(DISTINCT a.grantee::regrole::text || ':' || a.privilege_type, ' ') INTO writers
      FROM pg_class c, aclexplode(c.relacl) a
     WHERE c.oid = t::regclass AND a.grantee <> c.relowner AND a.privilege_type IN ('INSERT', 'UPDATE', 'DELETE', 'TRUNCATE');
    IF writers IS NOT NULL THEN
      RAISE EXCEPTION 'migrate_031: % grants a write to someone other than its owner: %', t, writers;
    END IF;
  END LOOP;
END $$;

DO $$
DECLARE r record;
BEGIN
  FOR r IN SELECT class, meshes, round(pv_res_kw::numeric / 1e3, 1) AS res_mw, round(pv_res_moved::numeric / 1e3, 1) AS moved_mw FROM grid.pv_rollup_movement ORDER BY class
  LOOP
    RAISE NOTICE 'grid.pv_rollup_movement: % : % meshes, % MW residential, % MW moved', r.class, r.meshes, r.res_mw, r.moved_mw;
  END LOOP;
END $$;

COMMIT;
