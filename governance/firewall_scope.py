#!/usr/bin/env python3
"""The reachability analysis of the validation firewall: what contract C17 runs.

It enforces discipline 1 of CLAUDE.md ("validation data is the answer key") by machine rather than by prose.
Only the LT ground truth has an access layer, `public_data.flow_estimation_input` (a view that cuts it off with
is_lt_truth), and contract C1 checks at all times that none of it leaks in. EGC, METI and OCCTO had **no
equivalent: the ban was prose only**, and when it was broken a person caught it, not a machine. This module is
that machine.

## The key point of the design: the reachable set cannot be taken from imports alone

At handover the estimating side was sized as "the import closure from the entry points". Measured, that
closure was **two modules** (`persist_stage2_fy2024` -> `stage2_engine`), and `p0_phantom_lf`, which does the
TEPCO calibration, was not in it: the engine receives the calibration's results **as files, not by import**
(`artifacts/out/station_levels_v6.csv` and others).

    dt/engine/estimate/v6_5/engine.py, station_levels():   pd.read_csv(_require(".../station_levels_v6.csv", ...))
                                                                                 ^ p0_phantom_lf sits behind this file

A checker that looks only at imports therefore **misses the very path validation data flows along**. A new
coefficient generator that injected METI would go unseen. The reachable set is the union of two paths:

    reachable set = (1) the import closure from the entry points  U  (2) the producers of the engine's required inputs (provenance ancestors)

(2) is not discovered automatically: a person declares it in `ARTIFACT_PROVENANCE`. Two reasons: telling the
producer of a file automatically is unreliable (some code puts the path in a variable before writing), and
**making every new required input declare its provenance** is the point. C17b fails an undeclared required input.

## A permission table, not a ban

Legitimate reads of a validation source inside the closure exist. Tokyo is the calibration area, and
calibrating coefficients there from ground truth and handing **only the coefficients** to the other areas is
what discipline 1 allows (it forbids putting ground truth into the estimate outside the calibration area). So
the rule is not "fail on any read": **the existing exceptions are written down and frozen, and everything else
fails**. A path that is not in the permission table fails.

Usage:
  python governance/firewall_scope.py          # print the reachable set and the verdict (for a person to read)
  from firewall_scope import audit          # called by the contract
"""
import ast
import copy
import fnmatch
import functools
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]

# ── Entry points of the main estimate ─────────────────────────────
#   Steps 1 and 2 of the README's run order. Step 3 onwards (stage2_monthly_blend) is the validation side, so it is not an entry.
ENTRY = [
    "pipelines/persist_stage2_fy2024.py",          # 1. estimate and write to the single source of truth
    "pipelines/sync_canonical.py",                 # 2. project into the canonical layer
]


# Registered engines are on the estimating side (decision 0034, #792). Persist calls the engine through the registry, so no static import reaches the engine any more: the
# entry set must come from the registry, or the checker narrows to whatever else happens to import the engine, which is the failure of 2026-08-01 (reach 8 -> 3, "0 violations").
# `registered_engine_modules()` is read at audit time from conf/model/engines/*.yaml: for each engine its entry-point module and the estimation package it runs.
def _load_registry():
    import sys
    if str(ROOT) not in sys.path:
        sys.path.append(str(ROOT))      # last: a module at the root of the tree being audited cannot shadow an installed one
    from dt.engine import registry
    here = pathlib.Path(sys.modules["dt"].__file__).resolve()
    if ROOT.resolve() not in here.parents:      # an installed dt (an editable dev venv) won over the tree's own: both runs would compare one registry with itself
        raise RuntimeError(f"the dt package imported is {here}, not the one under {ROOT}: the registry of the tree being audited was not read; fail closed")
    return registry.load()


def registered_engine_modules():
    """(module names, problems). A registry that cannot be read, or is empty, is a problem, never an empty set."""
    try:
        entries = _load_registry()
    except Exception as e:                                   # RegistryError, or a registry that does not import: the checker must say so
        return [], [f"engine registry: {type(e).__name__}: {e}"]
    mods = []
    for e in entries:
        mods += [e["entry_point"].partition(":")[0], e["module"]]
    return mods, []

# ── Validation-only sources (the estimating side must not read them) ──────
#   Step 0, the information cut-off. Both ground truth and examiner statistics. Taken from the tables that exist in the database (queried 2026-07-31).
FORBIDDEN = {
    "validation.flow_lt_truth":          "LT ground truth (measured flows)",
    "validation.lt_truth_ts":            "LT ground truth (time series)",
    "validation.tepco_bank_fy2024":      "TEPCO bank ground truth",
    "validation.tepco_bank_fy2024_full": "TEPCO bank ground truth (all rows)",
    "validation.tepco_lt_scalar":        "LT ground truth (scalars, paired with predictions)",
    "validation.truth_completeness":     "ground-truth coverage metadata (reveals which stations have an answer key)",
    "public_data.area_demand_by_voltage": "EGC area demand by voltage (examiner statistic)",
    "public_data.meti_demand_stats":      "METI municipal demand 6-1/6-2 (examiner statistic)",
    "public_data.occto_supply_demand":    "OCCTO area supply-demand results (examiner statistic)",
    "raw_data.occto_area_demand":         "OCCTO area demand (the ingested source table)",
    # decision 0020 (migrate_028): a base table that holds the answer key among other rows is `source`
    # in the catalog and is forbidden here; the estimating side reaches its other rows only through
    # public_data.flow_estimation_input. The membership and its rules name every device that has an
    # answer key, so they are forbidden too.
    "public_data.flow_measured":          "base table of measured flows (holds the answer key among its rows; the estimating side reads only flow_estimation_input)",
    "validation.flow_truth_membership":   "the devices that are answer keys (reveals which devices have one)",
    "validation.flow_truth_rule":         "how the answer key is chosen (per area)",
    # decision 0013 (migrate_033): the owner's integrated pv1 method fits a monthly k to OCCTO area figures
    # (examiner statistics), so its generation series, its fitted station table, and everything built from them
    # carry fitted values. The estimating side must not read them: if the owner's output ever becomes an engine
    # input, that is a separate decision (0013) and this list is where it would have to be argued.
    "lab_data.pv1_totalgen_regional":     "pv1 area generation series (fitted to OCCTO figures: examiner statistic)",
    "lab_data.pv1_k_monthly":             "pv1 monthly k (the OCCTO fit itself)",
    "lab_data.pv1_accuracy":              "pv1 accuracy against the potential output of the examiner statistic (bias, MAPE, R2) and the k range",
    "lab_data.pv_estimation_run":         "the PV run register: its metrics carry hourly R2, k means and a truth-table caveat, its params a k_fit_truth "
                                          "(keys read 2026-10-08, values not read)",
    "lab_data.pv1_haihen_capacity":       "pv1 station table (pv_avg_mw = the fitted area mean shared by DC)",
    "grid.pv_station_weight":             "station shares on the owner's basis (built from pv1_haihen_capacity)",
    "grid.pv_weight_report":              "comparison of the owner's shares with the grid's (derived from pv_station_weight)",
    "grid.v_pv_generation_station":       "factorised pv1 generation per station-hour (owner's fitted series x shares)",
}

# A FORBIDDEN entry whose table is created by a migration that is not applied yet. The entry is ACTIVE at once for
# the source scan (audit() reads module text, not the database); only the C31 comparison with the catalog and the
# existence check wait, and they wait on the MIGRATION, not on the table: pending while that version is absent from
# metadata.schema_migrations, strict once it is applied. An entry with no tag must exist at once. (The Lead's
# ruling on #b1: "pending while the table is missing" would turn a typo in an entry into a permanent silent pass.)
PENDING_MIGRATION = {
    "grid.pv_station_weight":       "033",
    "grid.pv_weight_report":        "033",
    "grid.v_pv_generation_station": "033",
}
# The lab_data.pv1_* tables exist already; their catalog rows (usage evaluation_only or source) arrive with 033.
PENDING_CATALOG = {
    "lab_data.pv1_totalgen_regional": "033",
    "lab_data.pv1_k_monthly":         "033",
    "lab_data.pv1_accuracy":          "033",
    "lab_data.pv_estimation_run":     "033",
    "lab_data.pv1_haihen_capacity":   "033",
}


def pending_split(applied, exists):
    """Split FORBIDDEN for C31. `applied`: migration versions in schema_migrations. `exists`: the set of FORBIDDEN
    names that exist in the database. Returns (compare, pending, problems):
      compare   the names the catalog must equal;
      pending   (name, version) not yet binding;
      problems  untagged names that do not exist, tagged names whose migration is applied but that do not exist,
                tags that name nothing in FORBIDDEN, and tags that are not a version string."""
    problems, pending, compare = [], [], set()
    for tag_map, _kind in ((PENDING_MIGRATION, "table"), (PENDING_CATALOG, "catalog")):
        for name, ver in tag_map.items():
            if name not in FORBIDDEN:
                problems.append(f"{name}: tagged for {ver} but not in FORBIDDEN")
            if not (isinstance(ver, str) and ver.isdigit() and len(ver) == 3):
                problems.append(f"{name}: tag {ver!r} is not a migration version")
    for name in sorted(FORBIDDEN):
        tbl_ver = PENDING_MIGRATION.get(name)
        cat_ver = PENDING_CATALOG.get(name)
        if tbl_ver is not None and tbl_ver not in applied:
            pending.append((name, tbl_ver))
            continue
        if name not in exists:
            problems.append(f"{name}: does not exist" + (f" although migrate_{tbl_ver} is applied" if tbl_ver else " and has no pending tag"))
        if cat_ver is not None and cat_ver not in applied:
            pending.append((name, cat_ver))
            continue
        compare.add(name)
    return compare, pending, problems

# ── In a validation schema, but not an answer key ─────────────────────
#   Forbidding these would dilute the permission table and bury the real exceptions. Each is left out after its columns were checked in the database.
NOT_TRUTH = {
    # Four columns (utility, kind, src_name, key). A name-normalisation bridge that holds no measured value,
    # and the very bridge CLAUDE.md names for the station-count ladder.
    "validation.station_key_map": "name-normalisation bridge (no measured values; the ladder's bridge named in CLAUDE.md)",
    # The model to follow: an access layer that cuts off LT ground truth with is_lt_truth. Contract C1 checks at all times that none leaks in.
    "public_data.flow_estimation_input": "access layer with truth cut off (guarded by contract C1)",
}

# ── Required inputs of the engine and others, and their provenance ─────
#   The value is the producer's module name (a stem under analysis). An input whose producer is not in this
#   repository gets None and a reason. None does not mean "let it through unknown": it means "the absence is
#   declared, where it can be seen". C17b fails what is **undeclared** (a declared absence does not fail).
#
#   ★An input may have **several producers** (corrected 2026-07-31). The first version assumed one artifact,
#     one producer, but station_levels_v6.csv was a **chain**: p0_phantom_lf wrote it, then
#     apply_okinawa_official_load overwrote the Okinawa rows. With one producer declared, the later writer
#     stayed outside the reachable set and its reads of validation sources were a blind spot (and were in fact
#     missed). List every producer.
ARTIFACT_PROVENANCE = {
    # ★2026-08-01: back to one producer, p0_phantom_lf. apply_okinawa_official_load used to overwrite the
    #   Okinawa rows, but its conversion factor came from OCCTO (an examiner statistic); C17a caught it, and
    #   the professor's ruling retired it together with its anchor (docs/REJECTED.md). The script now calls
    #   sys.exit at its top. If the chain comes back, add the producer here (otherwise it is a blind spot).
    "artifacts/out/station_levels_v6.csv":       ("p0_phantom_lf",
                                                         "step 2, station level (capacity x LF_real x PLOAD_SCALE x loading probability)"),
    "artifacts/out/hourshape_factor_tepco.json": ("p7_hourshape_tepco", "step 8, hour-of-day correction (TEPCO z2 only)"),
    "artifacts/out/tepco_edges_raw.csv":         ("tepco_amatrix_build", "edge table of the residual method (A matrix v1)"),
    # stage2_monthly_blind.csv and stage2_blend_validation.csv were retired here on 2026-09-12
    #   (IWA-79, #27): persist no longer copies the monthly validation aggregate into its run
    #   record, so nothing the estimate reaches reads either file. A literal path to either
    #   file (`artifacts/out/...`, as _ART_RE matches it) in a module the closure reaches now
    #   fails as undeclared; a path assembled from parts is not seen (IWA-108). Self-test 9
    #   checks that stage2_monthly_blend stays out of the closure.
    # ↓ Frozen recorded inputs (IWA-83). No generator survives, in the repository or the archive.
    #   Estimation's decision (2026-09-11): regenerating either is a challenger under the experiment
    #   protocol (its own hypothesis ticket, scored by the validator, adopted only by the project
    #   lead), not a provenance fix, because a regenerated file changes the estimate.
    #   Their bytes are pinned in artifacts/golden/fy2024.json (inputs_sha256), which
    #   `golden.py --check` compares in CI, so an edit to either file fails the gate.
    "artifacts/out/national_verdict_v5.csv":     (None,
        "frozen (IWA-83); regenerating is a challenger under the experiment protocol. The area "
        "load-factor adjustment lf_adj, committed at archive 4b32fcb (2026-07-17); its generator "
        "was never saved. lf_adj = -0.130 - 0.013*manu_share + 0.0801*ln(hh_per_cap), scaled so "
        "TEPCO equals its own; coefficients fitted on TEPCO truth (1,116 stations, calibration area)"),
    "artifacts/out/monthly_factor_tepco.json":   (None,
        "frozen (IWA-83); regenerating is a challenger under the experiment protocol. Twelve "
        "monthly factors for TEPCO z2 only, aggregate-weighted, calibrated on TEPCO truth "
        "(calibration area); added at archive 89f7a17 (2026-07-18); its generator was never saved"),
    # ↓ An aggregate of published FIT figures. Pinned in the golden record the same way.
    "artifacts/fit/fit_regional_capacity_202409.csv": (None,
        "FIT AC capacity by size band per area, end of 2024-09 (IWA-83). Its builder is in the "
        "repository (dt/foundation/build_fit_regional.py) but cannot run: its input, the FIT B "
        "table fitb_202409.xlsx, is in neither the repository nor the archive (searched 2026-09-12)"),
    # ↓ **Absent on purpose**, after the transfer to other areas failed its gate. The engine treats the absence as canonical.
    "artifacts/out/monthly_factor_dd.json":      ("dd_monthly_factor", "step 8, monthly correction, degree-day version (transfer failed its gate; absent on purpose)"),
    # ↓ Products of the closure itself. Written, not read, but declared as paths so the undeclared check has no hole.
    #   (The static scan does not tell a read from a write. Giving up on that and **declaring everything** is the fail-closed choice.)
    "artifacts/out/persist_stage2_summary.csv":  ("persist_stage2_fy2024", "run record of the persist step (a product of the main estimate)"),
    "artifacts/out/national_verdict_v6.csv":     ("p0_phantom_lf", "capture check per area (for reports; the ratio to EGC goes here)"),
    "artifacts/out/dd_gate_report.csv":          ("dd_monthly_factor", "pass or fail of the degree-day transfer (the result of the pre-registered criterion)"),
    "artifacts/out/p7_gate_report.txt":          ("p7_hourshape_tepco", "pass or fail of the step 8 hour-of-day correction"),
}

# ── Tables the closure reads, and what fills them (IWA-83, 2026-09-11) ───────────
#   The engine takes its PV profile and the curtailment it subtracts from database
#   tables, not files. The artifact rule above follows files back to their
#   producers; nothing followed a table. A producer that put an examiner statistic
#   into a table the engine reads was out of sight, and so was a table whose
#   producer had been lost (lab_data.pv_regional_gen: its code existed only in the
#   archive). Every table the closure reads, directly or through a producer, is
#   declared here, and scope() follows each producer the way it follows artifacts.
#
#   A producer is one of:
#     "module"                  a module in this repository; it joins the closure,
#                               so C17a sees what it reads
#     "db/migrate_....sql"      a migration in this repository (a view); must exist
#     "dbt:<model>"             a model of the dbt project (dbt/models/<model>.sql); it joins
#                               the closure and is followed like a module: what its source()
#                               calls resolve to, the models it ref()s (see _dbt_reads)
#     "lab_database:<path>"     the lab_database repository; recorded, not followed
#     None                      nothing known anywhere; the reason says what is missing
#   A tuple lists several. C17b fails on a table read without a declaration, and on
#   a declaration that names a module, a dbt model or a migration that does not exist.
_SYSCAPA = ("a published available-capacity list (IWA-95). Its loader is step 1 of the archive's legacy "
            "ingest_<area>_official_roster.py, ported unchanged; its check mode rebuilds the table from "
            "the published files in data/ row for row. The legacy scripts' direct register edits are "
            "not ported: build_canonical_roster builds the register from these tables")
TABLE_PROVENANCE = {
    # ── read by the engine and the calibration path ──
    "lab_data.estimated_demand": ("persist_stage2_fy2024",
        "the estimate, the single source of truth"),
    "lab_data.estimated_demand_fy2024": (("persist_stage2_fy2024", "db/migrate_008_year_agnostic_demand.sql"),
        "the FY2024 name of the estimate, kept for compatibility (migrate_008 made the table year-agnostic)"),
    # ── the run registry, read by persist through dt.registry.runs (IWA-79, PR #27) ──
    "exp_estimation.estimated_demand": ("persist_stage2_fy2024",
        "trial runs' rows (DT_RUN_PREFIX=trial_...); persist writes them and reads back the row count"),
    "lab_data.champion": ("dt.registry.runs",
        "each area's champion run; changed only by runs.promote(), which stays with the project lead"),
    "lab_data.run_registration": ("dt.registry.runs", "the append-only registration log (migrate_019)"),
    "lab_data.run_input": ("dt.registry.runs", "the inputs of each registration (migrate_019)"),
    "lab_data.estimation_run": ("persist_stage2_fy2024",
        "the published run records, written by persist. t2_capture_pct is written afterwards by dt/validate/publish_capture.py, on the validation side, and no estimate reads it (issue #1751)"),
    "lab_data.latest_ingestion": ("db/migrate_023_latest_ingestion_view.sql",
        "the latest successful load per table: four columns of metadata.raw_ingestion, as a view"),
    "lab_data.substation_master": (("build_canonical_roster", "build_capacity_crosswalk",
                                    "ingest_kansai_official_roster", "p4_hokuriku_repair"),
        "the substation register (6,378 distribution substations); lab_database's etl also updates it"),
    "lab_data.pv_regional_gen": ("compute_pv_regional_fy2024",
        "hourly potential PV per area, the engine's PV profile. Its generator, recovered byte for byte "
        "(IWA-83), reads FIT capacity by municipality, the MSM weather and the municipal centroids. Named here "
        "so that C17 walks the chain behind the engine's PV profile: until now this entry was None and the "
        "chain was outside the closure"),
    # ↓ read by compute_pv_regional_fy2024, which joins the closure as the producer above
    "canonical.admin_city_simplified": ("build_admin_simplified",
        "municipal boundaries, simplified, from which compute_pv_regional_fy2024 takes each municipality's centroid"),
    "public_data.msm_site": ("db/migrate_009_msm_site.sql",
        "the MSM weather sites (cite, lat, lon, area code); created and filled by migrate_009"),
    "public_data.msm_weather": ("etl_msm_gpv",
        "MSM hourly weather (temperature, shortwave radiation) per site, loaded by dt/ingest/etl_msm_gpv.py"),
    "lab_data.pv1_fit_muni_capacity": (None,
        "FIT table B AC capacity by municipality and size band, with the utility each municipality was assigned "
        "to. Loaded by the archive's persist_pv1_inputs.py, which is OUTSIDE this repository, from "
        "dt/foundation/build_fit_regional.py's output (FIT B table fitb_202409.xlsx, itself in neither the "
        "repository nor the archive). Checked 2026-10-08 against the stored labels (1,789 rows): identical to "
        "build_fit_regional.py's own prefecture table and exceptions on every row; no examiner statistic "
        "supplies the label"),
    "public_data.pv_curtailment_fy2024": (None,
        "curtailment from the utilities' area supply-demand files. Its producer (extract_curtail.py, "
        "persist_pv1_inputs.py) is only in the archive. Allowed by decision 0006, pinned to the "
        "curtailment column; brought in once that record merges"),
    "public_data.flow_estimation_input": ("db/migrate_004_kyushu_datefix.sql",
        "the access view that masks LT truth (contract C1)"),
    "canonical.haihen_roster": ("build_canonical_roster",
        "the canonical roster of distribution substations (not the register, which is lab_data.substation_master)"),
    "canonical.mesh_substation_allocation": (("build_mesh_allocation_v2", "p4_hokuriku_repair"),
        "mesh-to-substation allocation; p4_hokuriku_repair's one-off repair survives only here"),
    "canonical.substation_pv": ("dbt:substation_pv",
        "PV per substation: since migrate_070 a view over the dbt model substation_pv, its one writer"),
    "public_data.census_mesh_1km": ("ingest_census_mesh_national", "e-Stat census, 1 km mesh"),
    "public_data.econ_census_mesh_1km": ("ingest_econ_mesh_national", "e-Stat economic census, 1 km mesh"),
    # ── read by sync_canonical ──
    "canonical.demand": ("sync_canonical", "the canonical projection; written and read back by sync_canonical"),
    "canonical.node": ("sync_canonical", "canonical nodes; written and read back by sync_canonical"),
    "staging._t1_tmp": ("sync_canonical", "sync_canonical's own scratch table"),
    "validation.station_key_map": ("sync_canonical",
        "the naming bridge. sync_canonical completes it (a layering.yaml exception); no measurements"),
    # ── read by the producers above, so reached through them ──
    "canonical.mesh_city_map": ("dbt:mesh_city_map",
        "mesh-to-municipality map: since migrate_066 a view over the dbt model mesh_city_map, its one writer"),
    "canonical.mesh_grid": ("build_mesh_grid_national", "the national 1 km mesh grid"),
    "public_data._xw": ("build_capacity_crosswalk", "the crosswalk builder's working table"),
    "public_data.census_dwelling_mesh_1km": ("ingest_dwelling_mesh", "e-Stat detached-house counts, 1 km mesh"),
    "public_data.chugoku_syscapa": ("ingest_chugoku_syscapa", "Chugoku's published free-capacity list"),
    "public_data.fit_setsubi_pv": ("ingest_fit_setsubi_national", "FIT per-installation certifications (PV)"),
    "public_data.haihen_capacity": (("build_capacity_crosswalk", "ingest_chugoku_capacity",
                                     "ingest_chugoku_syscapa", "ingest_matsuo_capacity"),
        "published substation capacities"),
    "public_data.isj_chomoku": ("build_isj_chomoku", "ISJ address points, town level"),
    "public_data.isj_city": ("build_isj_chomoku", "ISJ address points, municipality level"),
    "public_data.official_haihen_roster": ("ingest_kansai_official_roster", "Kansai's official substation roster"),
    "public_data.pv_com_mesh_1km": ("build_pv_com_mesh", "non-residential PV by 1 km mesh"),
    "public_data.pv_mesh_1km": ("dbt:pv_mesh_1km",
        "residential PV by 1 km mesh: since migrate_066 a view over the dbt model pv_mesh_1km, its one writer"),
    "public_data.tepco_yosochoryu_line": ("ingest_tepco_yosochoryu", "TEPCO's forecast flow table, lines"),
    "public_data.tepco_yosochoryu_ss": ("ingest_tepco_yosochoryu", "TEPCO's forecast flow table, substations"),
    "staging._pref_simpl": ("build_mesh_grid_national", "a cache its builder recreates when missing (IWA-94)"),
    "staging.fit_pv_city_solar": ("dbt:fit_pv_city_solar",
        "FIT solar totals by municipality: since migrate_066 a view over the dbt model fit_pv_city_solar, its one writer (the map builder reads it)"),
    "public_data.admin_boundaries": ("lab_database:init/05_tables_public_data.sql",
        "N03 municipal boundaries, loaded by lab_database's etl (ogr2ogr)"),
    "public_data.mesh_population": ("lab_database:init/05_tables_public_data.sql",
        "e-Stat 500 m mesh population, loaded by lab_database's etl"),
    "public_data.fit_b_city": ("lab_database:etl/python/sources/fit_b_city.py",
        "FIT/FIP certifications by municipality"),
    "canonical.v_fit_city_xwalk": ("db/migrate_052_dbt_fit_city_and_census.sql",
        "every row and column of staging.fit_city_xwalk, the view dbt_runner reads it through (dbt/grants.yml views_by_migration "
        "'052'; C17 reads through it to staging.fit_city_xwalk)"),
    "staging.fit_city_xwalk": (None,
        "FIT name to municipality crosswalk. No generator here, in lab_database or in the archive (IWA-94): "
        "irreplaceable, so it must not be dropped"),
    "public_data.chubu_syscapa": ("ingest_official_syscapa", _SYSCAPA),
    "public_data.hokkaido_syscapa": ("ingest_official_syscapa", _SYSCAPA),
    "public_data.hokuriku_syscapa": ("ingest_official_syscapa", _SYSCAPA),
    "public_data.kyushu_syscapa": ("ingest_official_syscapa", _SYSCAPA),
    "public_data.okinawa_syscapa": ("ingest_official_syscapa", _SYSCAPA),
    "public_data.shikoku_syscapa": ("ingest_official_syscapa", _SYSCAPA),
    "public_data.tohoku_syscapa": ("ingest_official_syscapa", _SYSCAPA),
    # ── phase 1, decision 0019 §5.2 (IWA-154): the grid registry and its crosswalks. New
    #    producers, not a widening -- nothing in the estimating side's closure reads grid.*
    #    today, and nothing here touches ALLOW, ALLOW_FILES or PUBLICATION_READS. Each
    #    table is declared by what populates it (026 the registry, 027 two of the
    #    crosswalks; crosswalk_utility_area by its dbt model since migrate_069); a table
    #    with no declared producer would read as uncovered.
    #    governance/input_provenance_debt.txt's ratchet never grows, so none of these is
    #    a None producer.
    "grid.cell_500m": ("db/migrate_026_grid_registry.sql",
        "the JIS 500m half-mesh registry, tiled entirely in SQL from the integer lattice "
        "against canonical.substation_voronoi (grid.mesh_code_from_index + "
        "grid.mesh_bounds_sql) -- no file, no separate script"),
    "grid.crosswalk_substation": ("db/migrate_027_grid_crosswalks.sql",
        "area-weighted overlap of each grid cell with each substation's service-area polygon, "
        "computed in SQL from grid.cell_500m and canonical.substation_voronoi. It also READS "
        "validation.station_key_map (kind='master') and copies that table's key into "
        "station_key; station_key_map holds a naming bridge and no measured value, and the "
        "estimation role already reads it, so this is not a path for truth into the estimate"),
    "grid.crosswalk_municipality": ("db/migrate_027_grid_crosswalks.sql",
        "area-weighted overlap of each grid cell with public_data.admin_boundaries, in SQL"),
    "grid.crosswalk_utility_area": ("dbt:crosswalk_utility_area",
        "each cell's utility, the one with the largest overlap share in grid.crosswalk_substation: since migrate_069 a view over the dbt model crosswalk_utility_area, its one writer"),
}

# ── The permission table (what may read a validation source inside the closure) ──
#   ★This is a ledger of frozen exceptions. An addition states its reason and, against discipline 1, says
#     whether the read is inside the calibration area and whether only coefficients are handed on.
ALLOW = {
    "p0_phantom_lf": (
        {"validation.tepco_bank_fy2024_full", "public_data.area_demand_by_voltage"},
        "1. Ground truth: Tokyo is the calibration area. lambda (=0.406) and the loading probability are calibrated here, "
        "and **only the coefficients** go to the other areas. Discipline 1 forbids putting ground truth into the estimate "
        "outside the calibration area; this is not that. "
        "2. EGC: read only (checked in the code, 2026-07-31). `e=egc[U]` enters only the diagnostic ratios ratio_up/mid/lo, "
        "which go to national_verdict_v6.csv (for reports). station_levels_v6.csv, which the engine reads, is "
        "`cap x P(loaded) x lf_u` and does not contain e (p0_phantom_lf.py:160-163)."),
    "p7_hourshape_tepco": (
        {"validation.tepco_bank_fy2024_full", "validation.tepco_bank_fy2024"},
        "Generates the coefficients of the step 8 hour-of-day correction. It applies to TEPCO's z2 only and is not "
        "carried to other areas, where it makes the estimate worse (CLAUDE.md, the data traps). Calibration inside the calibration area."),
    "dd_monthly_factor": (
        {"validation.tepco_bank_fy2024_full", "validation.tepco_bank_fy2024",
         "validation.flow_lt_truth"},
        "Generates the coefficients of the step 8 monthly correction (degree-day version). 1. The TEPCO part is calibration "
        "inside the calibration area. 2. The ground truth of the other seven areas (validation.flow_lt_truth) was used "
        "**to judge whether the factor may be carried over**, and the answer was no. The engine also states that "
        "monthly_factor_dd.json does not exist, so the canonical case for the other areas is no factor "
        "(stage2_engine.py:362), and the file is indeed not in out/. This is a record of accepting a no from ground "
        "truth; nothing enters the estimate. ★A change that makes this path **adopt** a factor changes the premise "
        "of this permission: review the whole permission table."),
    # stage2_monthly_blend's entry (every forbidden table) was retired on 2026-09-12
    #   (IWA-79, #27). It existed because persist copied the blend's aggregate into the run
    #   record; #27 removed that, and the blend left the closure. A permission with no path
    #   behind it is one waiting to be reused, so it goes. Self-test 9 guards the absence.
}

# Artifact paths. ★2026-08-01, the second time the checker went blind: when Phase 7 moved the products from
#   analysis/ to artifacts/, the keys of ARTIFACT_PROVENANCE were updated but **this regex was not**. No
#   artifact path in the source was found any more, the provenance ancestors (five calibration modules) left
#   the closure, and the reach fell from 11 modules to 6. C17 still returned PASS: zero violations, because it
#   saw nothing. Only self-test 4 noticed. **On every move, fix both the keys and the search.**
_ART_RE = re.compile(r"(?:artifacts|analysis)/[\w./-]+\.(?:csv|json|txt)")

# ★2026-09-12 (IWA-108): _ART_RE sees only a path written out in one string. A path built
#   from parts was invisible: `ROOT / "artifacts" / "calibration"` in dt/registry/derived.py
#   leads to artifacts/calibration/v6_5.json, constants computed from TEPCO truth, and
#   nothing declared it. _assembled_paths() folds `/` and `+` joins, os.path.join,
#   Path(...)/joinpath and f-strings over string constants into paths, and scope() treats
#   them like literals. A complete path to a file must be in ARTIFACT_PROVENANCE; a
#   directory stem (no file extension, or a variable part after the constant run) must be
#   covered by ARTIFACT_PREFIXES.
#   docs/ holds outputs, not inputs, so a path under it is not followed to a producer; a
#   read of one must be declared in PUBLICATION_READS, pinned to the module that reads it.
#   data/ holds raw public sources pinned by data/MANIFEST.yaml; the exception is
#   FORBIDDEN_FILES, examiner files under data/, which audit() treats as it treats FORBIDDEN
#   tables. A bare root on its own (ROOT / "artifacts", used as a guard against writing
#   there, build_canonical_roster.py; ROOT / "data" in a data-root helper) names no input
#   and is skipped. A root followed by a variable part is not skipped, and neither is a
#   listing of a bare root (glob, rglob, iterdir, walk, os.listdir, os.scandir), which reads
#   everything under it (the project lead's ruling on #53, 2026-09-13).
#   Names (reviews of #53 and #58): every binding of a plain name in a module (`=`, an
#   annotated `=`, `:=`, `/=` and `+=`, at the top level or inside a function) is resolved
#   where the name is used, to a fixed point, both branches of an IfExp and every operand
#   of an `or` / `and` included. So
#   `OUT / "x.csv"`, `os.path.join(OUT, "x.csv")`, `Path(OUT, "x.csv")`, `OUT.joinpath("x.csv")`
#   and f"{OUT}/x.csv" are each checked as x.csv under every value OUT can have, file by file.
#   A name bound several times is checked against each of its values. A name's own values
#   count as paths only when it is used bare (passed to a function such as glob, listdir or
#   rmtree, opened, printed) or not at all; a bare directory must then have a prefix.
#   NOT SEEN, a known limit (IWA-108's follow-up ticket): str(OUT) + "…", `.with_name`,
#   `.format`, `%`, "/".join([...]), a leading `..`, file extensions other than csv, json and
#   txt in literals, a name from another module (`mod.OUT`, `from m import OUT`), attributes
#   and run-time objects (`cfg.OUT`), and a path built inside a function from its parameters.
#   Such a read is visible only through a literal path or a declaration.
_PATH_ROOTS = ("artifacts", "analysis")
_FILE_EXT = re.compile(r"\.[A-Za-z0-9]{1,5}$")
_DOC_RE = re.compile(r"(?<![\w./-])docs/[\w./-]+\.(?:csv|json|txt)")

# Publications the estimating side reads (IWA-108). A path under docs/ is not followed to
# its producer: the producer of a published figure reads the validation side by design
# (gen_key_numbers reads the accuracy tables), and following it would pull that side into
# the closure. Each read is declared here instead, pinned to the module that reads it and
# what it reads it for. Any other read under docs/ is undeclared. A new entry is a firewall
# exception, and so the project lead's (charter §5). The one entry was accepted by the
# project lead on 2026-09-13 (#53) as temporary: IWA-133 has `dt trail` read the run ids
# from the SSOT table instead, and then this entry is deleted.
PUBLICATION_READS = {
    "docs/key_numbers.json": ({"dt.registry.runs"},
        "`dt trail` prints the published figures' provenance (generated, ssot_table) beside a "
        "run, and nothing it reads reaches the estimate. The file also carries each area's "
        "capture ratio against an examiner statistic, which is why the read is pinned to this "
        "one module (runs.py:344, from #27)"),
}
_FORBIDDEN_ART_RE = re.compile(r"(?<![\w./-])artifacts/fit/out/[\w./*-]+")   # a forbidden file below artifacts/, written out
_DATA_RE = re.compile(r"(?<![\w./-])data/[\w./*-]+")   # not the tail of another path (metadata/, raw_data/)

ARTIFACT_PREFIXES = {
    "artifacts/calibration/": ("p0_phantom_lf",
        "derived constants (LF_REAL, PLOAD_SCALE) computed from TEPCO truth by the calibration "
        "(an ALLOW entry), recorded for provenance by dt.registry.derived and read back by dt.registry"),
    # Declared ahead of #27, which brings dt.registry.runs into the closure through persist:
    # runs.py and reproduce.py build ROOT / "artifacts" / "runs" / f"{run_id}.reproduce.json".
    # With the entry here, #27 and this PR merge cleanly in either order. Until #27 lands no
    # module in the closure builds this path, and a producer outside the index is skipped.
    "artifacts/runs/": ("dt.registry.reproduce",
        "each registered run's reproduction record, written by dt.registry.reproduce when "
        "persist registers a run, and read back by dt.registry.runs (`dt trail`)"),
}

# Files the estimating side must not read, like FORBIDDEN tables. A module in ALLOW_FILES
# may, for the listed prefixes, with its reason (decision 0006's curtailment exception
# goes here when its extractor is brought in, pinned to the curtailment column).
FORBIDDEN_FILES = {
    "data/_area_jukyu/": "the utilities' area supply-demand files (eria_jukyu): the family behind "
                         "public_data.occto_supply_demand, an examiner statistic",
    "data/tohoku/raw/eria_jukyu_*.csv": "Tohoku's area supply-demand file, the same family as "
                                        "data/_area_jukyu/ (dt.validate.t2_capture reads it; outside the closure)",
    "data/hokkaido/raw/area_jukyu.zip": "Hokkaido's area supply-demand archive, the same family as data/_area_jukyu/",
    "data/meti_demand/": "METI's municipal demand statistics 6-1/6-2, the files behind "
                         "public_data.meti_demand_stats, an examiner statistic (dt.calib.p3_meti_spatial "
                         "and dt.ingest.ingest_meti_fy2024 read them; neither is in the closure)",
    "data/electricity_survey/egc/": "EGC's electricity-trading report by voltage class, the files behind "
                                    "public_data.area_demand_by_voltage, an examiner statistic",
    # decision 0013: the owner's pv1 method fits a monthly k to OCCTO area figures; this file is its accuracy against
    # that basis (bias, MAPE, R2), the same content as lab_data.pv1_accuracy, which is FORBIDDEN in migrate_033.
    # Written by dt/foundation/pv1_national.py, outside the closure.
    "artifacts/fit/out/pv1_accuracy_fy2024.csv": "pv1 accuracy against the examiner basis (the file behind "
                                                 "lab_data.pv1_accuracy, fitted to OCCTO area figures)",
    # the other three outputs of the same method, behind the tables migrate_033 forbids (#198)
    "artifacts/fit/out/pv1_k_monthly_fy2024.csv": "pv1 monthly k, fitted to OCCTO area figures (the file behind "
                                                  "lab_data.pv1_k_monthly)",
    "artifacts/fit/out/pv1_totalgen_regional_fy2024.csv": "pv1 hourly area output with the fitted k (the file behind "
                                                          "lab_data.pv1_totalgen_regional)",
    "artifacts/fit/out/pv1_haihen_capacity_fy2024.csv": "pv1 station table with pv_avg_mw, the fitted area mean shared by DC "
                                                        "(the file behind lab_data.pv1_haihen_capacity)",
}
ALLOW_FILES = {}


_MAX_ALTS = 16          # alternatives kept per expression and per name
_SEP = "/"              # the separator piece a join inserts between its parts


def _path_alts(n, env):
    """Every way a path expression can read: lists of pieces, each a string constant, the
    separator a join inserts, or None for a piece that is not a constant. `env` maps a name
    to its own alternatives (see _bindings), so `OUT / "x.csv"` reads through every value OUT
    can have. Both branches of an IfExp count (p0_phantom_lf: OUT = scratch if CHECK else
    ROOT / "artifacts" / "out"), and so does every operand of an `or` / `and`
    (ingest_official_syscapa: os.environ.get("DT_DATA_DIR") or ROOT / "data"). `/`,
    Path(...), os.path.join and .joinpath insert a separator; `+` and f-strings concatenate."""
    if isinstance(n, (ast.IfExp, ast.BoolOp)):
        branches = [n.body, n.orelse] if isinstance(n, ast.IfExp) else n.values
        return [a for b in branches for a in _path_alts(b, env)][:_MAX_ALTS]
    if isinstance(n, ast.Name):
        return env.get(n.id) or [[None]]
    if isinstance(n, ast.BinOp) and isinstance(n.op, (ast.Div, ast.Add)):
        sep = [_SEP] if isinstance(n.op, ast.Div) else []
        return [a + sep + b for a in _path_alts(n.left, env) for b in _path_alts(n.right, env)][:_MAX_ALTS]
    if isinstance(n, ast.Call):
        name = n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "")
        if name in ("join", "Path", "PurePath", "joinpath"):
            alts = (_path_alts(n.func.value, env)
                    if isinstance(n.func, ast.Attribute) and name == "joinpath" else [[]])
            for a in n.args:
                alts = [x + ([_SEP] if x else []) + y for x in alts for y in _path_alts(a, env)][:_MAX_ALTS]
            return alts
    if isinstance(n, ast.JoinedStr):
        alts = [[]]
        for v in n.values:
            if isinstance(v, ast.Constant) and isinstance(v.value, str):
                piece = [[v.value]]
            elif (isinstance(v, ast.FormattedValue) and isinstance(v.value, ast.Name)
                  and v.value.id in env and v.format_spec is None and v.conversion == -1):
                piece = env[v.value.id]                # f"{OUT}/x.csv"
            else:
                piece = [[None]]
            alts = [x + y for x in alts for y in piece][:_MAX_ALTS]
        return alts
    if isinstance(n, ast.Constant) and isinstance(n.value, str):
        return [[n.value]]
    return [[None]]


def _path_parts(n):
    """The pieces of a path expression with no name resolved (its first alternative)."""
    return _path_alts(n, {})[0]


def _is_join(n):
    if isinstance(n, ast.BinOp) and isinstance(n.op, (ast.Div, ast.Add)):
        return True
    if isinstance(n, ast.Call):
        name = n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "")
        return name in ("join", "Path", "PurePath", "joinpath")
    return isinstance(n, ast.JoinedStr)


def _operands(n):
    """A join's direct operands: its children, the .joinpath receiver, and the expressions an
    f-string interpolates."""
    for ch in ast.iter_child_nodes(n):
        if isinstance(ch, (ast.Attribute, ast.FormattedValue)):
            ch = ch.value
        yield ch


def _segments(ps):
    """(path, complete) from one alternative's pieces, or None when it names no path.

    The constant run starts at the first constant that is more than a separator and stops at
    a piece that is not a constant. Its pieces are concatenated and read as a path, cut at the
    first whitespace (prose after a path: f"docs/x.json (generated {d})"). "." segments are
    dropped, so ROOT = Path(".") and a leading ./ name no directory of their own."""
    if len(ps) < 2:
        return None                                    # a single literal is _ART_RE's business
    i = 0
    while i < len(ps) and (ps[i] is None or not ps[i].strip("/")):
        i += 1
    j = i
    while j < len(ps) and ps[j] is not None:
        j += 1
    s, cut = "".join(ps[i:j]), False
    gap = re.search(r"\s", s)
    if gap:
        s, cut = s[:gap.start()], True
    segs = [x for x in s.split("/") if x and x != "."]
    return ("/".join(segs), cut or j == len(ps)) if segs else None


def _binding_sites(tree):
    """(name, op, value) for every binding of a plain name anywhere in the module: `=`, an
    annotated `=`, `:=` (op "="), and an augmented `/=` or `+=` (op "/" or "+"). Function
    locals are included; a name is resolved over all of its bindings, conservatively."""
    out = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Assign):
            out += [(t.id, "=", n.value) for t in n.targets if isinstance(t, ast.Name)]
        elif isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name) and n.value is not None:
            out.append((n.target.id, "=", n.value))
        elif isinstance(n, ast.NamedExpr):
            out.append((n.target.id, "=", n.value))
        elif (isinstance(n, ast.AugAssign) and isinstance(n.target, ast.Name)
              and isinstance(n.op, (ast.Div, ast.Add))):
            out.append((n.target.id, "/" if isinstance(n.op, ast.Div) else "+", n.value))
    return out


def _bindings(tree, sites=None):
    """{name: alternatives} over every binding of each name, resolved to a fixed point.

    A name bound several times reads as each of its values. `p /= "x.csv"` extends each of
    p's values. A chain (A = ROOT / "artifacts"; B = A / "out") resolves through its links.
    The rounds stop when nothing changes, or after eight, so a cycle cannot run forever; each
    name keeps at most _MAX_ALTS alternatives."""
    sites = _binding_sites(tree) if sites is None else sites
    env = {}
    for _ in range(8):
        new = {}

        def add(name, alts, new=new):
            cur = new.setdefault(name, [])
            for a in alts:
                if a not in cur and len(cur) < _MAX_ALTS:
                    cur.append(a)

        for name, op, value in sites:
            if op == "=":
                add(name, _path_alts(value, env))
        for name, op, value in sites:
            if op != "=":
                sep = [_SEP] if op == "/" else []
                add(name, [a + sep + b for a in list(new.get(name, [[None]])) for b in _path_alts(value, env)])
        if new == env:
            break
        env = new
    return env


def _assembled_paths(src, roots):
    """{(path, complete)} for path expressions built from parts whose first segment is in `roots`.

    Only outermost joins count, so `ROOT / "artifacts"` inside a longer path is not a path of
    its own. `complete` is False when a variable part follows the constant run. Every name is
    resolved where it is used (see _bindings), so `OUT / "x.csv"` is the path to x.csv under
    each value of OUT. A bound value is not a path of its own while its name is used only
    inside joins: its uses are the paths. When the name is used bare (glob, listdir, rmtree,
    open, a function argument, a print) or not at all, all of its values count, so a bare
    directory must be declared as a directory.
    """
    return set(_assembled_paths_of(src, tuple(roots)))


# Speed only, never a rule: the result is a pure function of the source text and the roots, so it is computed once per distinct
# (text, roots) in a process. It also depends on module constants and helpers that are not in the key (_MAX_ALTS, _SEP,
# _LIST_METHODS, _LIST_FUNCS, _dynamic_import_name): code that changes one of them in a running process (a self-test proving a check
# bites) calls clear_caches() first, or it reads the unchanged answer. The key is the text itself, never a path: a file rewritten in the same process is a new key, and is
# read afresh (tests/unit/test_firewall_scope_content_keys.py). The self-test audits the same tree some 26 times.
@functools.lru_cache(maxsize=4096)
def _assembled_paths_of(src, roots):
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return frozenset()
    sites = _binding_sites(tree)
    env = _bindings(tree, sites)
    defs = set()                                       # the value nodes of bindings, IfExp branches too
    for _, _, value in sites:
        stack = [value]
        while stack:
            v = stack.pop()
            defs.add(id(v))
            if isinstance(v, ast.IfExp):
                stack += [v.body, v.orelse]
            elif isinstance(v, ast.BoolOp):
                stack += v.values
    inner = {id(ch) for n in ast.walk(tree) if _is_join(n) for ch in _operands(n)}
    loads = [x for x in ast.walk(tree) if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Load)]
    used = {x.id for x in loads}
    bare = {x.id for x in loads if id(x) not in inner}
    out = set()

    def add(alts):
        for ps in alts:
            r = _segments(ps)
            if r and r[0].split("/", 1)[0] in roots:
                out.add(r)

    for n in ast.walk(tree):
        if _is_join(n) and id(n) not in inner and id(n) not in defs:
            add(_path_alts(n, env))                    # a use site, or a join no name holds
    for name, alts in env.items():
        if name in bare or name not in used:
            add(alts)                                  # a name used bare, or never: its values
    # A listing of a bare root reads everything under it (the project lead's ruling on #53,
    # 2026-09-13). It counts as the root followed by a variable part, never as the bare root
    # that scope() and audit() skip: C17b wants a prefix, which no root may have, and C17a
    # finds every forbidden family inside it.
    for t in _listing_targets(tree):
        for ps in _path_alts(t, env):
            r = _segments(ps)
            if r and r[0] in roots:
                out.add((r[0], False))
    return frozenset(out)


_LIST_METHODS = ("glob", "rglob", "iterdir", "walk")            # Path methods: the receiver is listed
_LIST_FUNCS = ("listdir", "walk", "scandir", "glob", "iglob")    # os.*, glob.*: the first argument is


def _listing_targets(tree):
    """The expressions a listing call lists: a Path method's receiver (D.rglob(...)), or the
    first argument of os.listdir / os.walk / os.scandir / glob.glob / glob.iglob, through
    str() or os.fspath()."""
    for n in ast.walk(tree):
        if not isinstance(n, ast.Call):
            continue
        f = n.func
        name = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")
        if isinstance(f, ast.Attribute) and name in _LIST_METHODS:
            yield f.value
        if name in _LIST_FUNCS and n.args:
            a = n.args[0]
            if (isinstance(a, ast.Call) and a.args
                    and (getattr(a.func, "id", "") == "str" or getattr(a.func, "attr", "") == "fspath")):
                a = a.args[0]
            yield a


def _forbidden_match(path, entry, directory=False):
    """Does a path found in code fall under a FORBIDDEN_FILES entry: a directory (ends in /),
    a file, or a pattern with *? A path built with a variable part matches a pattern when it
    reaches the pattern's constant head (data/tohoku/raw/eria_jukyu_ + a month). A directory
    (bare, or followed by a variable part) matches when the entry lies inside it: listing
    data/tohoku/raw reaches its eria_jukyu files."""
    head = entry.split("*", 1)[0]
    if "*" in entry:
        hit = fnmatch.fnmatch(path, entry) or path.startswith(head)
    else:
        hit = (path + "/").startswith(entry)
    return hit or (directory and head.startswith(path.rstrip("/") + "/"))


def _prefix_for(path):
    """The ARTIFACT_PREFIXES key covering a directory stem, or None."""
    for p in ARTIFACT_PREFIXES:
        if (path + "/").startswith(p):
            return p
    return None

# Table names are matched with a boundary. A plain substring match finds `validation.tepco_bank_fy2024` inside
# `..._full` and gives a false positive (the first implementation did). The checker is checked on evidence too.
_TBL_RE = {t: re.compile(re.escape(t) + r"(?!\w)") for t in FORBIDDEN}

# Tables a module reads. Only real schemas count, so `from dt.core import` and an
# alias such as `m.lat` are not taken for tables.
_SCHEMAS = ("public_data", "lab_data", "canonical", "validation", "metadata", "raw_data",
            "staging", "release", "exp_estimation", "proprietary")
_TBL_READ_RE = re.compile(r"(?:FROM|JOIN)\s+(" + "|".join(_SCHEMAS) + r")\.([a-z_0-9]+)", re.I)


def _module_producers(gen):
    """The producers in a declaration that join the closure: module stems and dbt models ("dbt:<model>"). Migrations and lab_database are
    recorded, not followed."""
    gens = (gen,) if isinstance(gen, str) else (gen or ())
    return [g for g in gens if not g.startswith(("db/", "lab_database:"))]


# ── dbt models as producers (2026-11-28) ─────────────────────────────────────────
#   A table that a dbt model builds (dbt defines a dataset, decision 0049) is declared with the
#   producer "dbt:<model>". Without this, the only way to record such a producer was a migration
#   (a view over the model), which is recorded and not followed: everything behind the model
#   would leave the closure, a checker that narrows and still passes. So a dbt model is followed
#   like a module, and more strictly where its form allows. The project is read where
#   dbt_project.yml says it is (model-paths and macro-paths, recursively):
#     * every source('<source>', '<table>') in it is a table it reads, resolved to schema.identifier
#       through the declarations dbt itself reads (dbt/firewall_check.py source_documents, the one
#       reader of the project's source files); like a module's reads, each must be declared in
#       TABLE_PROVENANCE, and its producers join the closure;
#     * a relation that dbt/grants.yml views_by_migration defines as a view for dbt_runner is read
#       through to its `from`, which the model reads as well (to a fixed point);
#     * every ref('<model>') brings that model into the closure ("dbt:<model>"), recursively;
#     * the body of every project macro it calls is read as part of it, to a fixed point, and every
#       schema.table of a known schema anywhere in that text (SQL, comments, and string arguments to
#       macros) is a relation it reads;
#     * audit() judges the model's text, with each resolved relation written out, against FORBIDDEN
#       as it judges a module's. No model can be excepted: an ALLOW key that names a dbt model is
#       itself a violation.
#   Fail closed, each undeclared and never skipped: a model that is not in the project; a source that
#   no declaration resolves, or whose schema or identifier is templated; a view of views_by_migration
#   with no `from`; a model, macro or source declared twice; declarations that cannot be read; and,
#   inside a Jinja block (string literals aside), any call that is neither a project macro nor one of
#   _DBT_BUILTIN_CALLS, any dotted call (adapter.dispatch, a package's macro, api.*, a method), and
#   any bare `source`, `ref`, `context` or `builtins` that a literal source('a', 'b') or ref('m')
#   call did not account for (`{% set s = source %}`, `context['source']`). A filter (`| name(...)`)
#   is not a call.
#   Why not dbt's own lineage: the mainstream source of a model's reads is the depends_on of dbt's
#   manifest.json, which `dbt parse` writes. C17 does not use it because the guard of the result runs
#   C17 in an interpreter built from requirements_lock.txt, which holds no dbt (dbt has its own locked
#   environment, dbt/.venv), so the manifest cannot be produced where C17 is judged.
#   NOT SEEN, a known limit: a call the allowed list holds that dbt resolves at run time (var() and
#   env_var() give values, not relations; a relation they named would have to be spelled
#   schema.table, which is followed). The database role is the first line (dbt_runner reads only
#   what dbt/grants.yml grants), and dbt/firewall_check.py scans every .sql of the project for
#   forbidden names.
DBT_DIR = ROOT / "dbt"
DBT_PREFIX = "dbt:"
# The dbt names a model may call without being read through: they resolve relations C17 follows itself (source, ref), or they return no
# relation and read nothing (config, var, env_var, is_incremental, return, log). Everything else that is not a project macro is undeclared.
_DBT_BUILTIN_CALLS = frozenset({"source", "ref", "config", "var", "env_var", "is_incremental", "return", "log"})
_DBT_SOURCE_RE = re.compile(r"""\bsource\(\s*(['"])(\w+)\1\s*,\s*(['"])(\w+)\3\s*\)""")
_DBT_REF_RE = re.compile(r"""\bref\(\s*(['"])(\w+)\1\s*\)""")
_DBT_COMMENT_RE = re.compile(r"\{#.*?#\}", re.S)
_DBT_JINJA_RE = re.compile(r"\{\{.*?\}\}|\{%.*?%\}", re.S)
_DBT_STRING_RE = re.compile(r"""'(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*\"""")
_DBT_FILTER_RE = re.compile(r"\|\s*[A-Za-z_]\w*")
_DBT_DOTTED_CALL_RE = re.compile(r"(?<![\w.])([A-Za-z_]\w*(?:\s*\.\s*[A-Za-z_]\w*)+)\s*\(")
_DBT_PLAIN_CALL_RE = re.compile(r"(?<![\w.])([A-Za-z_]\w*)\s*\(")
_DBT_BARE_RE = re.compile(r"(?<![\w.])(source|ref|context|builtins)\b")
_DBT_MACRO_RE = re.compile(r"\{%-?\s*macro\s+(\w+)\s*\(.*?%\}(.*?)\{%-?\s*endmacro\s*-?%\}", re.S)
_DBT_REL_RE = re.compile(r"\b(" + "|".join(_SCHEMAS + ("grid",)) + r")\s*\.\s*([a-z_][a-z0-9_]*)\b", re.I)


# Speed only, never a rule: PyYAML's own yaml.safe_load (the pure-Python SafeLoader, not the C loader), run once per distinct text in a
# process. The key is the text, never a path, so a file rewritten in the same process is parsed afresh; each caller gets a deep copy, so
# no caller can change what the next one reads; a text that does not parse is never stored and raises the same error every time.
@functools.lru_cache(maxsize=1024)
def _yaml_parsed(text):
    import yaml
    return yaml.safe_load(text)


def _yaml_safe_load(text):
    """yaml.safe_load(text), parsed once per distinct text (see _yaml_parsed)."""
    return copy.deepcopy(_yaml_parsed(text))


class _YamlWithParsedTexts:
    """The yaml module as dbt/firewall_check.py sees it inside _dbt_project: every name is PyYAML's own, except that safe_load of a str goes
    through _yaml_safe_load. Anything else it is given goes to PyYAML's safe_load as before."""

    def __init__(self, module):
        self._module = module

    def __getattr__(self, name):
        return getattr(self._module, name)

    def safe_load(self, stream):
        return _yaml_safe_load(stream) if isinstance(stream, str) else self._module.safe_load(stream)


def _dbt_project(dbt_dir=None):
    """The dbt project as C17 follows it: {"models": {name: path}, "macros": {name: body}, "sources": {(source, table): "schema.identifier" or None},
    "views": {relation: relation it reads or None}, "problems": [...]}. Models and macros are read, recursively, from the model-paths and macro-paths
    of its dbt_project.yml; its source declarations by dbt/firewall_check.py source_documents (the repository's reader, over this project's files).
    A part that cannot be read is a problem, never an empty part."""
    d = pathlib.Path(dbt_dir or DBT_DIR)
    out = {"models": {}, "macros": {}, "sources": {}, "views": {}, "problems": []}
    try:
        import importlib.util

        import yaml
        project = _yaml_safe_load((d / "dbt_project.yml").read_text(encoding="utf-8")) or {}
        spec = importlib.util.spec_from_file_location("_c17_dbt_firewall_check", ROOT / "dbt" / "firewall_check.py")   # the reader is the repository's
        fc = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(fc)
        if getattr(fc, "yaml", None) is yaml:
            fc.yaml = _YamlWithParsedTexts(yaml)             # the reader unchanged; its safe_load of a text goes through _yaml_safe_load
        docs = fc.source_documents(d)
        grants = _yaml_safe_load((d / "grants.yml").read_text(encoding="utf-8")) or {}
    except Exception as e:                                   # the project cannot be read: say so, never follow nothing
        out["problems"].append(f"dbt: the project or its declarations could not be read: {type(e).__name__}: {e}")
        return out
    for folder in project.get("model-paths") or ["models"]:
        for f in sorted((d / folder).rglob("*.sql")):
            if f.stem in out["models"]:
                out["problems"].append(f"dbt: the model {f.stem} is defined twice ({out['models'][f.stem].as_posix()}, {f.as_posix()})")
            out["models"][f.stem] = f
    if not out["models"]:
        out["problems"].append(f"dbt: no model under {d.as_posix()}: the project could not be read")
    for folder in project.get("macro-paths") or ["macros"]:
        for f in sorted((d / folder).rglob("*.sql")):
            for name, body in _DBT_MACRO_RE.findall(_DBT_COMMENT_RE.sub("", f.read_text(encoding="utf-8", errors="replace"))):
                if name in out["macros"]:
                    out["problems"].append(f"dbt: the macro {name} is defined twice")
                out["macros"][name] = body
    for label, doc in docs:
        for src in (doc or {}).get("sources") or []:
            schema = src.get("schema") or src.get("name")
            for tbl in src.get("tables") or []:
                key = (src.get("name"), tbl.get("name"))
                ident = tbl.get("identifier") or tbl.get("name")
                rel = None if (not schema or not ident or "{" in f"{schema}{ident}") else f"{schema}.{ident}".lower()
                if key in out["sources"]:
                    out["problems"].append(f"dbt: source('{key[0]}', '{key[1]}') is declared twice ({label})")
                out["sources"][key] = rel
    for _mig, views in (grants.get("views_by_migration") or {}).items():
        for rel, view in (views or {}).items():
            under = (view or {}).get("from")
            out["views"][rel.lower()] = under.lower() if under else None
    return out


def _dbt_jinja_problems(tag, text, macros):
    """Every way the Jinja of `text` could reach a relation C17 does not follow: a call that is neither a project macro nor an allowed dbt name, a
    dotted call, and a bare source, ref, context or builtins that no literal source() or ref() call accounts for. Literal calls are taken out
    first, then string literals, then filters."""
    problems = []
    for block in _DBT_JINJA_RE.findall(text):
        code = _DBT_REF_RE.sub("_c17_literal", _DBT_SOURCE_RE.sub("_c17_literal", block))
        code = _DBT_FILTER_RE.sub("", _DBT_STRING_RE.sub("''", code))
        for name in _DBT_DOTTED_CALL_RE.findall(code):
            problems.append(f"{tag}: the Jinja call {re.sub(r'[ ]+', '', name)}(...) is dotted (an adapter, a package's macro or a method): it cannot be followed")
        code = _DBT_DOTTED_CALL_RE.sub("_c17_dotted(", code)
        for name in _DBT_PLAIN_CALL_RE.findall(code):
            if name not in macros and name not in _DBT_BUILTIN_CALLS and name not in ("_c17_literal", "_c17_dotted"):
                problems.append(f"{tag}: the Jinja call {name}(...) is neither a project macro nor an allowed dbt name: it cannot be followed")
        for name in _DBT_BARE_RE.findall(code):
            problems.append(f"{tag}: a bare `{name}` in a Jinja block, not a literal source('a', 'b') or ref('m') call: it cannot be followed")
    return problems


def _dbt_reads(model, proj):
    """(text, relations, refs, problems) of the dbt model `model` (a bare name): its SQL with the bodies of the project macros it calls, the
    relations it reads (its resolved sources, read through the views of views_by_migration, and every schema.table of a known schema in that
    text), the models it refs (as "dbt:<model>"), and every way it could not be followed."""
    tag = f"{DBT_PREFIX}{model}"
    path = proj["models"].get(model)
    if path is None:
        return "", set(), set(), [f"{tag}: no such model in the dbt project"]
    text = _DBT_COMMENT_RE.sub("", path.read_text(encoding="utf-8", errors="replace"))
    seen_macros, parts, frontier = set(), [text], [text]
    while frontier:                                          # the project macros it calls, and the ones they call
        nxt = []
        for t in frontier:
            for block in _DBT_JINJA_RE.findall(t):
                for name in _DBT_PLAIN_CALL_RE.findall(_DBT_STRING_RE.sub("''", block)):
                    if name in proj["macros"] and name not in seen_macros:
                        seen_macros.add(name)
                        nxt.append(proj["macros"][name])
        parts += nxt
        frontier = nxt
    full = "\n".join(parts)
    problems, rels, refs = _dbt_jinja_problems(tag, full, proj["macros"]), set(), set()
    for _, src, _, tbl in _DBT_SOURCE_RE.findall(full):
        if (src, tbl) not in proj["sources"]:
            problems.append(f"{tag}: source('{src}', '{tbl}') is declared nowhere")
            continue
        rel = proj["sources"][(src, tbl)]
        if rel is None:
            problems.append(f"{tag}: source('{src}', '{tbl}') has a templated or empty schema or identifier: it cannot be resolved")
            continue
        rels.add(rel)
    for _, name in _DBT_REF_RE.findall(full):
        if name not in proj["models"]:
            problems.append(f"{tag}: ref('{name}') names no model in the dbt project")
            continue
        refs.add(f"{DBT_PREFIX}{name}")
    rels |= {f"{s_.lower()}.{t_.lower()}" for s_, t_ in _DBT_REL_RE.findall(full)}
    todo = list(rels)
    while todo:                                              # a view dbt_runner is given reads its `from`
        r = todo.pop()
        if r in proj["views"]:
            under = proj["views"][r]
            if under is None:
                problems.append(f"{tag}: the view {r} of dbt/grants.yml names no relation it reads")
            elif under not in rels:
                rels.add(under)
                todo.append(under)
    return full + "\n" + "\n".join(sorted(rels)), rels, refs, problems


# Inputs declared with producer None are a debt, and the ledger is a ratchet, as in
# C20, C21 and C25: an input may leave it, never join it. A None that is not listed
# fails C17b, and so does a listed input that has since got a producer (delete its
# line in the same commit), so a cleared line cannot be reused to hide a new gap.
DEBT_LEDGER = ROOT / "governance" / "input_provenance_debt.txt"


def provenance_debt():
    """The ledger as {input: ticket}, or None when the file is missing."""
    if not DEBT_LEDGER.exists():
        return None
    out = {}
    for line in DEBT_LEDGER.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            parts = line.split()
            out[parts[0]] = parts[1] if len(parts) > 1 else ""
    return out


def debt_problems():
    """Every way the None declarations and the ledger disagree, as sentences."""
    ledger = provenance_debt()
    if ledger is None:
        return [f"{DEBT_LEDGER.relative_to(ROOT).as_posix()} is missing"]
    none = {k for k, (g, _) in {**ARTIFACT_PROVENANCE, **TABLE_PROVENANCE}.items() if g is None}
    return ([f"{k}: declared with no producer, and not in the provenance debt ledger" for k in sorted(none - set(ledger))]
            + [f"the provenance debt ledger lists {k}, which now has a producer: delete its line"
               for k in sorted(set(ledger) - none)]
            + [f"the provenance debt ledger's line for {k} names no ticket" for k, t in sorted(ledger.items()) if not t])


def _index():
    """Index the scanned modules **both** by their flat stem and by their dotted module name under dt/.

    ★The Phase 4 incident of 2026-08-01: right after the engine moved to dt/engine/estimate/v6_5/, the index
      held stems only, so `from dt.engine.estimate.v6_5 import ...` did not resolve and the engine fell out of
      the closure. With the engine gone its required inputs were not scanned either, the provenance ancestors
      (p0_phantom_lf and others) went with them, and the reachable set shrank from 8 modules to 3. C17 still
      reported zero violations: **zero because it saw nothing**. A checker that shrinks and passes is worse than
      one that fails. Check this on every move.
    """
    idx = {}
    for p in sorted(list((ROOT / "dt").rglob("*.py"))
                    + list((ROOT / "pipelines").rglob("*.py"))):
        idx.setdefault(p.stem, p)                       # the flat style
        rel = p.relative_to(ROOT).with_suffix("")
        parts = list(rel.parts)
        if parts[0] == "dt":                            # the package style
            idx.setdefault(".".join(parts), p)
            if parts[-1] == "__init__":
                idx.setdefault(".".join(parts[:-1]), p)
    return idx


def _package(name, path):
    """The dotted package a module's relative imports start from, or None.

    From the module's own dotted name when it has one (dt.*), otherwise from its
    path under ROOT.
    """
    if name and (name == "dt" or name.startswith("dt.")):
        return name if path.name == "__init__.py" else name.rpartition(".")[0]
    try:
        parts = list(path.resolve().relative_to(ROOT).with_suffix("").parts)
    except ValueError:
        return None
    return ".".join(parts[:-1]) or None


def _dynamic_import_name(call):
    """The literal module name of `importlib.import_module("x")`, `import_module("x")` or `__import__("x")`, else None."""
    f = call.func
    fname = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")
    if fname not in ("import_module", "__import__") or not call.args:
        return None
    a0 = call.args[0]
    if isinstance(a0, ast.Constant) and isinstance(a0.value, str) and a0.value and not a0.value.startswith("."):
        return a0.value
    return None


def _local_imports(path, idx, name=None):
    """Indexed modules that `path` imports. `name` is its key in the index, when known.

    ★2026-09-12 (IWA-97): `from dt.registry import runs` resolved to dt.registry
      alone, so dt.registry.runs, a module, was never looked at, and C17 reported
      nothing. That is the narrowing described in 2026-08-01 below, in a smaller
      form: four modules on main (dt.config, dt.db, dt.db.client,
      dt.registry.derived) were outside the closure. A name after `import` is tried
      as a submodule too, and relative imports are resolved rather than skipped.
    """
    return {m for m in _imported_names(path.read_text(encoding="utf-8", errors="replace"), _package(name, path)) if m in idx}


# Speed only, never a rule: every name a module's text imports, before the index is consulted, is a pure function of the text and of
# the package its relative imports start from, so it is computed once per distinct (text, package) in a process. Keyed on the text,
# never on a path, as _assembled_paths_of is.
@functools.lru_cache(maxsize=4096)
def _imported_names(text, package):
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return frozenset()
    out = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            # Both the full name and its first part are candidates. dt.* is indexed by its dotted name.
            out |= {a.name for a in n.names}
            out |= {a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom):
            if n.level:                             # from . import x / from ..core import y
                base = (package or "").split(".")
                base = [b for b in base if b]
                drop = n.level - 1
                if not base or drop > len(base):
                    continue
                base = base[:len(base) - drop]
                mod = ".".join(base + (n.module.split(".") if n.module else []))
            elif n.module:
                mod = n.module
            else:
                continue
            out.add(mod)                            # dt.engine.estimate.v6_5
            out.add(mod.split(".")[0])              # a flat module such as stage2_engine
            out |= {f"{mod}.{a.name}" for a in n.names if a.name != "*"}   # dt.registry.runs
        elif isinstance(n, ast.Call) and _dynamic_import_name(n):
            # ★2026-11-23 (issue #1751): importlib.import_module("dt.validate.coverage_reconcile") inside
            #   pipelines/sync_canonical.py reached the EGC examiner statistics and C17 saw nothing: the
            #   edge was a call, not an import statement. A literal name is resolved exactly as an
            #   `import` of it would be. A name that is not a literal cannot be resolved
            #   by reading the source; that case is not covered (stated in the PR).
            mod = _dynamic_import_name(n)
            out |= {mod, mod.split(".")[0]}
    return frozenset(out)


def scope():
    """The reachable set: (closure, required input -> provenance, undeclared required inputs)."""
    idx = _index()
    engine_mods, registry_problems = registered_engine_modules()
    for mod in engine_mods:
        if mod not in idx:
            registry_problems.append(f"registered engine module {mod} is not in the module index: it would be outside the reachable set")
    seen, queue = set(), [pathlib.Path(e).stem for e in ENTRY] + [m for m in engine_mods if m in idx]
    while queue:
        cur = queue.pop()
        if cur in seen or cur not in idx:
            continue
        seen.add(cur)
        queue.extend(_local_imports(idx[cur], idx, cur))

    # (2) Provenance ancestors: for each artifact the closure reads, add its declared producers to the closure.
    #   ★Run to a fixed point. A producer may read another artifact, and stopping after one step leaves the
    #   producer's producer as a blind spot (the hole (1) fell into with the import closure must not reopen in (2)).
    closure, wanted, undeclared = set(seen), {}, []
    frontier = set(seen)
    project = []

    def dbt_project():
        """The dbt project, read once per call and only when a dbt model is in play; its problems are undeclared."""
        if not project:
            project.append(_dbt_project())
            undeclared.extend(project[0]["problems"])
        return project[0]

    def follow_table(m, tbl, nxt):
        """A table that module or model `m` reads: it must be declared, and its producers join the closure."""
        if tbl in FORBIDDEN:
            return                               # C17a's business, through ALLOW
        if tbl not in TABLE_PROVENANCE:
            undeclared.append(f"{m}: table {tbl}")
            return
        gen, why = TABLE_PROVENANCE[tbl]
        wanted[tbl] = (gen, why)
        for g in _module_producers(gen):
            if g not in closure:
                nxt.add(g)
    while frontier:
        nxt = set()
        for m in sorted(frontier):
            if m.startswith(DBT_PREFIX):
                # a dbt model (_dbt_reads): the models it refs join the closure; what it reads is followed like a module's tables in ③
                _, rels, refs, problems = _dbt_reads(m[len(DBT_PREFIX):], dbt_project())
                undeclared.extend(problems)
                nxt |= {r for r in refs if r not in closure}
                for tbl in sorted(rels):
                    follow_table(m, tbl, nxt)
                continue
            if m not in idx:
                continue
            src = idx[m].read_text(encoding="utf-8", errors="replace")
            for rel in sorted(set(_ART_RE.findall(src))):
                if rel.endswith(".py"):
                    continue
                if rel not in ARTIFACT_PROVENANCE:
                    undeclared.append(f"{m}: {rel}")
                    continue
                gen, why = ARTIFACT_PROVENANCE[rel]
                wanted[rel] = (gen, why)
                for g in ((gen,) if isinstance(gen, str) else (gen or ())):
                    if g not in closure:
                        nxt.add(g)
            # ②' Paths built from parts (IWA-108): a file must be declared, a directory stem
            #    must be covered by a prefix, and either way its producers join the closure.
            for rel in sorted(set(_DOC_RE.findall(src))):
                if m not in PUBLICATION_READS.get(rel, (set(), ""))[0]:
                    undeclared.append(f"{m}: {rel} (under docs/: not in PUBLICATION_READS for this module)")
            for path, complete in sorted(_assembled_paths(src, _PATH_ROOTS + ("docs",))):
                if complete and "/" not in path:
                    continue                  # the bare root, e.g. a guard against writing into it;
                                              # a listing of it arrives incomplete, and is not skipped
                if path.split("/", 1)[0] == "docs":
                    if not (complete and m in PUBLICATION_READS.get(path, (set(), ""))[0]):
                        undeclared.append(f"{m}: {path} (under docs/, built from parts: not in "
                                          f"PUBLICATION_READS for this module)")
                    continue
                if complete and _FILE_EXT.search(path):
                    if path not in ARTIFACT_PROVENANCE:
                        undeclared.append(f"{m}: {path} (built from parts)")
                        continue
                    gen, why = ARTIFACT_PROVENANCE[path]
                    wanted[path] = (gen, why)
                else:
                    # A directory on its own, or one followed by a variable part: only a prefix
                    # covers it. Nothing accepts a directory as a whole otherwise.
                    p = _prefix_for(path)
                    if p is None:
                        undeclared.append(f"{m}: {path}/ (built from parts, a directory: "
                                          f"declare it in ARTIFACT_PREFIXES)")
                        continue
                    gen, why = ARTIFACT_PREFIXES[p]
                    wanted[p] = (gen, why)
                for g in ((gen,) if isinstance(gen, str) else (gen or ())):
                    if g not in closure:
                        nxt.add(g)
            # ③ Tables the module reads (IWA-83): each must be declared, and its
            #   producers join the closure, to a fixed point like the artifacts.
            for s_, t_ in sorted(set(_TBL_READ_RE.findall(src))):
                follow_table(m, f"{s_.lower()}.{t_.lower()}", nxt)
        # A producer brings its import closure with it
        for g in list(nxt):
            if g in idx:
                nxt |= {x for x in _local_imports(idx[g], idx, g) if x not in closure}
        closure |= nxt
        frontier = nxt
    # A declaration naming a producer that does not exist is worse than none: it
    # reads as covered. Every module and migration named must exist.
    for tbl, (gen, _) in TABLE_PROVENANCE.items():
        for g in ((gen,) if isinstance(gen, str) else (gen or ())):
            if g.startswith("lab_database:"):
                continue                         # another repository: recorded, not checked here
            if g.startswith("db/"):
                if not (ROOT / g).exists():
                    undeclared.append(f"TABLE_PROVENANCE[{tbl}]: {g} does not exist")
            elif g.startswith(DBT_PREFIX):
                if g[len(DBT_PREFIX):] not in dbt_project()["models"]:
                    undeclared.append(f"TABLE_PROVENANCE[{tbl}]: dbt model {g} does not exist")
            elif g not in idx:
                undeclared.append(f"TABLE_PROVENANCE[{tbl}]: producer {g} does not exist")
    # A prefix names a directory below a root, never the root itself: "artifacts/" would
    # declare every artifact at once.
    for p in ARTIFACT_PREFIXES:
        parts = [x for x in p.split("/") if x]
        if not p.endswith("/") or len(parts) < 2 or parts[0] not in _PATH_ROOTS:
            undeclared.append(f"ARTIFACT_PREFIXES[{p}]: a prefix must be a directory below "
                              f"{' or '.join(_PATH_ROOTS)}, ending in /")
    undeclared.extend(debt_problems())
    undeclared.extend(registry_problems)
    return closure, wanted, undeclared


def audit():
    """Judge every read of a validation source: (violations, permitted reads, closure, undeclared)."""
    idx = _index()
    closure, wanted, undeclared = scope()
    # No dbt model can be excepted: an ALLOW key naming one is refused, as a violation of its own.
    violations = [(k, "ALLOW names a dbt model: no model may read a forbidden source") for k in sorted(ALLOW) if k.startswith(DBT_PREFIX)]
    allowed = []
    proj = None
    for m in sorted(closure):
        if m.startswith(DBT_PREFIX):
            # a dbt model: its text, macros and resolved relations, judged as a module's text is (a model it cannot read is scope()'s undeclared)
            proj = proj or _dbt_project()
            src = _dbt_reads(m[len(DBT_PREFIX):], proj)[0]
            violations += [(m, tbl) for tbl in sorted(FORBIDDEN) if _TBL_RE[tbl].search(src)]
            continue
        if m not in idx:
            continue
        src = idx[m].read_text(encoding="utf-8", errors="replace")
        for tbl in sorted(FORBIDDEN):
            if not _TBL_RE[tbl].search(src):
                continue
            ok_set = ALLOW.get(m, (set(), ""))[0]
            (allowed if tbl in ok_set else violations).append((m, tbl))
        # Forbidden files (IWA-108), written out or built from parts.
        # The same name resolution as scope(); a directory below data/ (named on its own, or
        # followed by a variable part) is a violation when a forbidden entry lies inside it.
        # The bare root data/ names no family, and is skipped as in scope(): a read through
        # it is judged where its uses resolve. Otherwise every module holding a data-root
        # helper (`ROOT / "data"`) would read as touching every family. A listing of the bare
        # root is not skipped: _assembled_paths returns it as the root followed by a variable
        # part, so every family inside it is a violation (the project lead's ruling, #53).
        found = {(p.rstrip("/"), True) for p in _DATA_RE.findall(src)}
        found |= {(p.rstrip("/"), True) for p in _FORBIDDEN_ART_RE.findall(src)}
        found |= {(p.rstrip("/"), c) for p, c in _assembled_paths(src, ("data", "artifacts"))}
        found = {(p, c) for p, c in found if not (c and "/" not in p)}
        for fp in sorted(FORBIDDEN_FILES):
            if any(_forbidden_match(p, fp, directory=not (c and _FILE_EXT.search(p))) for p, c in found):
                ok_set = ALLOW_FILES.get(m, (set(), ""))[0]
                (allowed if fp in ok_set else violations).append((m, fp))
    return violations, allowed, closure, undeclared


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    violations, allowed, closure, undeclared = audit()
    print("=== The estimating side's reachable set (import closure U producers of required inputs) ===")
    for m in sorted(closure):
        print(f"  {m}" + ("   <- in the permission table" if m in ALLOW else ""))
    print("\n=== Permitted reads (the permission table, frozen) ===")
    for m, t in allowed:
        print(f"  {m} → {t}  [{FORBIDDEN[t]}]")
        print(f"      reason: {ALLOW[m][1]}")
    print("\n=== Required inputs with no producer (declared; cannot be regenerated) ===")
    for rel, (gen, why) in sorted(scope()[1].items()):
        if gen is None:
            print(f"  {rel}  — {why}")
    print("\n=== Verdict ===")
    if undeclared:
        print(f"  ★{len(undeclared)} undeclared required inputs: {undeclared}")
    print(f"  {len(violations)} violations" + (f": {violations}" if violations else " (none)"))



def clear_caches():
    """Forget every per-process result of the content-keyed caches (_assembled_paths_of, _imported_names, _yaml_parsed). Only
    needed by code that changes a module constant or helper those results depend on while the process runs."""
    for cached in (_assembled_paths_of, _imported_names, _yaml_parsed):
        cached.cache_clear()
