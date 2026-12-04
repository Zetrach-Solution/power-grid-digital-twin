-- migrate_033: the owner's PV generation factorised as area series x station share, beside the grid's own shares
-- (IWA-154, decision 0013 and 0019; step b1). A COMPARISON store: it feeds nothing.
--
-- Why. The owner's integrated pv1 method (decision 0013: reproduced faithfully, validity the owner's claim) gives a
-- per-area hourly series lab_data.pv1_totalgen_regional.totalgen_lowhi_mw and shares its area mean among stations by
-- DC capacity (lab_data.pv1_haihen_capacity.dc_lowhi_mw). The grid platform has its own station shares: public FIT
-- capacity on the 500 m cells, rolled up by overlap area (migrate_031). Putting both in one place answers a question
-- the project needs before it chooses a basis: how far do the owner's station shares and the grid's agree, and which
-- stations are on one side only.
--
-- The caveat that is in every row. The owner's allocation gives EVERY station in an area the same hourly shape (station
-- output = area output x the station's share of the area's DC). Factorising is not a new assumption, it is the owner's
-- own, written down. Every weight row and every view row carries shape_assumption = 'area_uniform', basis_source and
-- provenance, NOT NULL with a CHECK.
--
-- What is factorised, and what is not. Only totalgen_lowhi_mw. gen_tokko_mw (special-high-voltage PV) is out: it is
-- not distribution-level PV and no station share is defined for it. jika_mw (self-consumption) is deferred: it has no
-- station-level counterpart in the owner's table. Ask again when there is a use for either.
--
-- The firewall. The owner's monthly k is FITTED to OCCTO area figures (examiner statistics), so the series, the fitted
-- station table and everything built from them carry fitted values. They are added to governance/firewall_scope.py
-- FORBIDDEN in the same change (lab_data.pv1_totalgen_regional, pv1_k_monthly, pv1_accuracy, pv1_haihen_capacity,
-- pv_estimation_run, and the new
-- grid.pv_station_weight, grid.pv_weight_report, grid.v_pv_generation_station), with catalog usage evaluation_only, so
-- C17 and C31 stop the estimating side by machine. grid.pv_cell_weight holds only public FIT-derived capacity shares
-- and is `reference`. GRANTS follow the convention decision 0003 and governance/check_role_grants.py pin: the
-- estimation role reads every table in grid, lab_data, public_data and validation, nothing withheld; the firewall is
-- the code-level one (C17). A role-level fence for the owner's output (this migration's six objects, the lab_data.pv1_*
-- tables and the truth-membership tables of D17(b)) is one grant decision for the project lead, not made here.
--
-- Needs migrate_026, 027, 028 and 031. One transaction. It fails, rather than reports, when: the pv1 series is not
-- one row per (utility, ts); the pv1 station table is not one row per (utility, station_id); a basis's shares do not
-- sum to 1 in an area; or the view does not reproduce the owner's series in every area-hour (to 1e-6 MW).
--
-- Reversible: DROP VIEW grid.v_pv_generation_station; DROP TABLE grid.pv_weight_report, grid.pv_station_weight,
-- grid.pv_cell_weight; DELETE FROM metadata.table_catalog WHERE schema_name = 'grid' AND table_name IN
-- ('pv_cell_weight', 'pv_station_weight', 'pv_weight_report', 'v_pv_generation_station');
-- UPDATE metadata.table_catalog SET usage = NULL WHERE schema_name = 'lab_data' AND table_name IN
-- ('pv1_totalgen_regional', 'pv1_k_monthly', 'pv1_haihen_capacity', 'pv1_accuracy', 'pv_estimation_run') (if the row existed before, restore its
-- usage AND its sensitivity from the backup; else DELETE it);
-- DELETE FROM metadata.schema_migrations WHERE version = '033'. The FORBIDDEN additions are removed in the same revert.

BEGIN;

DO $$
BEGIN
  IF to_regclass('grid.pv_capacity_cell') IS NULL OR to_regclass('grid.substation_pv_area_weighted') IS NULL
     OR to_regclass('grid.crosswalk_substation') IS NULL THEN
    RAISE EXCEPTION 'migrate_033 needs migrate_026, 027 and 031 (grid.pv_capacity_cell, grid.substation_pv_area_weighted, grid.crosswalk_substation)';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                  WHERE table_schema = 'metadata' AND table_name = 'table_catalog' AND column_name = 'usage') THEN
    RAISE EXCEPTION 'migrate_033 needs migrate_028 (the usage column of metadata.table_catalog)';
  END IF;
  IF to_regclass('lab_data.pv1_totalgen_regional') IS NULL OR to_regclass('lab_data.pv1_haihen_capacity') IS NULL
     OR to_regclass('lab_data.pv1_k_monthly') IS NULL OR to_regclass('lab_data.pv1_accuracy') IS NULL
     OR to_regclass('lab_data.pv_estimation_run') IS NULL THEN
    RAISE EXCEPTION 'migrate_033 needs lab_data.pv1_totalgen_regional, pv1_haihen_capacity, pv1_k_monthly, pv1_accuracy and pv_estimation_run';
  END IF;
  IF (SELECT count(*) FROM lab_data.pv1_totalgen_regional) <> (SELECT count(DISTINCT (utility, ts)) FROM lab_data.pv1_totalgen_regional) THEN
    RAISE EXCEPTION 'migrate_033: lab_data.pv1_totalgen_regional is not one row per (utility, ts): a join would double a station''s hours';
  END IF;
  IF (SELECT count(*) FROM lab_data.pv1_haihen_capacity) <> (SELECT count(DISTINCT (utility, station_id)) FROM lab_data.pv1_haihen_capacity) THEN
    RAISE EXCEPTION 'migrate_033: lab_data.pv1_haihen_capacity is not one row per (utility, station_id)';
  END IF;
END $$;

-- 1. cell shares within a utility area (public FIT capacity only) --------------------------------------------------
CREATE TABLE grid.pv_cell_weight (
  utility_area       text             NOT NULL,
  mesh_code          text             NOT NULL REFERENCES grid.cell_500m (mesh_code),
  cap_kw             double precision NOT NULL CHECK (cap_kw >= 0),
  w_cell             double precision CHECK (w_cell IS NULL OR (w_cell >= 0 AND w_cell <= 1)),
  native_resolution  text             NOT NULL CHECK (native_resolution IN ('100m', '250m', '500m', '1km')),
  derivation         text             NOT NULL CHECK (derivation IN ('nested_sum', 'nested_mean', 'equal_split', 'replicated', 'undefined_zero_weight')),
  basis_source       text             NOT NULL,
  PRIMARY KEY (utility_area, mesh_code),
  CONSTRAINT pv_cell_weight_labels CHECK (
    (derivation IN ('nested_sum', 'nested_mean') AND native_resolution IN ('100m', '250m', '500m'))
    OR (derivation IN ('equal_split', 'replicated') AND native_resolution = '1km')
    OR derivation = 'undefined_zero_weight')
);
COMMENT ON TABLE grid.pv_cell_weight IS
  'A 500 m cell''s share of the PV capacity of a utility area: the cell''s capacity (grid.pv_capacity_cell, residential + commercial, itself an equal split of the public FIT 1 km table: native_resolution 1km, derivation equal_split) times the area''s share of the cell (overlap / covered area), over the area total. Public data only; usage reference (migrate_033, IWA-154).';

INSERT INTO grid.pv_cell_weight (utility_area, mesh_code, cap_kw, w_cell, native_resolution, derivation, basis_source)
WITH cov AS (SELECT mesh_code, sum(overlap_area_m2) AS covered FROM grid.crosswalk_substation GROUP BY 1),
     inarea AS (
       SELECT s.utility AS utility_area, s.mesh_code,
              sum((v.pv_res_kw + v.pv_com_kw) * s.overlap_area_m2 / cov.covered) AS cap_kw
         FROM grid.crosswalk_substation s JOIN grid.pv_capacity_cell v USING (mesh_code) JOIN cov USING (mesh_code)
        GROUP BY 1, 2),
     tot AS (SELECT utility_area, sum(cap_kw) AS total FROM inarea GROUP BY 1)
SELECT i.utility_area, i.mesh_code, i.cap_kw, CASE WHEN t.total > 0 THEN i.cap_kw / t.total END,
       '1km',
       CASE WHEN t.total > 0 THEN 'equal_split' ELSE 'undefined_zero_weight' END,
       'public_data.pv_mesh_1km + pv_com_mesh_1km (FIT capacity), grid.pv_capacity_cell'
  FROM inarea i JOIN tot t USING (utility_area);

-- 2. station shares on both bases, with the caveat in every row ----------------------------------------------------
CREATE TABLE grid.pv_station_weight (
  utility           text             NOT NULL,
  station_id        text             NOT NULL,
  w_pv1             double precision CHECK (w_pv1 IS NULL OR (w_pv1 >= 0 AND w_pv1 <= 1)),
  w_grid            double precision CHECK (w_grid IS NULL OR (w_grid >= 0 AND w_grid <= 1)),
  side              text             NOT NULL CHECK (side IN ('both', 'grid_only', 'pv1_only')),
  shape_assumption  text             NOT NULL CHECK (shape_assumption = 'area_uniform'),
  basis_source      text             NOT NULL CHECK (basis_source <> ''),
  provenance        text             NOT NULL CHECK (provenance <> ''),
  PRIMARY KEY (utility, station_id),
  CONSTRAINT pv_station_weight_side CHECK (
    (side = 'both' AND w_pv1 IS NOT NULL AND w_grid IS NOT NULL)
    OR (side = 'grid_only' AND w_pv1 IS NULL AND w_grid IS NOT NULL)
    OR (side = 'pv1_only' AND w_grid IS NULL AND w_pv1 IS NOT NULL))
);
COMMENT ON TABLE grid.pv_station_weight IS
  'A station''s share of its utility area''s PV on two bases: w_pv1 = dc_lowhi_mw over the area''s sum in lab_data.pv1_haihen_capacity (the OWNER''S, carrying fitted values: FORBIDDEN to the estimating side, usage evaluation_only), and w_grid = pv_total_kw over the area''s sum in grid.substation_pv_area_weighted (public FIT capacity on the 500 m grid). side says which side a station is on; a station on one side only has no share on the other (NULL, never 0). Every row carries the owner''s assumption that all stations of an area share one hourly shape (migrate_033, decision 0013).';

INSERT INTO grid.pv_station_weight (utility, station_id, w_pv1, w_grid, side, shape_assumption, basis_source, provenance)
WITH p AS (
  SELECT utility, station_id, dc_lowhi_mw,
         sum(dc_lowhi_mw) OVER (PARTITION BY utility) AS tot
    FROM lab_data.pv1_haihen_capacity),
     g AS (
  SELECT utility, station_id, pv_total_kw,
         sum(pv_total_kw) OVER (PARTITION BY utility) AS tot
    FROM grid.substation_pv_area_weighted)
SELECT coalesce(p.utility, g.utility), coalesce(p.station_id, g.station_id),
       CASE WHEN p.tot > 0 THEN p.dc_lowhi_mw / p.tot END,
       CASE WHEN g.tot > 0 THEN g.pv_total_kw / g.tot END,
       CASE WHEN p.station_id IS NOT NULL AND g.station_id IS NOT NULL THEN 'both'
            WHEN p.station_id IS NULL THEN 'grid_only' ELSE 'pv1_only' END,
       'area_uniform',
       'w_pv1: lab_data.pv1_haihen_capacity.dc_lowhi_mw; w_grid: grid.substation_pv_area_weighted.pv_total_kw',
       'pv1 (decision 0013, the owner''s claim of validity) and public FIT capacity on the 500 m grid (migrate_031); migrate_033'
  FROM p FULL JOIN g ON g.utility = p.utility AND g.station_id = p.station_id
 WHERE (p.station_id IS NULL OR p.tot > 0) AND (g.station_id IS NULL OR g.tot > 0);

-- 3. the generation view: owner's area series x share, both bases --------------------------------------------------
CREATE VIEW grid.v_pv_generation_station AS
SELECT g.utility, w.station_id, g.ts, 'pv1'::text AS weight_basis, g.totalgen_lowhi_mw * w.w_pv1 AS mw,
       w.shape_assumption, w.basis_source, w.provenance
  FROM lab_data.pv1_totalgen_regional g JOIN grid.pv_station_weight w ON w.utility = g.utility AND w.w_pv1 IS NOT NULL
UNION ALL
SELECT g.utility, w.station_id, g.ts, 'grid'::text, g.totalgen_lowhi_mw * w.w_grid,
       w.shape_assumption, w.basis_source, w.provenance
  FROM lab_data.pv1_totalgen_regional g JOIN grid.pv_station_weight w ON w.utility = g.utility AND w.w_grid IS NOT NULL;
COMMENT ON VIEW grid.v_pv_generation_station IS
  'The owner''s area-hour series lab_data.pv1_totalgen_regional.totalgen_lowhi_mw times each station''s share, once per weight basis (pv1, grid). Fitted to OCCTO figures through the owner''s monthly k: FORBIDDEN to the estimating side (decision 0013, firewall). Every row says all stations of an area share one hourly shape (shape_assumption = area_uniform). Only totalgen_lowhi_mw is factorised; tokko is out, jika deferred (migrate_033).';

-- 4. the numbers the comparison is judged by, computed here and stored ---------------------------------------------
CREATE TABLE grid.pv_weight_report (
  utility  text             NOT NULL,
  item     text             NOT NULL,
  value    double precision,
  note     text,
  PRIMARY KEY (utility, item)
);
COMMENT ON TABLE grid.pv_weight_report IS
  'Per utility area: stations on both sides, on the grid side only and on the pv1 side only, the weight mass left unmatched on each side, the total-variation distance and Pearson correlation of the two share vectors on the matched stations (renormalised), the sum of each basis'' shares (1), and the largest gap between the view and the owner''s series over all area-hours. Reported, not bounded: the comparison is the finding. Derived from the owner''s weights, so as restricted as they are (migrate_033).';

INSERT INTO grid.pv_weight_report (utility, item, value, note)
SELECT utility, item, value, note FROM (
  SELECT utility, 'n_both' AS item, count(*) FILTER (WHERE side = 'both')::double precision AS value, 'stations with a share on both bases' AS note FROM grid.pv_station_weight GROUP BY 1
  UNION ALL SELECT utility, 'n_grid_only', count(*) FILTER (WHERE side = 'grid_only'), 'stations with a grid share and none in the owner''s table' FROM grid.pv_station_weight GROUP BY 1
  UNION ALL SELECT utility, 'n_pv1_only', count(*) FILTER (WHERE side = 'pv1_only'), 'stations in the owner''s table and none on the grid' FROM grid.pv_station_weight GROUP BY 1
  UNION ALL SELECT utility, 'grid_mass_unmatched', coalesce(sum(w_grid) FILTER (WHERE side = 'grid_only'), 0), 'share of the area''s grid weight on stations the owner''s table lacks' FROM grid.pv_station_weight GROUP BY 1
  UNION ALL SELECT utility, 'pv1_mass_unmatched', coalesce(sum(w_pv1) FILTER (WHERE side = 'pv1_only'), 0), 'share of the area''s owner weight on stations the grid lacks' FROM grid.pv_station_weight GROUP BY 1
  UNION ALL SELECT utility, 'sum_w_grid', sum(w_grid), 'must be 1' FROM grid.pv_station_weight GROUP BY 1
  UNION ALL SELECT utility, 'sum_w_pv1', sum(w_pv1), 'must be 1' FROM grid.pv_station_weight GROUP BY 1
  UNION ALL SELECT m.utility, 'tv_distance',
         0.5 * sum(abs(m.w_grid / m.sg - m.w_pv1 / m.sp)),
         'total variation between the two share vectors on the matched stations, each renormalised (0 identical, 1 disjoint)'
    FROM (SELECT utility, w_grid, w_pv1, sum(w_grid) OVER (PARTITION BY utility) AS sg, sum(w_pv1) OVER (PARTITION BY utility) AS sp
            FROM grid.pv_station_weight WHERE side = 'both') m
   WHERE m.sg > 0 AND m.sp > 0 GROUP BY m.utility
  UNION ALL SELECT utility, 'pearson', corr(w_grid, w_pv1), 'correlation of the matched shares' FROM grid.pv_station_weight WHERE side = 'both' GROUP BY 1
) r;

-- 5. guards: fail, do not report ------------------------------------------------------------------------------------
DO $$
DECLARE bad text; gap double precision;
BEGIN
  SELECT string_agg(utility || ':' || item, ', ') INTO bad
    FROM grid.pv_weight_report WHERE item IN ('sum_w_grid', 'sum_w_pv1') AND abs(value - 1) > 1e-9;
  IF bad IS NOT NULL THEN RAISE EXCEPTION 'migrate_033: shares do not sum to 1 in %', bad; END IF;
  SELECT string_agg(g.utility, ', ') INTO bad
    FROM (SELECT DISTINCT utility FROM lab_data.pv1_totalgen_regional) g
    LEFT JOIN (SELECT DISTINCT utility FROM grid.pv_station_weight WHERE w_pv1 IS NOT NULL) w USING (utility) WHERE w.utility IS NULL;
  IF bad IS NOT NULL THEN RAISE EXCEPTION 'migrate_033: areas of the owner''s series with no station share: %', bad; END IF;
  SELECT max(abs(s.totalgen_lowhi_mw - v.sum_mw)) INTO gap
    FROM lab_data.pv1_totalgen_regional s
    JOIN (SELECT utility, ts, sum(mw) AS sum_mw FROM grid.v_pv_generation_station WHERE weight_basis = 'pv1' GROUP BY 1, 2) v
      USING (utility, ts);
  IF gap IS NULL OR gap > 1e-6 THEN RAISE EXCEPTION 'migrate_033: the view does not reproduce the owner''s series (largest gap % MW)', gap; END IF;
  INSERT INTO grid.pv_weight_report (utility, item, value, note)
  VALUES ('ALL', 'max_gap_mw_pv1', gap, 'largest |owner area series - sum of the view over stations| over all area-hours, basis pv1');
END $$;

-- 6. grants: the convention of decision 0003 (both agent roles read the grid schema); the firewall is C17's --------
REVOKE ALL ON grid.pv_cell_weight, grid.pv_station_weight, grid.pv_weight_report, grid.v_pv_generation_station FROM PUBLIC;
GRANT SELECT ON grid.pv_cell_weight, grid.pv_station_weight, grid.pv_weight_report, grid.v_pv_generation_station
  TO pgdt_estimation, pgdt_platform;

DO $$
DECLARE t text; writers text;
BEGIN
  FOREACH t IN ARRAY ARRAY['grid.pv_cell_weight', 'grid.pv_station_weight', 'grid.pv_weight_report', 'grid.v_pv_generation_station']
  LOOP
    SELECT string_agg(DISTINCT a.grantee::regrole::text || ':' || a.privilege_type, ' ') INTO writers
      FROM pg_class c, aclexplode(c.relacl) a
     WHERE c.oid = t::regclass AND a.grantee <> c.relowner AND a.privilege_type IN ('INSERT', 'UPDATE', 'DELETE', 'TRUNCATE');
    IF writers IS NOT NULL THEN
      RAISE EXCEPTION 'migrate_033: % grants a write to someone other than its owner: %', t, writers;
    END IF;
  END LOOP;
END $$;

-- 7. the catalog: the marked objects are evaluation_only (FORBIDDEN in governance/firewall_scope.py) ----------------
INSERT INTO metadata.table_catalog (schema_name, table_name, description, source, sensitivity, owner, usage)
VALUES
  ('grid', 'pv_cell_weight', 'A 500 m cell''s share of its utility area''s PV capacity (public FIT data only). A comparison table.', 'migrate_033', 'public', 'platform', 'reference'),
  ('grid', 'pv_station_weight', 'Station shares of the area''s PV on the owner''s basis (pv1) and the grid basis, with the uniform-shape caveat in every row. Carries the owner''s fitted values: not for the estimating side.', 'migrate_033', 'lab', 'platform', 'evaluation_only'),
  ('grid', 'pv_weight_report', 'The comparison of the two share bases per utility area (matched, one-sided, mass, distance, correlation).', 'migrate_033', 'lab', 'platform', 'evaluation_only'),
  ('grid', 'v_pv_generation_station', 'The owner''s area-hour PV series times station shares, both bases. Fitted to OCCTO figures: not for the estimating side.', 'migrate_033', 'lab', 'platform', 'evaluation_only'),
  ('lab_data', 'pv1_totalgen_regional', 'pv1 area-hour PV series, fitted to OCCTO area figures (decision 0013).', 'migrate_033', 'lab', 'platform', 'evaluation_only'),
  ('lab_data', 'pv1_k_monthly', 'pv1 monthly k per area: the OCCTO fit itself (decision 0013).', 'migrate_033', 'lab', 'platform', 'evaluation_only'),
  ('lab_data', 'pv1_haihen_capacity', 'pv1 station table: DC and AC capacity and pv_avg_mw, the fitted area mean shared by DC (decision 0013).', 'migrate_033', 'lab', 'platform', 'evaluation_only'),
  ('lab_data', 'pv1_accuracy', 'pv1 accuracy per area (annual bias, monthly MAPE, hourly R2) against the potential output of the examiner statistic, and the k range (decision 0013).', 'migrate_033', 'lab', 'platform', 'evaluation_only'),
  ('lab_data', 'pv_estimation_run', 'The PV run register. Its metrics carry hourly R2 and k means against the potential output, and a truth-table caveat; its params a k_fit_truth: the fit to the examiner basis is recorded here (decision 0013).', 'migrate_033', 'lab', 'platform', 'evaluation_only')
-- Sensitivity is set to `lab` as well as usage. A table fitted to an examiner statistic (OCCTO area figures) is not plain
-- public data: the source figures are public, but the fitted result is the lab's own derived work and reveals what it was
-- fitted to. Existing rows that said `public` are brought into line with the derived objects built from them.
ON CONFLICT (schema_name, table_name) DO UPDATE
  SET usage = EXCLUDED.usage, sensitivity = EXCLUDED.sensitivity, updated_at = now();

DO $$
DECLARE n int;
BEGIN
  SELECT count(*) INTO n FROM metadata.table_catalog
   WHERE (schema_name = 'grid' AND table_name IN ('pv_cell_weight', 'pv_station_weight', 'pv_weight_report', 'v_pv_generation_station'))
      OR (schema_name = 'lab_data' AND table_name IN ('pv1_totalgen_regional', 'pv1_k_monthly', 'pv1_haihen_capacity', 'pv1_accuracy', 'pv_estimation_run'));
  IF n <> 9 THEN RAISE EXCEPTION 'migrate_033: expected 9 catalog rows, found %', n; END IF;
  RAISE NOTICE 'migrate_033: pv weights on two bases, the generation view, 9 catalog rows (8 evaluation_only)';
END $$;

COMMIT;
