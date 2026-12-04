-- migrate_022: drop two staging leftovers that their builders recreate on demand (IWA-94, 2026-09-12)
--
-- Why. layering.yaml defines staging as "intermediate tables, safe to drop". Four
-- leftovers were reviewed on IWA-94. Two of them are caches that nothing else reads,
-- and the project lead approved dropping those two (2026-09-11):
--   staging._pref_simpl      47 rows, 8.6 MB. Simplified prefecture outlines, used by
--                            dt/foundation/build_mesh_grid_national.py as an
--                            ST_Intersects filter. That script creates it when missing.
--   staging.pv_mesh_hh_bak   176,644 rows, 7.7 MB. The household-based pv_res_kw that
--                            dt/foundation/build_pv_mesh_dasymetric.py snapshots before
--                            it overwrites public_data.pv_mesh_1km, and reads only for its
--                            own before/after printout. That script recreates it on every run.
-- The other two stay: staging.fit_city_xwalk has no generator anywhere, and
-- staging.fit_pv_city_solar is read by build_national_studio between runs.
--
-- Nothing else reads them.
--   - No view or rule depends on either. The block below refuses to drop if one does,
--     and the drop has no CASCADE, so a dependency stops it twice over.
--   - In code, the only references are the two builders above (git grep, 2026-09-12;
--     lab_database has none). governance/firewall_scope.py declares both with their
--     builder as producer, which stays true after the drop.
--
-- Reversal.
--   staging._pref_simpl: run build_mesh_grid_national.py, or by hand:
--     CREATE TABLE staging._pref_simpl AS
--       SELECT pref_name, ST_SimplifyPreserveTopology(ST_Union(geom),0.003) g
--       FROM public_data.admin_boundaries GROUP BY pref_name;
--     CREATE INDEX ON staging._pref_simpl USING gist(g);
--   staging.pv_mesh_hh_bak: its rows are the old household-based allocation, which
--     public_data.pv_mesh_1km no longer holds, so rebuilding it from pv_mesh_1km would
--     give different values. Restore it from the backup series instead. Each nightly
--     run dumps the whole of lab_database, staging included. The archive taken for
--     this drop is lab_database_20260912_101009.7z (D:\backup\lab_database,
--     1,978,707,460 bytes, 2026-09-12 10:14; confirmed on IWA-94 to hold both tables).
--     Decrypt it, then:
--       pg_restore -d lab_database -n staging -t pv_mesh_hh_bak <dump>

DO $$
DECLARE
  dependents text;
BEGIN
  SELECT string_agg(DISTINCT v.oid::regclass::text, ', ')
    INTO dependents
    FROM pg_depend d
    JOIN pg_rewrite r ON r.oid = d.objid
    JOIN pg_class v ON v.oid = r.ev_class
   WHERE d.refobjid IN (to_regclass('staging._pref_simpl'), to_regclass('staging.pv_mesh_hh_bak'))
     AND v.oid NOT IN (to_regclass('staging._pref_simpl'), to_regclass('staging.pv_mesh_hh_bak'));
  IF dependents IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_022: % depend on staging._pref_simpl or staging.pv_mesh_hh_bak; nothing dropped',
                    dependents;
  END IF;
END $$;

DROP TABLE IF EXISTS staging._pref_simpl;
DROP TABLE IF EXISTS staging.pv_mesh_hh_bak;
