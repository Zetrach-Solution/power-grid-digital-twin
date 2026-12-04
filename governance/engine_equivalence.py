#!/usr/bin/env python3
"""Prove that a code change leaves every area's estimate unchanged (IWA-102).

`governance/golden.py --check` re-reads the stored tables and hashes the input
files. It never runs the engine, so a change that moves the estimate passes it until
someone re-persists: the stored table has not moved because nothing re-ran. That is a
checker passing by looking at nothing. This one runs the engine.

What it proves. For two commits it runs `compute_region` for every area and compares
what `compute_region` hands to persist: stations, net, gross, pv, src, covered and
f_src, and the intermediates R, cov and lev,
compared label-aligned (their row order follows the database and is not part of the
result; their labels and values are). It does not run persist, so persist's own
writing code is not covered. What is covered is everything `compute_region` executes:
dt/engine, and the dt/core, dt/db and dt/config code it calls, conf/, and the tracked
input files it reads. The database is read, not written.

  1. Both revisions are resolved first. Identical trees, or a dirty dt/, conf/ or
     artifacts/ while --head is the checked-out commit (HEAD, @, the branch name or its
     sha), stop it before anything runs: the first would compare a commit with itself,
     the second would miss uncommitted changes.
  2. Each commit is exported with `git archive` into a temporary directory and run in
     a fresh interpreter, so no module state carries between runs (the engine keeps
     TEPCO's fit for the areas that fall back on it). Areas run in REGIONS order,
     TEPCO first, as persist runs them. An area with no stations, or no finite values
     in net, gross or pv, is an error, not a pass.
  3. The head runs twice first: the determinism pre-check runs the head, not the
     base. The spread between the two runs is printed per area.
  4. Then the base. SAME, or the first difference: area, field, and where.

**Exact mode is the proof.** Until 2026-09-13 the engine was not deterministic: its
float sums followed the order the database returned rows in, and two runs could differ
in the last bit (up to 8.53e-14 MW in TEPCO on 2026-09-12). With the row order fixed,
exact mode reported SAME for all ten areas, 23a0f68 against 33af8f1, on 2026-09-13.
--tolerance is only for a change that states itself as a determinism fix (decision 0008
§1.3), and then the per-area spread is quoted with the result.

--tolerance takes no value: it relaxes the value fields (net, gross, pv, R, cov, lev)
to |a - b| <= 1e-9 MW, a millionth of a watt. The station list and order, the labels
of R, cov and lev, src, covered, f_src and the hours stay exact. A caller cannot
choose a looser threshold; that would loosen the check.

--self-test scales net by one part in a million just before compute_region returns and
requires DIFFERENT, exactly and under the tolerance. The tolerance mode is the one that
proves the check bites: the exact mode could also be tripped by run-to-run noise. It
proves this in two parts:

  a. No database. A stand-in engine is written into a temporary tree around the head
     engine's own final `return dict(...)`, copied verbatim, so the perturbation has to
     find the head's anchor. It runs through the same --dump child and comparison as a
     real run: two plain runs must come out SAME, the perturbed run DIFFERENT. Before
     that, the perturbed head engine must parse, with the nudge as the one statement
     added, just before that return.
  b. The database. The head engine itself, plain and perturbed, as in a comparison.

Part b is skipped only on a host that declares it has no database (DT_DB_CONTAINER=
none-no-db and no DT_DSN, as the CI jobs without one set them; the guard of the result
runs this self-test there), and the output says so. A database that is named but does
not answer is a failed run, not a skip. It exits 0 when every part that ran catches the
perturbation, and 2 when one misses it: a check that does not bite cannot be trusted,
which is not the same as finding a difference.

    python governance/engine_equivalence.py --base REV [--head REV] [--areas A,B] [--tolerance]
    python governance/engine_equivalence.py --self-test [--head REV] [--areas A,B]

Each run keeps one file per area and a sha256 of every field, about 1.5 GB in a
temporary directory removed at the end. A full comparison runs the engine three times,
about four minutes each on this host.

Exit 0 SAME, 1 DIFFERENT, 2 cannot compare (same tree, dirty tree, unknown revision,
not deterministic, an empty area, a run that failed, or a self-test that does not bite).
"""
import argparse
import ast
import hashlib
import io
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[1]
ENGINE = "dt/engine/estimate/v6_5/engine.py"
TOLERANCE = 1e-9                         # MW; the only tolerance there is
WATCHED = ("dt", "conf", "artifacts")    # a dirty tree here is refused when --head is HEAD
NO_DATABASE = "none-no-db"               # the DT_DB_CONTAINER of the CI jobs that have no database

# name -> kind. "labels" and "exact" are compared exactly; "values" may be relaxed.
FIELDS = {"stations": "labels", "net": "values", "gross": "values", "pv": "values",
          "src": "exact", "covered": "exact", "f_src": "exact",
          "R_cols": "labels", "R": "values", "cov_index": "labels", "cov_cols": "labels", "cov": "values",
          "lev_index": "labels", "lev": "values"}   # labels first, so a changed label set is named as such
VALUES = tuple(f for f, k in FIELDS.items() if k == "values")
_STATION_ROWS = ("net", "gross", "pv", "src")   # n_stations x ... , row i is stations[i]

# The self-test's perturbation goes in just before compute_region returns. The anchor is that return's opening and its first five
# keys in order; any whitespace, a line break included, may stand between them, so the formatter's layout of the call does not move it.
_RETURN = re.compile(r"^    return dict\(\s*stations=common,\s*net=net,\s*gross=gross,\s*pv=PVmat,\s*src=src,", re.MULTILINE)
_NUDGE = "    net = net * (1.0 + 1e-6)   # engine_equivalence self-test: a perturbed engine\n"


class CannotCompare(Exception):
    """Exit 2: the comparison would mean nothing."""


# ── pure parts, unit-tested ────────────────────────────────────────────────────

def perturb(source):
    """The engine's source with net scaled just before compute_region returns."""
    found = len(_RETURN.findall(source))
    if found != 1:
        raise CannotCompare(f"self-test: the return of compute_region was found {found} "
                            f"times, not once; update _RETURN to match {ENGINE}")
    return _RETURN.sub(lambda m: _NUDGE + m.group(0), source)


def digest(value):
    """sha256 of a field, over its dtype, shape and bytes, so equal digests mean equal bits."""
    a = np.ascontiguousarray(np.asarray(value))
    h = hashlib.sha256(f"{a.dtype.str}{a.shape}".encode())
    h.update(a.tobytes())
    return h.hexdigest()


def _unequal(x, y, tol=0.0):
    """Indices where two arrays differ. NaN equals NaN, equal infinities are equal; floats within `tol`."""
    x, y = np.asarray(x), np.asarray(y)
    if x.dtype.kind in "fc" and y.dtype.kind in "fc":
        same = (x == y) | (np.isnan(x) & np.isnan(y))
        if tol:
            with np.errstate(invalid="ignore"):
                same |= np.abs(x - y) <= tol
        return np.argwhere(~same)
    return np.argwhere(x != y)


def _where(area, field, idx, a, hours):
    """Words for where a difference is."""
    if field in _STATION_ROWS and len(idx) >= 1:
        w = f", station {a['stations'][idx[0]]}"
        if len(idx) == 2:
            w += f", hour {hours[idx[1]] if hours is not None else idx[1]}"
        return w
    if field == "covered":
        return f", hour {hours[idx[0]] if hours is not None else idx[0]}"
    if field == "R" and len(idx) == 2:
        return f", hour {hours[idx[0]] if hours is not None else idx[0]}, column {a['R_cols'][idx[1]]}"
    if field == "cov" and len(idx) == 2:
        return f", station {a['cov_index'][idx[0]]}, column {a['cov_cols'][idx[1]]}"
    if field == "lev" and len(idx) == 1:
        return f", station {a['lev_index'][idx[0]]}"
    return f", at {idx}"


def first_difference(a, b, hours=None, tol=0.0):
    """None when the two runs agree, otherwise the first difference as a sentence.

    `a` and `b` map area -> {field: value}. `tol` relaxes only VALUES. Labels are
    compared before the values they label, so a reordered station list is named as such.
    """
    for area in list(a) + [u for u in b if u not in a]:
        if area not in a or area not in b:
            return f"{area}: present in only one run"
        ra, rb = a[area], b[area]
        for field in FIELDS:
            if field not in ra and field not in rb:
                continue
            if (field in ra) != (field in rb):
                return f"{area}: {field} is in only one run"
            x, y = np.asarray(ra[field]), np.asarray(rb[field])
            if FIELDS[field] == "labels" and x.shape != y.shape:
                return f"{area}: {field} has {x.size} entries against {y.size}"
            if x.shape != y.shape:
                return f"{area}: {field} has shape {x.shape} against {y.shape}"
            bad = _unequal(x, y, tol if field in VALUES else 0.0)
            if len(bad):
                idx = tuple(int(k) for k in bad[0])
                beyond = f" beyond {tol:g}" if tol and field in VALUES else ""
                return (f"{area}{_where(area, field, idx, ra, hours)}: {field} {x[idx]!r} against {y[idx]!r} "
                        f"({len(bad)} value(s) differ{beyond})")
    return None


def spread(a, b):
    """For one area: (largest |a - b| in MW over net, gross and pv, stations touched, other fields that differ)."""
    worst, rows = 0.0, np.zeros(len(a["stations"]), dtype=bool)
    for field in ("net", "gross", "pv"):              # MW; the intermediates are named below
        x, y = np.asarray(a[field], dtype=float), np.asarray(b[field], dtype=float)
        if x.shape != y.shape:
            return float("inf"), len(rows), [field]
        with np.errstate(invalid="ignore"):
            d = np.abs(x - y)
        d[(x == y) | (np.isnan(x) & np.isnan(y))] = 0.0
        d[np.isnan(d)] = np.inf
        if d.size:
            worst = max(worst, float(d.max()))
            if field in _STATION_ROWS:
                rows |= (d > 0).any(axis=1) if d.ndim == 2 else (d > 0)
    others = [f for f in FIELDS if f not in ("net", "gross", "pv") and f in a and f in b
              and not np.array_equal(np.asarray(a[f]), np.asarray(b[f]))]
    return worst, int(rows.sum()), others


FINITE = ("net", "gross", "pv")          # each must have a finite value somewhere


def check_manifest(m, label):
    """Raise CannotCompare for an area with no stations, or no finite values in net, gross or pv."""
    for area in m["areas"]:
        s = m["stats"][area]
        empty = [f for f in FINITE if s["finite"][f] == 0]
        if s["stations"] == 0 or empty:
            raise CannotCompare(f"the {label} run has {s['stations']} stations in {area}"
                                + (f" and no finite values in {', '.join(empty)}" if empty else "")
                                + ": an empty area would compare equal to anything")


def self_test_verdict(caught):
    """0 when the perturbed engine was caught in every mode, else CannotCompare.

    `caught` is [(mode, first difference or None)]. A self-test that misses means the
    check cannot be trusted: exit 2, not DIFFERENT (1), since nothing about the engine
    was found to differ.
    """
    missed = [mode for mode, diff in caught if not diff]
    if missed:
        raise CannotCompare(f"self-test: the perturbed engine came out SAME ({', '.join(missed)}); "
                            f"the check does not bite")
    return 0


def no_database():
    """True only when this host declares that it has no database: DT_DB_CONTAINER is NO_DATABASE and DT_DSN is empty."""
    return os.environ.get("DT_DB_CONTAINER") == NO_DATABASE and not os.environ.get("DT_DSN")


def _compute_region(tree):
    fn = next((n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "compute_region"), None)
    if fn is None:
        raise CannotCompare(f"self-test: {ENGINE} has no module-level compute_region")
    return fn


def final_return(source):
    """((first line, last line) of compute_region's final `return dict(...)`, {key: variable}), read from the syntax tree.

    The stand-in engine of the self-test copies that statement verbatim, so every key must be
    given by a plain variable, and the keys must be RESULT_KEYS.
    """
    try:
        fn = _compute_region(ast.parse(source))
    except SyntaxError as e:
        raise CannotCompare(f"self-test: {ENGINE} does not parse: {e}") from e
    ret = fn.body[-1]
    call = ret.value if isinstance(ret, ast.Return) else None
    if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id == "dict" and not call.args):
        raise CannotCompare("self-test: compute_region does not end in `return dict(key=variable, ...)`")
    names = {}
    for k in call.keywords:
        if k.arg is None or not isinstance(k.value, ast.Name):
            raise CannotCompare(f"self-test: compute_region's return gives {k.arg or '**'} by an expression, not a variable; "
                                f"the self-test's stand-in engine cannot copy it")
        names[k.arg] = k.value.id
    if set(names) != RESULT_KEYS or len(set(names.values())) != len(names):
        raise CannotCompare(f"self-test: compute_region returns {sorted(names)}, this tool compares {sorted(RESULT_KEYS)}: "
                            f"update RESULT_KEYS, FIELDS and fields_of together")
    return (ret.lineno, ret.end_lineno), names


def check_perturbation(source):
    """perturb(source), refused unless the nudge is the one statement it adds, just before compute_region's final return."""
    out = perturb(source)
    if out.replace(_NUDGE, "", 1) != source:
        raise CannotCompare("self-test: the perturbation changed more of the engine than the nudge")
    try:
        body = _compute_region(ast.parse(out)).body
    except SyntaxError as e:
        raise CannotCompare(f"self-test: the perturbed engine does not parse: {e}") from e
    nudge = ast.dump(ast.parse(_NUDGE.strip()).body[0])
    if len(body) < 2 or not isinstance(body[-1], ast.Return) or ast.dump(body[-2]) != nudge:
        raise CannotCompare("self-test: the nudge did not land as the statement just before compute_region's final return")
    return out


# The self-test's stand-in engine: what dump() imports from a tree, with no database. Its compute_region ends in the
# head engine's own final return, copied verbatim; the lines before it give each returned variable a fixed value.
_STAND_IN = '''"""engine_equivalence self-test: a stand-in engine around the head engine's own final return. No database."""
import numpy as np
import pandas as pd

REGIONS = ["TEPCO", "STAND_IN"]
IDX = pd.date_range("2024-04-01", periods=24, freq="h")


def _values(U):
    n = 3 if U == "TEPCO" else 2
    st = [f"{U}-{i}" for i in range(n)]
    net = 10.0 + np.arange(n * len(IDX), dtype=float).reshape(n, len(IDX)) / 7.0
    pv = np.zeros_like(net)
    pv[:, 8:16] = 1.5
    return {"stations": st, "net": net, "gross": net + pv, "pv": pv, "src": np.array(["z2"] * n),
            "covered": np.ones(len(IDX), dtype=bool), "f_src": "own",
            "R": pd.DataFrame(net.T, index=IDX, columns=st),
            "cov": pd.DataFrame(np.ones((n, 2)), index=st, columns=["hh", "pv"]),
            "lev": pd.Series(np.arange(n, dtype=float) + 1.0, index=st)}


def compute_region(U, blend=True):
    _values_of_U = _values(U)
'''


def stand_in_engine(source):
    """The text of the stand-in engine for the head engine `source`."""
    (first, last), names = final_return(source)
    assign = "".join(f"    {var} = _values_of_U[{key!r}]\n" for key, var in names.items())
    ret = "".join(source.splitlines(keepends=True)[first - 1:last])
    return _STAND_IN + assign + ret.rstrip("\n") + "\n"


def canon_table(values, index, columns):
    """(values, index labels, column labels) sorted by label, rows and columns.

    R, cov and lev come back with their rows in whatever order the database returned
    them (covariates() ends in GROUP BY with no ORDER BY; IWA-101). compute_region reads
    them by label, so their order is not part of the result. A different label set, or a
    different value under the same label, still differs. A Series passes columns=None.
    """
    v = np.asarray(values, dtype=float)
    idx = np.array([str(x) for x in index])
    ri = np.argsort(idx, kind="stable")
    v, idx = v[ri], idx[ri]
    if columns is None:
        return v, idx, None
    cols = np.array([str(x) for x in columns])
    ci = np.argsort(cols, kind="stable")
    return v[:, ci], idx, cols[ci]


# ── git ────────────────────────────────────────────────────────────────────────

def _git(*args):
    p = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, timeout=120)
    return p.returncode, p.stdout.decode("utf-8", "replace").strip(), p.stderr.decode("utf-8", "replace").strip()


def resolve(rev):
    rc, sha, err = _git("rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}")
    if rc or not sha:
        raise CannotCompare(f"{rev!r} is not a commit here")
    return sha


def tree_of(rev):
    return _git("rev-parse", f"{rev}^{{tree}}")[1]


def dirty_watched():
    """Paths under WATCHED with uncommitted changes, tracked or not."""
    _, out, _ = _git("status", "--porcelain", "--", *WATCHED)
    return [l[3:] for l in out.splitlines() if l.strip()]


def export(rev, into):
    """The tree at `rev`, extracted into `into`. Tracked files only."""
    p = subprocess.run(["git", "archive", "--format=tar", rev], cwd=ROOT, capture_output=True, timeout=300)
    if p.returncode:
        raise CannotCompare(f"git archive {rev}: {p.stderr.decode('utf-8', 'replace').strip()}")
    with tarfile.open(fileobj=io.BytesIO(p.stdout)) as t:
        t.extractall(into, filter="data")


# ── running the engine at a commit ─────────────────────────────────────────────

def run(tree, areas, out, label):
    """compute_region for `areas` in a fresh interpreter importing the engine in `tree`."""
    t = time.time()
    out.mkdir(parents=True)
    cmd = [sys.executable, str(pathlib.Path(__file__).resolve()), "--dump", str(tree), str(out)]
    if areas:
        cmd += ["--areas", ",".join(areas)]
    p = subprocess.run(cmd, cwd=tree, capture_output=True, timeout=7200)
    if p.returncode:
        err = (p.stderr or p.stdout).decode("utf-8", "replace").strip().splitlines()
        raise CannotCompare(f"the {label} run failed: " + " | ".join(err[-3:]))
    m = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    print(f"  {label:<10} {time.time() - t:6.0f} s  [{m.get('run_through', 'direct')}]  "
          + ", ".join(f"{u} {m['stats'][u]['stations']}" for u in m["areas"]), flush=True)
    check_manifest(m, label)
    return m


def caught_modes(m1, d1, mp, dp, what):
    """[(mode, first difference or None)] for a plain run against a perturbed one, exactly and under the tolerance."""
    caught = []
    for t, name in ((0.0, "exact"), (TOLERANCE, f"within {TOLERANCE:g} MW (the proof)")):
        diff = compare(m1, d1, mp, dp, t)
        print(f"  {name}: the perturbed {what} is caught: {diff}" if diff
              else f"  ★{name}: the perturbed {what} came out SAME; the check does not bite")
        caught.append((name, diff))
    return caught


def stand_in_self_test(source, work):
    """Part a of the self-test, no database: [(mode, first difference or None)] for the stand-in engine built from `source`.

    The stand-in runs twice plain, which must come out SAME (else the comparison reports a difference where there
    is none), then once perturbed. CannotCompare when the head engine's return cannot be copied or perturbed.
    """
    check_perturbation(source)
    tree = work / "tree"
    eng = tree / ENGINE
    eng.parent.mkdir(parents=True)
    for d in pathlib.PurePosixPath(ENGINE).parents:
        if str(d) != ".":
            (tree / d / "__init__.py").write_text("", encoding="utf-8")
    eng.write_text(stand_in_engine(source), encoding="utf-8")
    m1 = run(tree, None, work / "s1", "stand-in")
    m2 = run(tree, None, work / "s2", "stand-in again")
    diff = compare(m1, work / "s1", m2, work / "s2")
    if diff:
        raise CannotCompare(f"self-test: two plain runs of the stand-in engine differ ({diff}); "
                            f"the comparison reports a difference where there is none")
    eng.write_text(check_perturbation(eng.read_text(encoding="utf-8")), encoding="utf-8")
    mp = run(tree, None, work / "sp", "stand-in perturbed")
    return caught_modes(m1, work / "s1", mp, work / "sp", "stand-in engine")


def area_arrays(out, area):
    with np.load(out / f"{area}.npz", allow_pickle=False) as z:
        return {f: np.array(z[f]) for f in z.files}


def compare(ma, da, mb, db, tol=0.0):
    """None when the runs agree; otherwise the first difference, located from the arrays."""
    if ma["areas"] != mb["areas"]:
        return f"the runs cover {ma['areas']} and {mb['areas']}"
    if ma["hours"] != mb["hours"]:
        first = next((i for i, (x, y) in enumerate(zip(ma["hours"], mb["hours"])) if x != y), None)
        return (f"the hours differ ({len(ma['hours'])} against {len(mb['hours'])}"
                + (f"; first at {first}: {ma['hours'][first]} against {mb['hours'][first]})" if first is not None else ")"))
    for area in ma["areas"]:
        if ma["digests"][area] != mb["digests"][area]:
            diff = first_difference({area: area_arrays(da, area)}, {area: area_arrays(db, area)}, ma["hours"], tol)
            if diff:
                return diff
            if not tol:
                return f"{area}: the digests differ but no value does (dtype or shape?)"
    return None


def report_spread(ma, da, mb, db):
    for area in ma["areas"]:
        n = ma["stats"][area]["stations"]
        if ma["digests"][area] == mb["digests"][area]:
            print(f"    {area:<9} {n:5} stations  identical")
            continue
        worst, rows, others = spread(area_arrays(da, area), area_arrays(db, area))
        extra = f"; also differs in {', '.join(others)}" if others else ""
        if worst == 0 and others:
            print(f"    {area:<9} {n:5} stations  values identical; differs in {', '.join(others)}")
        else:
            print(f"    {area:<9} {n:5} stations  differs: largest {worst:.3g} MW, in {rows} station(s){extra}")


def _labels(x):
    return np.array([str(s) for s in x])


# The keys compute_region returns (the final `return dict(...)` in the engine). A key
# added there, or dropped, stops the tool instead of going silently uncompared.
RESULT_KEYS = frozenset({"stations", "net", "gross", "pv", "src", "covered", "f_src", "R", "cov", "lev"})


def fields_of(r):
    """The compared fields of one compute_region result, as plain arrays (no objects).

    R, cov and lev are stored label-aligned: R by column (its hours stay in IDX order),
    cov and lev by station. A result whose keys are not RESULT_KEYS cannot be compared.
    """
    if set(r) != RESULT_KEYS:
        raise CannotCompare(f"compute_region returned keys this tool does not compare "
                            f"{sorted(set(r) - RESULT_KEYS)} and lacks {sorted(RESULT_KEYS - set(r))}: "
                            f"update RESULT_KEYS, FIELDS and fields_of together")
    R, cov, lev = r["R"], r["cov"], r["lev"]
    rv_t, r_cols, _ = canon_table(np.asarray(R.values, dtype=float).T, R.columns, None)
    cov_v, cov_i, cov_c = canon_table(cov.values, cov.index, cov.columns)
    lev_v, lev_i, _ = canon_table(lev.values, lev.index, None)
    return {"stations": _labels(r["stations"]),
            "net": np.asarray(r["net"], dtype=float),
            "gross": np.asarray(r["gross"], dtype=float),
            "pv": np.asarray(r["pv"], dtype=float),
            "src": _labels(r["src"]),
            "covered": np.asarray(r["covered"], dtype=bool),
            "f_src": np.array(str(r["f_src"])),
            "R": rv_t.T, "R_cols": r_cols,
            "cov": cov_v, "cov_index": cov_i, "cov_cols": cov_c,
            "lev": lev_v, "lev_index": lev_i}


def dump(tree, out, areas):
    """Child side: import the engine from `tree`, run the areas, save each area and its digests."""
    tree, out = pathlib.Path(tree), pathlib.Path(out)
    sys.path.insert(0, str(tree))
    from dt.engine.estimate.v6_5 import engine as E
    here = pathlib.Path(E.__file__).resolve()
    if tree.resolve() not in here.parents:
        raise SystemExit(f"[engine_equivalence] imported the engine from {here}, not from {tree}")
    regions = list(E.REGIONS)
    unknown = sorted(set(areas or []) - set(regions))
    if unknown:
        raise SystemExit(f"[engine_equivalence] unknown areas {unknown}; the engine has {regions}")
    wanted = [u for u in regions if u in areas] if areas else regions
    if wanted and wanted[0] != "TEPCO":
        wanted = ["TEPCO"] + [u for u in wanted if u != "TEPCO"]
    # A tree that has the engine seam (Zetrach-Solution/power-grid-dt-history#792) is run through the interface, as persist runs it: the registry's champion, fit (the TEPCO calibration), then predict per area.
    # A tree without it is run directly. So base (direct) against head (interface) compares the seam with what it replaced, and two seam trees compare like with like.
    via = None
    if (tree / "dt" / "engine" / "registry.py").exists():
        from dt.engine import registry as _registry
        entry = _registry.champion()
        if entry["module"] != E.__name__.rsplit(".", 1)[0]:
            raise SystemExit(f"[engine_equivalence] the champion runs {entry['module']}, the engine imported is {E.__name__}")
        via = _registry.create(entry).fit()
    manifest = {"areas": wanted, "hours": [str(h) for h in E.IDX], "digests": {}, "stats": {}, "run_through": "interface" if via is not None else "direct"}
    for u in wanted:
        r = via.predict(u) if via is not None else E.compute_region(u, blend=True)
        fields = fields_of(r)
        np.savez(out / f"{u}.npz", **fields)
        manifest["digests"][u] = {f: digest(v) for f, v in fields.items()}
        manifest["stats"][u] = {"stations": int(len(fields["stations"])),
                                "finite": {f: int(np.isfinite(fields[f]).sum()) for f in FINITE}}
        del r, fields
    (out / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")


def _main(a, areas):
    if not a.base and not a.self_test:
        raise CannotCompare("give --base REV, or --self-test")
    head_sha = resolve(a.head)
    base_sha = resolve(a.base) if a.base else None
    if head_sha == resolve("HEAD"):          # HEAD, @, the branch name or its sha alike
        dirty = dirty_watched()
        if dirty:
            raise CannotCompare(f"uncommitted changes under {'/, '.join(WATCHED)}/ are not what --head {a.head} "
                                f"compares, since it names the checked-out commit ({', '.join(dirty[:4])}"
                                f"{' …' if len(dirty) > 4 else ''}); commit them, or name another commit")
    if base_sha and tree_of(base_sha) == tree_of(head_sha):
        raise CannotCompare(f"base {a.base} and head {a.head} have the same tree ({tree_of(head_sha)[:12]}): "
                            f"there is nothing to compare")
    tol = TOLERANCE if a.tolerance else 0.0
    mode = f"values within {TOLERANCE:g} MW, the rest exact" if tol else "exact"

    with tempfile.TemporaryDirectory(prefix="engine_equiv_") as tmp:
        tmp = pathlib.Path(tmp)
        head = tmp / "head"
        export(head_sha, head)
        if a.self_test:
            print(f"=== self-test, part a: a stand-in engine around the final return of head {a.head} ({head_sha[:9]}); "
                  f"no database", flush=True)
            self_test_verdict(stand_in_self_test((head / ENGINE).read_text(encoding="utf-8"), tmp / "stand_in"))
            if no_database():
                print(f"=== self-test, part b did not run: DT_DB_CONTAINER={NO_DATABASE} declares that this host has no "
                      f"database. Part b, the head engine itself, runs with --self-test where the database is")
                return 0
            print("=== self-test, part b: the head engine itself", flush=True)
        print(f"=== head {a.head} ({head_sha[:9]}), areas {','.join(areas) if areas else 'all'}, {mode}", flush=True)
        m1 = run(head, areas, tmp / "h1", "head")

        if a.self_test:
            eng = head / ENGINE
            eng.write_text(perturb(eng.read_text(encoding="utf-8")), encoding="utf-8")
            mp = run(head, areas, tmp / "p", "perturbed")
            return self_test_verdict(caught_modes(m1, tmp / "h1", mp, tmp / "p", "engine"))

        m2 = run(head, areas, tmp / "h2", "head again")
        print("  determinism, two runs of the head:")
        report_spread(m1, tmp / "h1", m2, tmp / "h2")
        diff = compare(m1, tmp / "h1", m2, tmp / "h2", tol)
        if diff:
            raise CannotCompare(f"NOT DETERMINISTIC ({mode}): two runs of the same engine differ. First: {diff}. "
                                f"No comparison with the base would mean anything")
        shutil.rmtree(tmp / "h2")

        base = tmp / "base"
        export(base_sha, base)
        mb = run(base, areas, tmp / "b", "base")
        print("  base against head:")
        report_spread(mb, tmp / "b", m1, tmp / "h1")
        diff = compare(mb, tmp / "b", m1, tmp / "h1", tol)
        if diff:
            print(f"DIFFERENT ({mode}): base {a.base} against head {a.head}. First: {diff}")
            return 1
        print(f"SAME ({mode}): base {a.base} and head {a.head} agree on every compared field for "
              f"{len(m1['areas'])} area(s): {', '.join(m1['areas'])}")
        return 0


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Is the engine's output the same at two commits?")
    ap.add_argument("--base")
    ap.add_argument("--head", default="HEAD")
    ap.add_argument("--areas", help="comma-separated; TEPCO always runs first")
    ap.add_argument("--tolerance", action="store_true",
                    help=f"relax the value fields to |a-b| <= {TOLERANCE:g} MW; takes no value")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--dump", nargs=2, metavar=("TREE", "OUT"), help=argparse.SUPPRESS)
    a = ap.parse_args()
    areas = [x.strip().upper() for x in a.areas.split(",")] if a.areas else None
    if a.dump:
        dump(a.dump[0], a.dump[1], areas)
        return 0
    try:
        return _main(a, areas)
    except CannotCompare as e:
        print(f"CANNOT COMPARE: {e}", file=sys.stderr)
        return 2
    except Exception as e:                     # noqa: BLE001 - a crash is not a verdict
        print(f"CANNOT COMPARE: the check itself failed: {type(e).__name__}: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
