#!/usr/bin/env python3
"""The self-test that contract C17 bites: a checker that cannot fail is worth nothing.

C17 normally sits quietly at PASS, so **if it broke and let everything through, nobody would notice**. There are
three main ways the firewall can be disabled; each is reproduced here by swapping a mapping, and the test
confirms that the checker really fails. No tracked file is modified.

  test 1 import path      : does it fail when a module that reads a validation source enters the closure
  test 2 file path        : ★does it see a producer reached only through an artifact, not by import
                            (the most dangerous path to miss: the earlier import-closure-only checker left
                             p0_phantom_lf out of scope, and the whole calibration path was a blind spot)
  test 3 provenance       : does it fail when a required input is added without its provenance
  test 4 reach            : has the reachable set shrunk
  test 5 table provenance : a table the closure reads, left undeclared, fails (IWA-83)
  test 6 table producer   : a table's producer that reads an examiner source is caught,
                            i.e. the path through a table reaches C17a (IWA-83)
  test 7 debt ledger      : a new None that is not in governance/input_provenance_debt.txt fails
  test 8 import resolution: a module reached only by `from pkg import mod`, or only by
                            `from . import mod`, is in the closure (IWA-97)
  test 9 validation aggregate: stage2_monthly_blend stays out of the closure, and an entry point
                            that mentions its aggregate again fails as undeclared (IWA-79)
  test 10/11 built paths  : a path built from parts to an undeclared artifact file or directory is
                            undeclared; one under a forbidden data directory is a violation (IWA-108)
  test 12 bound names     : a read through a name bound to artifacts/out is checked file by file,
                            both branches of an IfExp included (IWA-108)
  test 13 forbidden families: a forbidden family named as a bare directory, reached through a bound
                            name, or listed, is a violation; a bare data root alone is not (IWA-108)
  test 14 resolution scope: chains, a name bound twice, function locals, `/=`, os.path.join and
                            .joinpath on a bound name, and a listed bare directory (IWA-108)
  test 15 root listings   : a listing of a bare root (D.rglob, os.listdir(D), A.rglob) is not
                            skipped: every family under data/, and artifacts/ undeclared (IWA-108)
  test 16 `or` resolution : a root reached through `or` resolves like an IfExp, so the family
                            below it is a violation (IWA-108)
  test 17 registry    : the entry set follows the engine registry (decision 0034, #792): with no static
                       entry point at all, a registered engine and everything it reads are still reached;
                       a registered module outside the index, an unreadable registry and an empty one are
                       each undeclared, never an empty pass; and without the registry the reach is empty
  test 20 dbt models  : a producer "dbt:<model>" is followed through its sources, refs, views, macros and every
                       schema.table it names: an examiner read behind it is a violation; a source or ref that
                       resolves nowhere, a missing model, an unknown or dotted Jinja call, a bare source or
                       context, a templated source, a view with no `from` and a double declaration are
                       undeclared; an ALLOW key for a model is refused; a clean chain is green
  control             : with every swap undone, the verdict returns to what it was before the tests

Usage:
  python governance/firewall_scope_selftest.py     # exit 0 when every test bites
"""
import pathlib
import sys

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import firewall_scope as fw  # noqa: E402


def show(name, ok, detail):
    print(f"  {'bites (as expected)' if ok else '★does not bite: the checker is disabled'}  {name}  — {detail}")
    return ok


def main():
    ok = True

    # ★The control's baseline is the state before the tests, not "zero violations" (corrected 2026-07-31).
    #   The first version required zero violations at the end, which tests **the repository's innocence**, not
    #   the checker's health: the moment one real violation was found, the self-test failed too and the cause
    #   showed twice. The self-test answers one question: with the swaps undone, is the verdict what it was?
    v0, _, _, u0 = fw.audit()
    print(f"  baseline (the verdict before the tests): {len(v0)} violations / {len(u0)} undeclared")

    # test 1: coverage_reconcile.py really reads METI. Adding it to the entry points simulates a leak.
    base = list(fw.ENTRY)
    fw.ENTRY = base + ["dt/validate/coverage_reconcile.py"]
    v, _, _, _ = fw.audit()
    ok &= show("test 1 import path: a module that reads a validation source leaks in",
               any(t == "public_data.meti_demand_stats" for _, t in v), f"{len(v)} violations")
    fw.ENTRY = base
    del v

    # test 2: p0_phantom_lf is not in the import closure (it is reached only through station_levels_v6.csv).
    #         Taken out of the permission table, its ground-truth read must appear as a violation: proof the file path is live.
    saved = fw.ALLOW.pop("p0_phantom_lf")
    v, _, _, _ = fw.audit()
    ok &= show("test 2 file path: a calibration module reached only through an artifact",
               any(m == "p0_phantom_lf" for m, _ in v), f"{len(v)} violations")
    fw.ALLOW["p0_phantom_lf"] = saved

    # test 3: does dropping one provenance declaration show up as undeclared?
    key = "artifacts/out/station_levels_v6.csv"
    saved2 = fw.ARTIFACT_PROVENANCE.pop(key)
    _, _, _, u = fw.audit()
    ok &= show("test 3 a missing provenance declaration", bool(u), f"{len(u)} undeclared")
    fw.ARTIFACT_PROVENANCE[key] = saved2

    # test 4: ★has the reachable set shrunk? (added after the Phase 4 incident of 2026-08-01)
    #   Right after the engine moved to dt/, the index could not resolve dt's import form and the closure shrank
    #   from 8 modules to 3. Calibration and the provenance ancestors were gone, and C17 reported zero
    #   violations: **zero because it saw nothing**. A checker that shrinks and passes is worse than one that
    #   fails. This watches the reach itself.
    _, _, closure, _ = fw.audit()
    #   stage2_monthly_blend left `must` on 2026-09-12 (IWA-79, #27): persist stopped reading
    #   its aggregate, so the closure legitimately no longer reaches it. Test 9 now asserts
    #   the opposite, that it stays out.
    must = {"persist_stage2_fy2024", "sync_canonical", "p0_phantom_lf",
            "p7_hourshape_tepco", "dd_monthly_factor",
            "tepco_amatrix_build",
            # reached only through tables the engine reads (IWA-83)
            "build_canonical_roster", "ingest_census_mesh_national",
            # reached through the engine registry, not through persist's imports (decision 0034)
            "dt.engine.estimate.v6_5", "dt.engine.estimate.v6_5.engine", "dt.engine.estimate.national_estimate", "dt.engine.registry"}
    missing = sorted(must - set(closure))
    ok &= show("test 4 the reachable set has not shrunk (a move does not blind it)", not missing,
               f"reach {len(closure)} modules / missing {missing}" if missing
               else f"reach {len(closure)} modules; all {len(must)} required ones present")

    # test 5: drop one table declaration; the table must show up as undeclared.
    key = "canonical.haihen_roster"
    saved3 = fw.TABLE_PROVENANCE.pop(key)
    _, _, _, u = fw.audit()
    ok &= show("test 5 a missing table provenance declaration", any(key in x for x in u), f"{len(u)} undeclared")
    fw.TABLE_PROVENANCE[key] = saved3

    # test 6: make coverage_reconcile (a real METI reader) the producer of a table the
    #   engine reads. Its read must appear as a violation: the path through a table
    #   reaches C17a.
    key = "canonical.substation_pv"
    saved4 = fw.TABLE_PROVENANCE[key]
    fw.TABLE_PROVENANCE[key] = ("coverage_reconcile", "self-test")
    v, _, _, _ = fw.audit()
    ok &= show("test 6 a table's producer reads a validation source (a producer reading METI)",
               any(m == "coverage_reconcile" for m, _ in v), f"{len(v)} violations")
    fw.TABLE_PROVENANCE[key] = saved4

    # test 7: a new None, not in the provenance debt ledger, must fail. Without this
    #   the None list could grow silently: a reason is not a ticket.
    key = "public_data.census_mesh_1km"
    saved5 = fw.TABLE_PROVENANCE[key]
    fw.TABLE_PROVENANCE[key] = (None, "self-test")
    _, _, _, u = fw.audit()
    ok &= show("test 7 an unlisted None",
               any(key in x and "ledger" in x for x in u), f"{len(u)} undeclared")
    fw.TABLE_PROVENANCE[key] = saved5

    # test 8: `from pkg import mod` and `from . import mod` (IWA-97). Until 2026-09-12
    #   `from dt.registry import runs` resolved to dt.registry alone, so a module
    #   reached only that way was never looked at. Two fixture modules read METI, one
    #   reached only through `from pkg import mod`, one only through a relative import.
    #   Both must surface as violations. The fixture is a temporary directory that
    #   enters the index for this test only; no tracked file is touched.
    import tempfile
    read_meti = "Q = 'SELECT * FROM public_data.meti_demand_stats'\n"
    with tempfile.TemporaryDirectory() as tmp:
        t = pathlib.Path(tmp)
        (t / "pkg").mkdir()
        fixture = {
            "st_iwa97_entry": (t / "st_iwa97_entry.py",
                               "from dt.st_iwa97_pkg import reader\nimport dt.st_iwa97_rel\n"),
            "dt.st_iwa97_pkg": (t / "pkg" / "__init__.py", ""),
            "dt.st_iwa97_pkg.reader": (t / "pkg" / "reader.py", read_meti),
            "dt.st_iwa97_rel": (t / "st_iwa97_rel.py", "from . import st_iwa97_rel_reader\n"),
            "dt.st_iwa97_rel_reader": (t / "st_iwa97_rel_reader.py", read_meti),
        }
        for p, text in fixture.values():
            p.write_text(text, encoding="utf-8")
        real_index = fw._index
        fw._index = lambda: {**real_index(), **{k: p for k, (p, _) in fixture.items()}}
        fw.ENTRY = base + ["st_iwa97_entry.py"]
        try:
            v, _, _, _ = fw.audit()
        finally:
            fw._index = real_index
            fw.ENTRY = base
    caught = sorted({m for m, _ in v} & {"dt.st_iwa97_pkg.reader", "dt.st_iwa97_rel_reader"})
    ok &= show("test 8 from pkg import mod / from . import mod (IWA-97)", len(caught) == 2,
               f"{len(v)} violations, caught {caught}")

    # test 9: the monthly validation aggregate stays out of the estimate (IWA-79, #27).
    #   Until #27, persist copied stage2_monthly_blind.csv into its run record, which put
    #   stage2_monthly_blend, a reader of every truth table, in the closure under an ALLOW
    #   entry. #27 removed that read, and its ALLOW and ARTIFACT_PROVENANCE entries were
    #   retired with it, so no permission is left waiting to be reused. Two halves:
    #   the blend is not in the closure today; and an entry point that mentions the
    #   aggregate again is caught, as an undeclared input, because nothing declares it now.
    _, _, closure9, _ = fw.audit()
    with tempfile.TemporaryDirectory() as tmp:
        entry9 = pathlib.Path(tmp) / "st_iwa79_entry.py"
        entry9.write_text('BLIND = "artifacts/out/stage2_monthly_blind.csv"\n', encoding="utf-8")
        real_index = fw._index
        fw._index = lambda: {**real_index(), "st_iwa79_entry": entry9}
        fw.ENTRY = base + ["st_iwa79_entry.py"]
        try:
            _, _, _, u9 = fw.audit()
        finally:
            fw._index = real_index
            fw.ENTRY = base
    # The closure holds flat stems and dotted dt.* names (_index), so match both forms.
    out_now = not any(m == "stage2_monthly_blend" or m.endswith(".stage2_monthly_blend") for m in closure9)
    rerouted = any("st_iwa79_entry" in x and "stage2_monthly_blind.csv" in x for x in u9)
    ok &= show("test 9 the monthly validation aggregate stays out of the estimate (the blend is not "
               "reached; a re-route fails)",
               out_now and rerouted,
               f"blend in closure: {not out_now}; re-route caught: {rerouted}")
    # test 10 / test 11 (IWA-108): paths built from parts. Numbered after test 9.
    #   A planted module in the closure builds (10) a path to an undeclared artifact file and
    #   an undeclared artifact directory, which must be undeclared, and (11) a path under a
    #   forbidden data directory, which must be a violation. Literal paths were always seen;
    #   these were not.
    with tempfile.TemporaryDirectory() as tmp:
        planted = pathlib.Path(tmp) / "st_iwa108_entry.py"
        planted.write_text(
            "import os, pathlib\n"
            "ROOT = pathlib.Path('.')\n"
            "A = ROOT / 'artifacts' / 'out' / 'undeclared_iwa108.csv'\n"
            "D = ROOT / 'artifacts' / 'undeclared_iwa108_dir'\n"
            "J = os.path.join('artifacts', 'out', 'undeclared_join.csv')\n"
            "P = pathlib.Path('artifacts', 'out', 'undeclared_pathab.csv')\n"
            "Q = ROOT.joinpath('artifacts', 'undeclared_joinpath_dir')\n"
            "F = f'artifacts/out/undeclared_fstr_{ROOT}.csv'\n"
            "K = ROOT / 'docs' / 'undeclared_publication.json'\n"
            "G = ROOT / 'artifacts'\n"
            "O = ROOT / 'artifacts' / 'out'\n"
            "OK = O / 'station_levels_v6.csv'\n"
            "SECRET = O / 'secret_iwa108.csv'\n"
            "EX = O / 'examiner_harmonized_fy2024.csv'\n"
            "OUT2 = ROOT if ROOT else ROOT / 'artifacts' / 'out'\n"
            "SECRET2 = OUT2 / 'secret2_iwa108.csv'\n"
            "OJ = os.path.join(O, 'undeclared_osjoin.csv')\n"
            "OP = O.joinpath('undeclared_joinpath_o.csv')\n"
            "STORE = ROOT / 'artifacts' / 'undeclared_store'\n"
            "S = STORE / 'undeclared_store_file.csv'\n"
            "A1 = ROOT / 'artifacts'\n"
            "B1 = A1 / 'chain_iwa108'\n"
            "C1 = B1 / 'undeclared_chain.csv'\n"
            "TW = ROOT / 'artifacts' / 'twice_a'\n"
            "TW = ROOT / 'artifacts' / 'twice_b'\n"
            "TWF = TW / 'undeclared_twice.csv'\n"
            "LS = ROOT / 'artifacts' / 'undeclared_listed'\n"
            "LSF = sorted(LS.rglob('*.csv'))\n"
            "def local_read():\n"
            "    loc = ROOT / 'artifacts' / 'local_iwa108'\n"
            "    return loc / 'undeclared_local.csv'\n"
            "def aug_read():\n"
            "    p: pathlib.Path = ROOT / 'artifacts' / 'aug_iwa108'\n"
            "    p /= 'undeclared_aug.csv'\n"
            "    return open(p)\n"
            "X = ROOT / 'data' / '_area_jukyu' / 'tepco_eria_jukyu_2024.csv'\n"
            "M = 'data/meti_demand/6-1-2024.xlsx'\n"
            "T = ROOT / 'data' / 'tohoku' / 'raw' / f'eria_jukyu_{MONTH}.csv'\n", encoding="utf-8")
        # test 13's module: forbidden families named only as directories, or reached through a
        # bound name. Its own module, so its violations are told apart from test 11's.
        planted13 = pathlib.Path(tmp) / "st_iwa108_bare.py"
        planted13.write_text(
            "import pathlib\n"
            "ROOT = pathlib.Path('.')\n"
            "EGC = ROOT / 'data' / 'electricity_survey' / 'egc'\n"
            "DATA = ROOT / 'data'\n"
            "AJ = DATA / '_area_jukyu' / 't_iwa108.csv'\n"
            "HK = DATA / 'hokkaido' / 'raw' / 'area_jukyu.zip'\n"
            "TR = DATA / 'tohoku' / 'raw'\n"
            "LTR = list(TR.glob('*.csv'))\n", encoding="utf-8")
        # test 13's control: a data-root helper and reads below it that name no family, as in
        # dt/ingest/ingest_official_syscapa.py. The bare root must not read as every family.
        planted13c = pathlib.Path(tmp) / "st_iwa108_root.py"
        planted13c.write_text(
            "import os, pathlib\n"
            "ROOT = pathlib.Path('.')\n"
            "def data_dir():\n"
            "    return pathlib.Path(os.environ.get('DT_DATA_DIR') or ROOT / 'data')\n"
            "PUB = ROOT / 'data' / 'kyushu' / 'published' / 'kyuden_henatsuki_csv.zip'\n", encoding="utf-8")
        # test 15's module: listings of a bare root, through a bound name, for data/ and artifacts/.
        planted15 = pathlib.Path(tmp) / "st_iwa108_list.py"
        planted15.write_text(
            "import os, pathlib\n"
            "ROOT = pathlib.Path('.')\n"
            "D = ROOT / 'data'\n"
            "A = ROOT / 'artifacts'\n"
            "L1 = list(D.rglob('*.csv'))\n"
            "L2 = os.listdir(D)\n"
            "L3 = list(A.rglob('*.json'))\n", encoding="utf-8")
        # test 16's module: the root reached through `or`, as in ingest_official_syscapa's
        # data_dir(), then a family below it.
        planted16 = pathlib.Path(tmp) / "st_iwa108_boolop.py"
        planted16.write_text(
            "import os, pathlib\n"
            "ROOT = pathlib.Path('.')\n"
            "B = pathlib.Path(os.environ.get('DT_DATA_DIR') or ROOT / 'data')\n"
            "M = B / 'meti_demand' / 'iwa108_boolop.xlsx'\n", encoding="utf-8")
        real_index = fw._index
        fw._index = lambda: {**real_index(), "st_iwa108_entry": planted, "st_iwa108_bare": planted13,
                             "st_iwa108_root": planted13c, "st_iwa108_list": planted15,
                             "st_iwa108_boolop": planted16}
        fw.ENTRY = base + ["st_iwa108_entry.py", "st_iwa108_bare.py", "st_iwa108_root.py",
                           "st_iwa108_list.py", "st_iwa108_boolop.py"]
        try:
            v10, _, _, u10 = fw.audit()
        finally:
            fw._index = real_index
            fw.ENTRY = base
    # Every way of building a path must be seen: `/`, os.path.join, Path(a, b), joinpath, an
    # f-string, a path under docs/, and a name bound to a directory and used later, resolved
    # at its use (`STORE / f"{v}.json"` in dt/registry/derived.py). The bound-name form names
    # the file, so deleting the use line fails this test: STORE alone would only name the
    # directory. D, a bound directory never used, still counts as a directory of its own.
    # The bare root G is a control and must not be flagged.
    mine = [x for x in u10 if x.startswith("st_iwa108_entry:")]
    forms = {"/ (file)": "undeclared_iwa108.csv (built from parts)", "/ (directory)": "undeclared_iwa108_dir/",
             "os.path.join": "undeclared_join.csv", "Path(a, b)": "undeclared_pathab.csv",
             "joinpath": "undeclared_joinpath_dir/", "f-string": "undeclared_fstr_",
             "docs/": "docs/undeclared_publication.json",
             "a bound name": "artifacts/undeclared_store/undeclared_store_file.csv"}
    missed = [k for k, s in forms.items() if not any(s in x for x in mine)]
    root_flagged = any(x.startswith("st_iwa108_entry: artifacts/ ") for x in mine)
    ok &= show("test 10 paths built from parts reach C17b, in every form, and a bare root does not (IWA-108)",
               not missed and not root_flagged,
               f"forms caught: {len(forms) - len(missed)}/{len(forms)}"
               + (f"; missed {missed}" if missed else "") + ("; ★the bare root was flagged" if root_flagged else ""))
    want = {"data/_area_jukyu/", "data/meti_demand/", "data/tohoku/raw/eria_jukyu_*.csv"}
    got = {f for m, f in v10 if m == "st_iwa108_entry"}
    ok &= show("test 11 forbidden data files are violations: built from parts, a literal (_DATA_RE), "
               "and a pattern (IWA-108)", want <= got, f"caught {sorted(got & want)} of {sorted(want)}")
    # test 12: a read through a bound artifacts/out name is checked file by file (review of
    #   #53). O, and OUT2 (an IfExp, like p0's OUT), are used only in joins. The undeclared
    #   files under them are caught, and the reviewer's case, O / examiner_harmonized_fy2024.csv,
    #   is either undeclared or pulls its producer's reads into C17a. The declared
    #   station_levels_v6.csv is not flagged, and O is neither accepted nor flagged as a whole.
    #   Deleting the use lines leaves O unused, which flags the directory: the control bites.
    secrets = [s for s in ("artifacts/out/secret_iwa108.csv", "artifacts/out/secret2_iwa108.csv")
               if any(s in x for x in mine)]
    examiner = (any("examiner_harmonized_fy2024.csv" in x for x in mine)
                or any(m not in ("st_iwa108_entry", "st_iwa108_bare", "st_iwa108_root",
                                 "st_iwa108_list", "st_iwa108_boolop") for m, _ in v10))
    wrongly = [x for x in mine if "station_levels_v6.csv" in x or x.startswith("st_iwa108_entry: artifacts/out/ ")]
    ok &= show("test 12 a read through a bound artifacts/out name is checked file by file, an IfExp "
               "included (IWA-108)", len(secrets) == 2 and examiner and not wrongly,
               f"undeclared files caught {len(secrets)}/2; the examiner file caught: {examiner}"
               + (f"; ★also flagged {wrongly}" if wrongly else ""))
    # test 13: forbidden families, named only as a directory or reached through a bound name:
    #   a bare family directory (EGC), a read into a family through a bound data/ (AJ, HK),
    #   and a listing of the directory that holds Tohoku's eria_jukyu files (TR.glob).
    want13 = {"data/electricity_survey/egc/", "data/_area_jukyu/", "data/hokkaido/raw/area_jukyu.zip",
              "data/tohoku/raw/eria_jukyu_*.csv"}
    got13 = {f for m, f in v10 if m == "st_iwa108_bare"}
    root13 = sorted(f for m, f in v10 if m == "st_iwa108_root")
    ok &= show("test 13 forbidden families named as a directory or through a bound name are violations, "
               "and a bare data root is not (IWA-108)",
               want13 <= got13 and not root13,
               f"caught {sorted(got13 & want13)} of {sorted(want13)}"
               + (f"; ★the bare root read as {root13}" if root13 else "; the bare root: none"))
    # test 14: the resolution reaches every binding: a chain of names, a name bound twice (both
    #   values), a function local, an annotated `=` followed by `/=`, os.path.join and
    #   .joinpath on a bound directory, and a bare directory passed to a listing call.
    reach = {"a chain": "artifacts/chain_iwa108/undeclared_chain.csv",
             "bound twice (a)": "artifacts/twice_a/undeclared_twice.csv",
             "bound twice (b)": "artifacts/twice_b/undeclared_twice.csv",
             "a function local": "artifacts/local_iwa108/undeclared_local.csv",
             "AnnAssign then /=": "artifacts/aug_iwa108/undeclared_aug.csv",
             "os.path.join(O, …)": "artifacts/out/undeclared_osjoin.csv",
             "O.joinpath(…)": "artifacts/out/undeclared_joinpath_o.csv",
             "a listing call on a bare directory": "artifacts/undeclared_listed/"}
    lost = [k for k, s in reach.items() if not any(s in x for x in mine)]
    ok &= show("test 14 name resolution reaches every binding, and a listed bare directory is undeclared (IWA-108)",
               not lost, f"reached {len(reach) - len(lost)}/{len(reach)}" + (f"; missed {lost}" if lost else ""))
    # test 15: a listing of a bare root lists everything under it (the project lead's ruling on
    #   #53, 2026-09-13): under data/ every forbidden family is a violation, and artifacts/ is
    #   undeclared, since no prefix may name a root. Without the rule both are skipped.
    got15 = {f for m, f in v10 if m == "st_iwa108_list"}
    art15 = any(x.startswith("st_iwa108_list: artifacts/ ") for x in u10)
    ok &= show("test 15 a listing of a bare root is not skipped: data/ reads every family, artifacts/ "
               "is undeclared (IWA-108)", got15 == set(fw.FORBIDDEN_FILES) and art15,
               f"families {len(got15)}/{len(fw.FORBIDDEN_FILES)}; artifacts/ undeclared: {art15}")
    # test 16: a root reached through `or` resolves like an IfExp, so the family below it counts.
    got16 = {f for m, f in v10 if m == "st_iwa108_boolop"}
    ok &= show("test 16 a root reached through `or` resolves, and the family below it is a violation "
               "(IWA-108)", got16 == {"data/meti_demand/"}, f"caught {sorted(got16)}")

    # test 17: the entry set follows the engine registry. Persist reaches the engine through the registry, so no static import does. Everything below is run with ENTRY emptied: the
    #   registry alone must carry the engine, the adapter and the producers of the engine's required inputs into the closure.
    import tempfile

    from dt.engine import registry as _reg
    saved_entry, saved_load, saved_mods = list(fw.ENTRY), fw._load_registry, fw.registered_engine_modules
    fw.ENTRY = []
    c17, _, u17 = fw.scope()[0], None, fw.scope()[2]
    need17 = {"dt.engine.estimate.v6_5", "dt.engine.estimate.v6_5.engine", "dt.engine.estimate.national_estimate", "p0_phantom_lf"}
    ok &= show("test 17a the registry alone reaches the engine, the adapter and the producers of its inputs",
               need17 <= set(c17) and not u17, f"reach {len(c17)} with no static entry; missing {sorted(need17 - set(c17))}")
    fw.registered_engine_modules = lambda: ([], [])
    c17b = fw.scope()[0]
    ok &= show("test 17b without the registry the reach is empty (so 17a is the registry's doing, not an accident of imports)",
               not (need17 & set(c17b)), f"reach {len(c17b)}")
    fw.registered_engine_modules = saved_mods
    fw._load_registry = lambda: [{"entry_point": "dt.engine.nowhere:Gone", "module": "dt.engine.nowhere"}]
    u17c = fw.scope()[2]
    ok &= show("test 17c a registered module outside the module index is undeclared",
               any("dt.engine.nowhere" in x and "not in the module index" in x for x in u17c), f"undeclared {len(u17c)}")
    with tempfile.TemporaryDirectory() as empty:
        fw._load_registry = lambda: _reg.load(empty)
        u17d = fw.scope()[2]
    ok &= show("test 17d an empty registry is undeclared, not an empty pass",
               any("engine registry" in x and "empty registry" in x for x in u17d), f"undeclared {len(u17d)}")
    def _broken():
        raise RuntimeError("cannot read")
    fw._load_registry = _broken
    u17e = fw.scope()[2]
    ok &= show("test 17e an unreadable registry is undeclared", any("engine registry" in x and "cannot read" in x for x in u17e), f"undeclared {len(u17e)}")
    # 17f: both seeds count. A two-entry registry: the champion, and a challenger whose adapter does not import its package statically. With ENTRY empty, the challenger's adapter module
    #   and its package must both be in the reach, and neither is there when the champion is the only entry. (Seeding only champions, or only the adapters, leaves one of them out.)
    adapter, package = "dt.calib.p5_station_lf", "dt.calib.p3_meti_spatial"
    champ = {"entry_point": "dt.engine.estimate.national_estimate:Engine", "module": "dt.engine.estimate.v6_5", "aliases": ["champion"]}
    chall = {"entry_point": f"{adapter}:Engine", "module": package, "aliases": ["challenger"]}
    fw._load_registry = lambda: [champ]
    only_champion = set(fw.scope()[0])
    fw._load_registry = lambda: [champ, chall]
    both = set(fw.scope()[0])
    ok &= show("test 17f a challenger's adapter and its package are both seeded, not only the champion's and not only the adapters",
               {adapter, package} <= both and not ({adapter, package} & only_champion),
               f"champion alone {len(only_champion)}, with the challenger {len(both)}; missing {sorted({adapter, package} - both)}")
    fw.ENTRY, fw._load_registry = saved_entry, saved_load

    # test 18 (issue #1751): a module that reaches a validation reader through importlib.import_module or
    #   __import__ with a literal name is followed like an import statement. sync_canonical did this to
    #   coverage_reconcile and C17 saw nothing.
    import tempfile
    idx18 = {"dt.validate.coverage_reconcile": pathlib.Path("x.py"), "dt.core.repo": pathlib.Path("y.py")}
    with tempfile.TemporaryDirectory() as td:
        def reach(src):
            f = pathlib.Path(td) / "m.py"
            f.write_text(src, encoding="utf-8")
            return fw._local_imports(f, idx18)
        cases = {
            "importlib.import_module": 'import importlib\nimportlib.import_module("dt.validate.coverage_reconcile")\n',
            "import_module": 'from importlib import import_module\nimport_module("dt.validate.coverage_reconcile")\n',
            "__import__": '__import__("dt.validate.coverage_reconcile")\n',
        }
        hit = {k: "dt.validate.coverage_reconcile" in reach(v) for k, v in cases.items()}
        miss = reach('import importlib\nname = "dt.validate.coverage_reconcile"\nimportlib.import_module(name)\n')
    ok &= show("test 18 a literal dynamic import is followed like an import statement",
               all(hit.values()), f"{hit}")
    ok &= show("test 18b a computed dynamic import is not guessed at (stated limit, not a silent pass)",
               "dt.validate.coverage_reconcile" not in miss, "the name is a variable: not followed")

    # test 19 (issue #1751): lab_data.estimation_run.t2_capture_pct holds a value derived from an examiner statistic (EGC sales), written on the validation side
    #   (dt/validate/publish_capture.py). It stays out of the estimating closure's producers only because no module of the closure reads it. That was a
    #   reason string; this makes it a check. A module of the closure that names the column in code (a name, an attribute or a string that is not a docstring) fails.
    #   Comments and docstrings are not code and are not looked at.
    import ast as _ast

    def names_t2(src):
        tree = _ast.parse(src)
        doc = set()
        for node in _ast.walk(tree):
            if isinstance(node, (_ast.Module, _ast.FunctionDef, _ast.AsyncFunctionDef, _ast.ClassDef)) and node.body:
                first = node.body[0]
                if isinstance(first, _ast.Expr) and isinstance(first.value, _ast.Constant) and isinstance(first.value.value, str):
                    doc.add(id(first.value))
        for node in _ast.walk(tree):
            if isinstance(node, _ast.Constant) and isinstance(node.value, str) and id(node) not in doc and "t2_capture_pct" in node.value:
                return True
            if isinstance(node, _ast.Name) and node.id == "t2_capture_pct":
                return True
            if isinstance(node, _ast.Attribute) and node.attr == "t2_capture_pct":
                return True
        return False

    idx19 = fw._index()
    closure19 = fw.scope()[0]
    readers = sorted(m for m in closure19 if m in idx19 and names_t2(idx19[m].read_text(encoding="utf-8", errors="replace")))
    ok &= show("test 19 no module of the estimating closure names t2_capture_pct in code", not readers,
               f"{len(closure19)} modules in scope / reading it: {readers}" if readers else f"{len(closure19)} modules in scope, none names it")
    mutant = {
        "a SQL string": 'q("SELECT t2_capture_pct FROM lab_data.estimation_run")' + chr(10),
        "an attribute": "x = row.t2_capture_pct" + chr(10),
        "a name": "t2_capture_pct = 1" + chr(10),
    }
    caught = {k: names_t2(v) for k, v in mutant.items()}
    ok &= show("test 19b the check bites: a mutant that names the column in code is caught", all(caught.values()), f"{caught}")
    harmless = names_t2('"""the capture, t2_capture_pct, is written elsewhere."""' + chr(10) + "# t2_capture_pct" + chr(10) + "x = 1" + chr(10))
    ok &= show("test 19c a docstring or a comment is not a reader", not harmless, "not flagged")

    # test 20 (2026-11-28): a dbt model named as a producer ("dbt:<model>") is followed, not recorded and left. A temporary dbt project is
    #   written: a copy of the real one (so the real producers still resolve), with an extra model path, a macro in a subdirectory, fixture
    #   sources, views and models planted in it. It is read through the real reader (_dbt_project, firewall_check's source_documents), with
    #   fw.DBT_DIR pointed at it, and its models are planted behind canonical.substation_pv, a table the engine reads. No tracked file is touched.
    import shutil

    import yaml as _yaml
    real_dir = fw.DBT_DIR
    with tempfile.TemporaryDirectory() as tmp:
        proj = pathlib.Path(tmp) / "dbt"
        shutil.copytree(real_dir / "models", proj / "models")
        shutil.copytree(real_dir / "macros", proj / "macros")
        shutil.copy(real_dir / "grants.yml", proj / "grants.yml")
        conf = _yaml.safe_load((real_dir / "dbt_project.yml").read_text(encoding="utf-8"))
        conf["model-paths"] = list(conf.get("model-paths") or ["models"]) + ["st_more_models"]
        (proj / "dbt_project.yml").write_text(_yaml.safe_dump(conf), encoding="utf-8")
        inputs = _yaml.safe_load((proj / "models" / "sources_inputs.yml").read_text(encoding="utf-8"))
        inputs["sources"] += [
            {"name": "st", "schema": "public_data", "tables": [{"name": "census", "identifier": "census_mesh_1km"},
                                                               {"name": "meti", "identifier": "meti_demand_stats"}]},
            {"name": "st_view", "schema": "canonical", "tables": [{"name": "barrier", "identifier": "st_c17_barrier"},
                                                                  {"name": "nofrom", "identifier": "st_c17_nofrom"}]},
            {"name": "st_tmpl", "schema": "{{ var('st_schema') }}", "tables": [{"name": "t"}]},
        ]
        (proj / "models" / "sources_inputs.yml").write_text(_yaml.safe_dump(inputs), encoding="utf-8")
        grants = _yaml.safe_load((proj / "grants.yml").read_text(encoding="utf-8"))
        grants.setdefault("views_by_migration", {})["999"] = {"canonical.st_c17_barrier": {"from": "validation.flow_lt_truth"},
                                                              "canonical.st_c17_nofrom": {"columns": ["k"]}}
        (proj / "grants.yml").write_text(_yaml.safe_dump(grants), encoding="utf-8")
        (proj / "macros" / "st_sub").mkdir()
        (proj / "macros" / "st_sub" / "st_c17.sql").write_text(
            "{% macro st_c17_reader() %}select k from public_data.occto_supply_demand{% endmacro %}\n"
            "{% macro st_c17_arg(rel) %}select * from {{ rel }}{% endmacro %}\n", encoding="utf-8")
        (proj / "st_more_models").mkdir()
        fixture = {
            "st_c17_clean": "select * from {{ source('st', 'census') }}",
            "st_c17_top": "select * from {{ ref('st_c17_meti') }} join {{ ref('st_c17_view') }} using (k) join {{ ref('st_c17_macro') }} using (k)",
            "st_c17_meti": "select * from {{ source('st', 'meti') }}",
            "st_c17_view": "select * from {{ source('st_view', 'barrier') }}",
            "st_c17_macro": "select * from ({{ st_c17_reader() }}) x",
            "st_c17_argcall": "select * from ({{ st_c17_arg('public_data.st_c17_undeclared') }}) x",
            "st_c17_broken": "select * from {{ source('st', 'nowhere') }} join {{ ref('st_c17_absent') }} using (k)",
            "st_c17_unknown": "select * from {{ st_c17_not_a_macro('x') }}",
            "st_c17_dispatch": "select * from {{ adapter.dispatch('st_c17_reader')() }}",
            "st_c17_package": "select {{ dbt_utils.star(ref('st_c17_clean')) }} from {{ ref('st_c17_clean') }}",
            "st_c17_bare": "{% set s = source %}select * from {{ s('st', 'census') }}",
            "st_c17_context": "select * from {{ context['source']('st', 'census') }}",
            "st_c17_tmpl": "select * from {{ source('st_tmpl', 't') }}",
            "st_c17_noview": "select * from {{ source('st_view', 'nofrom') }}",
        }
        for name, sql in fixture.items():
            folder = "st_more_models" if name == "st_c17_macro" else "models"
            (proj / folder / f"{name}.sql").write_text(sql + "\n", encoding="utf-8")
        key20 = "canonical.substation_pv"
        saved20 = fw.TABLE_PROVENANCE[key20]

        def run20(producer):
            fw.DBT_DIR = proj
            fw.TABLE_PROVENANCE[key20] = (producer, "self-test")
            try:
                return (*fw.audit(), fw.scope()[1])
            finally:
                fw.DBT_DIR = real_dir
                fw.TABLE_PROVENANCE[key20] = saved20
        v20 = set(run20(("dbt:st_c17_top", "dbt:st_c17_clean"))[0])
        u20 = {name: run20(f"dbt:{name}")[3] for name in ("st_c17_argcall", "st_c17_broken", "st_c17_unknown", "st_c17_dispatch", "st_c17_package", "st_c17_bare",
                                                          "st_c17_context", "st_c17_tmpl", "st_c17_noview", "st_c17_nothing")}
        g20 = run20("dbt:st_c17_clean")
        saved_allow = dict(fw.ALLOW)
        fw.ALLOW["dbt:st_c17_clean"] = ({"public_data.meti_demand_stats"}, "self-test")
        try:
            a20 = run20("dbt:st_c17_clean")[0]
        finally:
            fw.ALLOW.clear()
            fw.ALLOW.update(saved_allow)

        # three projects with one thing declared twice each, read directly
        def twice(kind):
            d = pathlib.Path(tmp) / f"twice_{kind}"
            shutil.copytree(proj, d)
            if kind == "model":
                (d / "st_more_models" / "st_c17_clean.sql").write_text("select 1\n", encoding="utf-8")
            elif kind == "macro":
                (d / "macros" / "st_sub" / "st_c17_again.sql").write_text("{% macro st_c17_reader() %}select 1{% endmacro %}\n", encoding="utf-8")
            else:
                doc = _yaml.safe_load((d / "models" / "sources.yml").read_text(encoding="utf-8"))
                doc["sources"].append({"name": "st", "schema": "public_data", "tables": [{"name": "census"}]})
                (d / "models" / "sources.yml").write_text(_yaml.safe_dump(doc), encoding="utf-8")
            return fw._dbt_project(d)["problems"]
        twice20 = {kind: twice(kind) for kind in ("model", "macro", "source")}
        with tempfile.TemporaryDirectory() as empty20:
            unread = fw._dbt_project(empty20)["problems"]
    real20 = fw._dbt_project()["problems"]

    def says(name, text):
        return any(text in x for x in u20[name])
    ok &= show("test 20a a dbt model whose source reaches an examiner statistic, behind a ref, is a violation",
               ("dbt:st_c17_meti", "public_data.meti_demand_stats") in v20, f"violations {sorted(v20)}")
    ok &= show("test 20b a source read through a view of views_by_migration reaches what the view reads",
               ("dbt:st_c17_view", "validation.flow_lt_truth") in v20, f"violations {sorted(v20)}")
    ok &= show("test 20c a project macro the model calls, from a subdirectory of macro-paths and from a model of a second model path, is read as part of it",
               ("dbt:st_c17_macro", "public_data.occto_supply_demand") in v20, f"violations {sorted(v20)}")
    ok &= show("test 20d a schema.table passed as a string to a macro is a relation the model reads, so an undeclared one is undeclared",
               says("st_c17_argcall", "dbt:st_c17_argcall: table public_data.st_c17_undeclared"), f"undeclared {u20['st_c17_argcall']}")
    ok &= show("test 20e a source no declaration resolves and a ref to no model are each undeclared",
               says("st_c17_broken", "source('st', 'nowhere') is declared nowhere") and says("st_c17_broken", "ref('st_c17_absent') names no model"),
               f"undeclared {u20['st_c17_broken']}")
    ok &= show("test 20f a producer that names no dbt model is undeclared",
               says("st_c17_nothing", "dbt model dbt:st_c17_nothing does not exist"), f"undeclared {u20['st_c17_nothing']}")
    ok &= show("test 20g a Jinja call that is neither a project macro nor an allowed dbt name is undeclared",
               says("st_c17_unknown", "st_c17_not_a_macro(...) is neither a project macro"), f"undeclared {u20['st_c17_unknown']}")
    ok &= show("test 20h adapter.dispatch and a package's macro (dotted calls) are undeclared",
               says("st_c17_dispatch", "adapter.dispatch(...) is dotted") and says("st_c17_package", "dbt_utils.star(...) is dotted"),
               f"undeclared {u20['st_c17_dispatch'] + u20['st_c17_package']}")
    ok &= show("test 20i a bare source (set to a name and called through it) and context['source'] are undeclared",
               says("st_c17_bare", "a bare `source`") and says("st_c17_context", "a bare `context`"), f"undeclared {u20['st_c17_bare'] + u20['st_c17_context']}")
    ok &= show("test 20j a source whose schema is templated is undeclared", says("st_c17_tmpl", "templated or empty schema or identifier"),
               f"undeclared {u20['st_c17_tmpl']}")
    ok &= show("test 20k a view of views_by_migration with no `from` is undeclared", says("st_c17_noview", "names no relation it reads"),
               f"undeclared {u20['st_c17_noview']}")
    ok &= show("test 20l a model, a macro and a source declared twice are each a problem",
               any("the model st_c17_clean is defined twice" in x for x in twice20["model"])
               and any("the macro st_c17_reader is defined twice" in x for x in twice20["macro"])
               and any("source('st', 'census') is declared twice" in x for x in twice20["source"]), f"{twice20}")
    ok &= show("test 20m a clean chain is green: no violation, nothing undeclared, the model in the closure, its table among the inputs",
               not g20[0] and not g20[3] and "dbt:st_c17_clean" in g20[2] and "public_data.census_mesh_1km" in g20[4],
               f"violations {g20[0]}, undeclared {g20[3]}, in closure {'dbt:st_c17_clean' in g20[2]}")
    ok &= show("test 20n an ALLOW key that names a dbt model is refused, as a violation",
               any(m == "dbt:st_c17_clean" and "ALLOW names a dbt model" in t for m, t in a20), f"violations {a20}")
    ok &= show("test 20o a dbt project that cannot be read is a problem, not an empty pass; the real project reads with none",
               any("could not be read" in x for x in unread) and not real20, f"unreadable {unread}; real {real20}")

    v, _, _, u = fw.audit()
    ok &= show("control: with the swaps undone, the verdict is what it was before the tests",
               sorted(v) == sorted(v0) and sorted(u) == sorted(u0),
               f"{len(v)} violations (baseline {len(v0)}) / {len(u)} undeclared (baseline {len(u0)})")

    print("\nverdict:", "C17 bites (effective)" if ok else "★C17 is disabled: treat the firewall as absent until it is fixed")

    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
