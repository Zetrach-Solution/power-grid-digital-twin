#!/usr/bin/env python3
"""The system's invariants (the contracts), checked in one run, so that a regression is caught early.

Why (modernisation review P2-7): the project had good contracts (T1=1279, 100% fill rate, zero drift), but they ran only when someone
  built the explorer. This file makes them a gate of their own.

Usage:
  python governance/check_contracts.py          # every contract (exit 1 on a failure)
  python governance/check_contracts.py --quiet  # failures only
  python governance/check_contracts.py --changed-from BASE   # fast tier: skip the database contracts the change since BASE cannot affect (governance/contract_scope.py)
  python governance/check_contracts.py --no-db   # the contracts that read no database (the unit job, no database; fails closed if one tries)
  python governance/check_contracts.py --db-only # the contracts that read the database (the database job on a pull request)
Run it right after touching the data layer, before a commit and before building the explorer.
"""
import pathlib as _pl
import re
import subprocess
import sys

# The argument guard comes before anything that waits for a slot or reads the database: an unknown flag (--help included) used to run every contract (three roles were bitten).
_USAGE = "usage: python governance/check_contracts.py [--quiet] [--skip-state] [--changed-from BASE] [--no-db | --db-only]"
if any(a in ("-h", "--help") for a in sys.argv[1:]):
    print(_USAGE + "\n  --quiet            print only failures and the summary\n  --skip-state       cut the database-state contracts (what a pull request in CI does)\n"
          "  --changed-from BASE  cut the database contracts a change against BASE cannot affect\n"
          "  --no-db            only the contracts that read no database (the unit job)\n  --db-only          only the contracts that read the database (the database job)\n"
          "With no flag: every contract, as the nightly run does.")
    sys.exit(0)
_args = sys.argv[1:]
_bad = [a for i, a in enumerate(_args) if a not in ("--quiet", "--skip-state", "--changed-from", "--no-db", "--db-only") and not (i > 0 and _args[i - 1] == "--changed-from")]
if _bad or (_args and _args[-1] == "--changed-from") or ("--no-db" in _args and "--db-only" in _args):
    print(f"check_contracts: unknown or incomplete argument(s): {' '.join(_bad) or ('--no-db and --db-only together' if '--db-only' in _args and '--no-db' in _args else '--changed-from needs a value')}\n{_USAGE}", file=sys.stderr)
    sys.exit(2)
sys.path.insert(0, str(_pl.Path(__file__).resolve().parent.parent))
from dt.db import (
    client as _dbc,  # the role a session reads as: pgdt_platform, not the superuser (decision 0023)
)

# A cp932 console cannot encode the dashes and marks this prints, and the first
# check() died with UnicodeEncodeError unless PYTHONUTF8=1 was set (IWA-66).
sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)     # a run that is killed leaves what it had printed, not nothing
# The contracts fast tier (governance/contract_scope.py): `--changed-from BASE` lists what the working tree changes against BASE and cuts the database contracts that change
# cannot affect, counting each as passed-by-skip so the contract count (C27) does not move. Anything it cannot read, and any change outside the safe places, runs every
# contract. The cut source is run in place of this file, so the lock below is taken once, by that run. No flag, no cut: the nightly run and a release check pass none.
# Contracts that check the database's state (contract_scope.STATE_CONTRACTS) are not run for a pull request in CI: a code change does not change the database. They run in full
# whenever the database is written (verify.py, the slots), in the merge gate (its trial and post-merge runs) and in the daily 05:00 run of pgdt_verify. `--skip-state` asks for the
# same by hand, and a push run in Actions that gives the flag has the cut applied to what its merge brought (contract_scope.change_base). The gate and verify.py set
# PGDT_CONTRACTS_FULL=1, which wins over an inherited GITHUB_EVENT_NAME (contract_scope.state_off).
_ev = __import__("os").environ
sys.path.insert(0, str(_pl.Path(__file__).resolve().parent))
import contract_scope as _cs0

_STATE_OFF = _cs0.state_off(sys.argv, _ev)
# The two tiers of the gates workflow. `--no-db` (the unit job, which has no database) runs only the contracts that read none: every section of this file that is not in
# contract_scope.DB_CONTRACTS, derived and never listed. It fails closed: a contract in that set that tries to read the database raises, it is not skipped (q() raises, and a
# process-wide audit hook refuses to start psql or docker). `--db-only` (the database job) runs the other half, so the two jobs together run every contract once.
_NO_DB = "--no-db" in sys.argv
_DB_ONLY = "--db-only" in sys.argv
if _NO_DB:
    def _no_db_hook(event, args):
        if event == "subprocess.Popen":
            _argv = args[1] if isinstance(args[1], (list, tuple)) else [args[1]]
            _names = {str(x).replace(chr(92), "/").rsplit("/", 1)[-1].lower().removesuffix(".exe") for x in ([args[0]] + list(_argv[:1]))}
            if _names & {"psql", "docker", "pg_dump", "pg_restore"}:
                raise RuntimeError("no-database tier: a contract in the no-database set started " + " ".join(map(str, _argv))[:80] + "; it reads the database, so it is not in this tier")
    sys.addaudithook(_no_db_hook)
if ("--changed-from" in sys.argv or _STATE_OFF or _NO_DB or _DB_ONLY) and "_FAST_TIER" not in globals():
    sys.path.insert(0, str(_pl.Path(__file__).resolve().parent))
    import contract_scope as _cs
    _paths = None
    _base = ""
    if "--changed-from" in sys.argv:
        _i = sys.argv.index("--changed-from")
        _base = sys.argv[_i + 1] if _i + 1 < len(sys.argv) else ""
    else:
        _base = _cs.change_base(_ev)          # a pull request: its base branch; a push in Actions: the previous head. The job checks out full history; the state cut needs what changed
    if _base:
        _d = subprocess.run(["git", "diff", "--name-only", "--no-renames", _base], cwd=str(_pl.Path(__file__).resolve().parent.parent),
                            capture_output=True, text=True, encoding="utf-8") if _base else None
        _paths = [l for l in _d.stdout.splitlines() if l.strip()] if _d is not None and _d.returncode == 0 else None
    _src = _pl.Path(__file__).read_text(encoding="utf-8")
    _skip, _why = _cs.plan(_src, _paths, state=_STATE_OFF, fast="--changed-from" in sys.argv, tier="no-db" if _NO_DB else "db-only" if _DB_ONLY else None)
    print(f"fast tier: {len(_skip)} contract(s) skipped ({_why})" + (": " + " ".join(_skip) if _skip else ""), flush=True)
    if _skip:
        _tier_ids = _skip if (_NO_DB or _DB_ONLY) else (_cs.STATE_CONTRACTS if "database state" in _why else ())
        _tier_label = ("not run in this job: the unit job runs the contracts that read no database, the database job runs those that do" if (_NO_DB or _DB_ONLY)
                       else "database state, not run for a merge to main that touches none of its inputs: it runs when the database is written and daily on main"
                       if _ev.get("GITHUB_EVENT_NAME") == "push" else "database state, not run on a pull request: it runs when the database is written and daily on main")
        exec(compile(_cs.cut(_src, _skip, state_ids=_tier_ids, state_label=_tier_label), __file__, "exec"), {"__name__": "__main__", "__file__": __file__, "_FAST_TIER": _skip})
        sys.exit(0)
# State-contract cache (governance/state_cache.py). The gate sets PGDT_CONTRACTS_STATE_CACHE and PGDT_CONTRACTS_STATE_REUSE=1: a full run first asks whether the last pass of the
# state contracts still holds (same database fingerprint, same input files) and, if so, cuts them as the pull-request cut does, saying why. verify.py sets only the path: it never
# reads the cache and refreshes it. On a miss the run is the normal one, watched by an audit hook, and a clean pass is recorded at the end.
if not _ev.get("PGDT_CONTRACTS_STATE_CACHE") and not _STATE_OFF and "--changed-from" not in sys.argv and "_FAST_TIER" not in globals():
    # A full run that does not use the cache (the nightly pgdt_verify task, a hand run, the contracts stage of verify.py) removes it first, so a nightly run that dies early still
    # invalidates every cached pass, and a run that passes proves nothing to the cache: only the merge gate's own full pass writes the record.
    import state_cache as _sc0
    _sc0.invalidate(_sc0.cache_path())
if _ev.get("PGDT_CONTRACTS_STATE_CACHE") and _ev.get("PGDT_CONTRACTS_FULL") == "1" and not _STATE_OFF and "_FAST_TIER" not in globals():
    import state_cache as _sc
    _root = _pl.Path(__file__).resolve().parent.parent
    _container = _sc.db_container(_ev)
    _fp = _sc.fingerprint(_sc.docker_query(_container, _dbc.user()))
    _src = _pl.Path(__file__).read_text(encoding="utf-8")
    _label = None
    if _ev.get(_sc.ENV_REUSE) == "1":
        _hit, _why = _sc.decide(_sc.load(_ev["PGDT_CONTRACTS_STATE_CACHE"]), _fp, _container, _root)
        print(f"state contracts: {_why if _hit else 'run in full: ' + _why}", flush=True)
        if _hit:
            exec(compile(_cs0.cut(_src, _cs0.STATE_CONTRACTS, state_ids=_cs0.STATE_CONTRACTS, state_label="database state, reused: nothing it depends on has changed since its last pass"),
                         __file__, "exec"), {"__name__": "__main__", "__file__": __file__, "_FAST_TIER": sorted(_cs0.STATE_CONTRACTS)})
            sys.exit(0)
    _rec = _sc.Recorder(_cs0.STATE_CONTRACTS, _root)
    sys.addaudithook(_rec.hook)
    exec(compile(_cs0.instrument(_src), __file__, "exec"), {"__name__": "__main__", "__file__": __file__, "_FAST_TIER": [], "_SC_REC": _rec,
                                                         "_SC_CACHE": (_ev["PGDT_CONTRACTS_STATE_CACHE"], _fp, _container)})
    sys.exit(0)
# Contracts lock, two slots (governance/contracts_lock.py): at most two runs at once on this machine. A run that finds both taken waits, says who holds them, and a crashed
# holder frees its slot by itself. Held for the life of this process.
sys.path.insert(0, str(_pl.Path(__file__).resolve().parent))
import contracts_lock as _cl

try:
    # The no-database tier uses no database and no shared state, so it takes no slot: a unit job must not queue behind database runs on the same machine.
    _RUN_LOCK = None if _NO_DB else _cl.acquire(wait_s=_cl.default_wait())
except _cl.Held as _e:
    sys.exit(f"[contracts] not started: {_e}")

# The container the contracts read: dt.db's one resolver (a frozen bundle names it or stops; a pgdt name is given as the name it
# carries today). A reproduction names the frozen baseline's container in DT_DB_CONTAINER (the host setting PGDT_FROZEN_CONTAINER_NAME).
_DB_CONTAINER = _dbc.container()
_sp = subprocess


def _pyrun(argv, **kw):
    """Run a child process and read its output as UTF-8, always.

    ★2026-08-05: five call sites forced `PYTHONUTF8=1` on the child and then let
    the parent decode with the locale codec. On a Japanese Windows locale that is
    cp932, so a child writing Japanese in UTF-8 kills subprocess's reader thread —
    and subprocess does not propagate that. The call returns `stdout=None` with
    `returncode=0`.

    Read that again: the checker's own subprocess layer hands back "success, no
    output". C17c only crashed because it concatenated stdout and stderr; had it
    been written defensively, it would have reported PASS while reading nothing.
    That is the third time a check in this repository has quietly stopped looking.

    The child is told to write UTF-8 and the parent is told to read UTF-8. Both
    halves in one place, so there is no site left to get half of it right.
    """
    import os as _os
    kw.setdefault("capture_output", True)
    kw.setdefault("encoding", "utf-8")
    kw.setdefault("errors", "replace")
    unset = kw.pop("unset", ())                 # names the child must not inherit from this process (C19's pytest: the gate's state-cache variables)
    kw["env"] = {**_os.environ, "PYTHONUTF8": "1", **(kw.get("env") or {})}
    for _name in unset:
        kw["env"].pop(_name, None)
    return _sp.run(argv, **kw)


QUIET = "--quiet" in sys.argv
FAILS, PASSES = [], []
# Seconds each contract took: the time since the previous check() call, which is the work that contract did before it could answer. Recorded on every run, so the
# slow ones are known by measurement (the fast tier is chosen from this, not from a guess). Printed before the verdict, in the line format below, and written as JSON to
# $PGDT_CONTRACT_TIMINGS when that is set.
import time as _time

_T_LAST = _time.monotonic()
TIMES = []

_PGO = "-c max_parallel_workers_per_gather=0 -c default_transaction_read_only=on"   # the checks only read: the session says so, so a second run beside this one cannot write either

def q(sql, params=None):
    if _NO_DB:
        raise RuntimeError("no-database tier: a contract in the no-database set queried the database; it is not in this tier")
    # values are bound by dt.db's own binding (psycopg's client-side adaptation), never formatted into the SQL (#345); params=None: sql as written
    if params is not None:
        sql = _dbc._statement(sql, params)
    # PGDT_CONTRACT_PGOPTIONS (unset: nothing changes) lets the gate add session options to the fixed ones (read-only is already one of them)
    _extra = __import__("os").environ.get("PGDT_CONTRACT_PGOPTIONS")
    if _dbc.dsn():
        # DT_DSN set (a runner that has no Docker access reaches the database over TCP): the same psql, through dt.db's DSN route, with the same session options
        p = _dbc.psql(["-tA","-F","|","-c",sql], options=_PGO + (" " + _extra if _extra else ""), capture_output=True)
    else:
        p = subprocess.run(["docker","exec","-e","PGOPTIONS=" + _PGO + (" " + _extra if _extra else ""),
                            "-i",_DB_CONTAINER,"psql","-U",_dbc.user(),"-d",_dbc.database(_DB_CONTAINER),"-tA","-F","|","-c",sql],
                           capture_output=True)
    if p.returncode:
        raise RuntimeError(p.stderr.decode("utf-8","replace")[:300])
    return [l.split("|") for l in p.stdout.decode("utf-8","replace").strip().splitlines() if l]

def check(name, ok, detail=""):
    global _T_LAST
    _now = _time.monotonic()
    TIMES.append((name, round(_now - _T_LAST, 2)))
    _T_LAST = _now
    (PASSES if ok else FAILS).append((name, detail))
    if not QUIET or not ok:
        print(f"  {'PASS' if ok else 'FAIL'}  {name}" + (f"  — {detail}" if detail else ""))

print("=== System contracts ===")

# Read by C31, C32 and C33 (decision 0020). Here, not in C30, so a run that cuts C30 still has them.
_m028 = False if _NO_DB else q("SELECT count(*) FROM metadata.schema_migrations WHERE version = '028'")[0][0] == "1"      # read only by C31-C33, which the no-database tier cuts
_PENDING = "migrate_028 is not applied yet: PENDING, this contract bites from the window (decision 0020)"

# C1 ★Firewall: not one row of LT ground truth in the estimation input (the most important contract: a leak is fatal)
# ★Decision 0020 (migrate_028): once the answer key is designated by the ledger (validation.flow_truth_membership) instead of a flag,
#   the estimation input is checked **against the ledger** (in the view the flag is a constant, so it can no longer catch a leak).
#   Until the ledger exists (before migrate_028 is applied) the check reads the flag, as before.
# The years of the measured flows, and which of them someone has decided (migrate_041; the Validator's ruling of 2026-10-24, section 4).
# A year with no row in validation.flow_truth_year is closed, not open. Read once, in C1 (a pull request in CI does not run C1 or C33, so the read is not in the header); C1 and C33 each judge their part
# (governance/flow_year.py, which a unit test puts planted years in front of).
import flow_year as _fy

# The year a measured row belongs to, as the views give it: Kyushu's January-February rows of the FY2024 files sit in the FY2023 partition (DATA_CONTRACT §7).
_KY_SPILL = ("utility = 'KYUSHU' AND source_file IN ('jisseki_local00_line_2024_09.csv', "
             "'jisseki_local00_tr_2024_09.csv') AND ts >= '2024-01-01 00:00:00+09' AND ts < '2024-03-01 00:00:00+09'")
_KY = f"CASE WHEN {_KY_SPILL} THEN 2024 ELSE fiscal_year END"
_m041 = q("SELECT count(*) FROM metadata.schema_migrations WHERE version = '041'")[0][0] == "1"
_PENDING_041 = "migrate_041 is not applied yet: the per-year declaration is PENDING, this part bites from the window"
_has_member = q("SELECT to_regclass('validation.flow_truth_membership') IS NOT NULL")[0][0] == "t"
_has_hold = q("SELECT to_regclass('public_data.flow_input_hold') IS NOT NULL")[0][0] == "t"

# The estimation input, read once for C1, C2, C33 and C34 (each judges its part below). It is the view itself, never a copy of its rules: the view's fiscal_year is a CASE
# (the Kyushu spill above), so no filter on it can prune a partition, and every read of the view scans every row of flow_measured, every area and year. So it is read
# once, into one hash aggregate (no count(DISTINCT), which sorts per group): each row counts once under its device and once under its hour (the LATERAL pair, `per` 1
# and 2), and the device keys (C1, C33, C34), the years (C1) and C2's rows, devices and hours all come from those groups. A count of groups is a count of distinct
# values: a NULL key would be a group of its own, and count(column) leaves it out as count(DISTINCT) does.
def _input_read(member, hold):
    parts = ["""WITH g AS MATERIALIZED (
                  SELECT i.utility, i.fiscal_year, x.per, x.equipment_id, x.ts, count(*) AS n
                    FROM public_data.flow_estimation_input i
                   CROSS JOIN LATERAL (VALUES (1, i.equipment_id, NULL::timestamptz), (2, NULL, i.ts)) AS x(per, equipment_id, ts)
                   GROUP BY 1, 2, 3, 4, 5)
                SELECT 'year'::text, utility, fiscal_year::text FROM g WHERE per = 1 GROUP BY 2, 3""",
             "SELECT 'fill', utility, round(100.0 * c / (eq::bigint * h), 1)::text FROM (SELECT utility, sum(n) FILTER (WHERE per = 1) AS c, "
             "count(equipment_id) FILTER (WHERE per = 1) AS eq, count(ts) FILTER (WHERE per = 2) AS h FROM g WHERE fiscal_year = 2024 GROUP BY 1) m"]
    if member:      # C1: members in the input; C33: members in the input that are measured devices (k: a measured row, with the year the views give it)
        parts += ["SELECT 'member', count(*)::text, NULL FROM g JOIN validation.flow_truth_membership m USING (utility, fiscal_year, equipment_id) WHERE g.per = 1",
                  f"""SELECT 'leak', count(*)::text, NULL FROM g JOIN validation.flow_truth_membership m USING (utility, fiscal_year, equipment_id)
                       WHERE g.per = 1 AND EXISTS (SELECT 1 FROM public_data.flow_measured k WHERE k.utility = g.utility AND k.equipment_id = g.equipment_id
                                                     AND {_KY} = g.fiscal_year)"""]
    if hold:        # C34: held devices in the input
        parts += ["SELECT 'hold', count(*)::text, NULL FROM g JOIN public_data.flow_input_hold h USING (utility, fiscal_year, equipment_id) WHERE g.per = 1"]
    return "\n            UNION ALL ".join(parts)


_input = q(_input_read(_has_member, _has_hold))
_input_n = {t: int(a) for t, a, _b in _input if t in ("member", "leak", "hold")}
_year_problems = None
if _m041:
    _ty = lambda rows: [(r[0], int(r[1])) for r in rows]
    # the years flow_measured holds, as the views give them, without reading its rows: the (utility, fiscal_year) pairs by a skip scan of the primary key, each kept when
    # one of its rows keeps its own year (for every area but Kyushu, the first row does), and Kyushu 2024 when a spill row exists. The same set as DISTINCT over every row.
    # The probe is a LATERAL ... LIMIT 1, not EXISTS: the planner turns an EXISTS into a semi-join over every row, which is the scan this avoids.
    _loaded = f"""WITH RECURSIVE p AS (
                    (SELECT utility, fiscal_year FROM public_data.flow_measured ORDER BY 1, 2 LIMIT 1)
                    UNION ALL
                    SELECT n.utility, n.fiscal_year FROM p CROSS JOIN LATERAL (
                      SELECT f.utility, f.fiscal_year FROM public_data.flow_measured f
                       WHERE (f.utility, f.fiscal_year) > (p.utility, p.fiscal_year) ORDER BY 1, 2 LIMIT 1) n)
                  SELECT p.utility, p.fiscal_year FROM p CROSS JOIN LATERAL (
                    SELECT 1 FROM public_data.flow_measured f WHERE f.utility = p.utility AND f.fiscal_year = p.fiscal_year
                       AND ({_KY_SPILL}) IS NOT TRUE LIMIT 1) o
                  UNION
                  SELECT 'KYUSHU', 2024 WHERE EXISTS (SELECT 1 FROM public_data.flow_measured WHERE {_KY_SPILL})"""
    _year_problems = _fy.judge(
        loaded=set(_ty(q(_loaded))),
        declared={(r[0], int(r[1])): (r[2], r[3]) for r in q("SELECT utility, fiscal_year, rule, kind FROM validation.flow_truth_year")},
        member_count={(r[0], int(r[1])): int(r[2]) for r in q(
            "SELECT utility, fiscal_year, count(*) FROM validation.flow_truth_membership GROUP BY 1, 2")},
        input_years=set(_ty([r[1:] for r in _input if r[0] == "year"])),
        rule_kind={(r[0], r[1]): r[2] for r in q("SELECT utility, rule, kind FROM validation.flow_truth_rule")})

if _has_member:
    r = [[str(_input_n["member"])]]
    _c1_years = _fy.bad(_year_problems, _fy.C1_NAMES) if _m041 else []
    check("C1 firewall: no LT ground truth in the estimation input", r[0][0] == "0" and not _c1_years,
          f"{r[0][0]} answer-key equipment in the input (checked against the ledger); years: "
          + (_fy.describe(_year_problems, _fy.C1_NAMES) if _m041 else _PENDING_041))
else:
    r = q("SELECT count(*) FROM public_data.flow_estimation_input WHERE is_lt_truth")
    check("C1 firewall: no LT ground truth in the estimation input", r[0][0] == "0", f"{r[0][0]} ground-truth rows in the input")

# C2 The fill rate of the FY2024 power flows (rows / (equipment x hours)) is at least 99.5% in all ten areas
#   Per area, from C1's one read of the estimation input (_input_read): rows over FY2024 devices x FY2024 hours, lowest first.
r = sorted(([u, v] for t, u, v in _input if t == "fill"), key=lambda x: (float(x[1]), x[0]))
bad = [(u, v) for u, v in r if float(v) < 99.5]
check(f"C2 FY2024 fill rate ≥99.5% (10 areas)", not bad and len(r) == 10,
      f"below the floor: {bad}" if bad else f"{len(r)} areas, lowest {r[0][1]}%")

# C4 T1 consistency: the station counts of canonical valid_tier and station_features do not contradict each other
r = q("""SELECT (SELECT count(DISTINCT node_id) FROM canonical.demand WHERE valid_tier='T1_measured'),
                (SELECT count(*) FROM canonical.station_features WHERE product='v5_blind')""")
t1, sf = int(r[0][0]), int(r[0][1])
check("C4 T1 stations ≤ station_features stations", t1 <= sf, f"T1={t1} / features={sf}")

# C8 No retired object has come back
#   ★The schema must be named: proprietary.utility_flow (a separate table of private data, 24 kB) is not retired.
#   The first version named no schema and raised a false alarm (2026-07-20): a contract has to be checked against evidence too.
#   ★2026-07-20 migrate_008: `lab_data.estimated_demand` reuses the name as the **canonical table**, independent of the fiscal
#     year, so it left the forbidden list (the old table of that name is retired; C10 holds the structure).
r = q("""SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
         WHERE (n.nspname='public_data' AND c.relname='utility_flow')
            OR (n.nspname='lab_data' AND c.relname IN
                ('estimated_demand_caplf','estimated_demand_fy2024_wls','estimated_demand_fy2024_old'))""")
check("C8 no retired table has come back", r[0][0] == "0", f"{r[0][0]} back")

# C10 The estimate table does not depend on the fiscal year (no regression to a year baked into a table name)
r = q("""SELECT c.relkind, pg_get_partkeydef(c.oid) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
         WHERE n.nspname='lab_data' AND c.relname='estimated_demand'""")
ok10 = bool(r) and r[0][0] == "p" and "utility" in r[0][1]
r2 = q("""SELECT data_type FROM information_schema.columns
          WHERE table_schema='lab_data' AND table_name='estimated_demand' AND column_name='ts'""")
ok10b = bool(r2) and r2[0][0] == "timestamp with time zone"
check("C10 estimate table = partitioned independent of the year + timestamptz", ok10 and ok10b,
      f"partkey={r[0][1] if r else 'none'} / ts={r2[0][0] if r2 else 'none'}")

# C12 ★firewall: no smart-meter data (paid, under NDA: proprietary.sm_*) in the estimate itself
#   Why: the public twin must be reproducible from public data alone. Smart-meter data is limited to validation, calibration
#   and the ground of scenarios (GOVERNANCE.md §4).
#   (1) no view or function of the estimate refers to proprietary.sm_*; (2) no provenance tag is set on the estimate table
r = q("""SELECT count(*) FROM pg_views v
         WHERE v.schemaname IN ('lab_data','canonical','digital_twin','public_data')
           AND v.definition ILIKE '%proprietary.sm\\_%'""")
no_view_ref = int(r[0][0]) == 0
r2 = q("""SELECT count(*) FROM pg_matviews m
          WHERE m.schemaname IN ('lab_data','canonical','digital_twin','public_data')
            AND m.definition ILIKE '%proprietary.sm\\_%'""")
no_mv_ref = int(r2[0][0]) == 0
check("C12 firewall: no view of the estimate refers to smart-meter data (proprietary.sm_*)",
      no_view_ref and no_mv_ref, f"{r[0][0]} views / {r2[0][0]} materialised views refer to it")

# C13 Every smart-meter asset is registered as confidential (an unregistered one is a hole in governance)
r = q("""SELECT count(*) FROM metadata.table_catalog
         WHERE schema_name='proprietary' AND table_name LIKE 'sm\\_%' AND sensitivity='proprietary'""")
# Enumerated through pg_class, not information_schema.tables: the information schema lists only what the CURRENT role
#   can use, so as pgdt_platform (the default role) it saw 0 NDA tables where the owner sees them all, and this contract
#   passed with the 'frozen bundle' message instead of catching an unregistered one. pg_class lists every table.
r2 = q("""SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
          WHERE n.nspname='proprietary' AND c.relname LIKE 'sm\\_%' AND c.relkind IN ('r', 'p', 'v', 'f')""")
# ★The frozen baseline: its snapshot leaves out the proprietary schema on purpose (NDA). None present means the confidential
#   data is correctly left out, not a hole in governance, so the contract passes and says why.
# The development copy on ESI, which the gates workflow's database job reads, withholds the schema too (db/dev_database.py, WITHHELD_SCHEMAS):
#   there this passes with nothing to judge, and the detail says so, naming where it is judged (the warehouse, by verify.py's runs). The verdict is unchanged.
_n_reg, _n_exist = int(r[0][0]), int(r2[0][0])
_c13_schema = _n_exist > 0 or q("SELECT count(*) FROM pg_namespace WHERE nspname = 'proprietary'")[0][0] != "0"
check("C13 every smart-meter asset is registered with sensitivity=proprietary",
      _n_exist == 0 or _n_reg >= _n_exist,
      f"{_n_reg} registered / {_n_exist} present" + ("" if _n_exist else " (frozen baseline: the NDA assets are left out on purpose)" if _c13_schema else
                                                    " (not judged here: this server has no schema proprietary, which the frozen baseline and the development "
                                                    "copy withhold; it is judged on the warehouse)"))

# C14 ★The station-count ladder: decision layer = T1+T2+T3, and register ≥ estimate ≥ decision layer (no concept mistaken for
#   another, no one number in several versions: DATA_CONTRACT §2)
r = q("""SELECT (SELECT count(*) FROM lab_data.substation_master WHERE node_type='haihen'),
                (SELECT count(DISTINCT utility||':'||station_id) FROM lab_data.estimated_demand_fy2024),
                (SELECT count(DISTINCT node_id) FROM canonical.demand),
                (SELECT count(DISTINCT node_id) FROM canonical.demand
                 WHERE valid_tier IN ('T1_measured','T2_aggregate','T3_proxy'))""")
daicho, est, dec, tiersum = (int(x) for x in r[0])
# ★2026-09-12 (IWA-105): the ladder's first rung leaked without a word. norm2 turns a
#   name that is only a number (Tohoku publishes some stations that way), or only a
#   suffix it strips, into an empty key, and the engine drops the row: 56 Tohoku
#   substations never reached the estimate. Every empty key on a row the engine reads
#   must now be on the ratchet ledger governance/empty_key_ledger.txt, after a
#   self-test that proves the check bites. The ledger's size is pinned, and the row
#   counts have floors, here, so growth or a query that reads nothing has to touch
#   this file. The size is pinned, not capped: with a ceiling, lines deleted from the
#   ledger could be added back up to it without anyone touching this file.
_EK_LEDGER_MAX = 123        # exactly the ledger's lines (register 61 + roster 62 on 2026-09-12); lower it with each deletion
_EK_MIN_REGISTER = 6000     # register rows read (7,277 on 2026-09-12)
_EK_MIN_ROSTER = 6000       # roster rows with capacity (6,613 on 2026-09-12)
import empty_keys as _ek

_ek_bites = _ek.self_test()
# q() splits psql's lines on '|'; rejoined, each is the line psql printed, and empty_keys.parse() splits it.
_ek_found, _ek_nreg, _ek_nros = _ek.collect(lambda sql: ["|".join(r) for r in q(sql)])
_ek_ledger = _ek.read_ledger()
_ek_probs = _ek.problems(_ek_found, _ek_ledger)
if len(_ek_ledger) != _EK_LEDGER_MAX:
    _ek_probs.append(f"the ledger has {len(_ek_ledger)} lines and _EK_LEDGER_MAX is {_EK_LEDGER_MAX}: they move "
                     f"together, and only down (delete a line, lower the number in the same commit)")
if _ek_nreg < _EK_MIN_REGISTER or _ek_nros < _EK_MIN_ROSTER:
    _ek_probs.append(f"read {_ek_nreg} register and {_ek_nros} roster rows, under the floors "
                     f"{_EK_MIN_REGISTER}/{_EK_MIN_ROSTER}: the query read (almost) nothing")
if not _ek_bites:
    _ek_probs.insert(0, "★the empty-key check does not bite")
_ladder_ok = dec == tiersum and daicho >= est >= dec
check("C14 station-count ladder: decision layer = ΣTier and register ≥ estimate ≥ decision layer; no station dropped for an empty name key",
      _ladder_ok and not _ek_probs,
      f"register {daicho} / estimate {est} / decision layer {dec} / ΣTier {tiersum}{'' if _ladder_ok else ' ★ladder broken'}; "
      f"empty keys {len(_ek_found)} of {_ek_nreg} register + {_ek_nros} roster rows, ledger "
      f"{len(_ek_ledger)}/{_EK_LEDGER_MAX}" + (f"; {len(_ek_probs)} problem(s): " + "; ".join(_ek_probs[:3])
                                                if _ek_probs else ", all on the ledger"))

# C15 ★One source for the published figures: key_numbers.json equals the database (catches a typed or stale figure; DATA_CONTRACT §3)
import pathlib as _pl

_sp = subprocess
# ★2026-08-01 Phase 9: the generator moved to dt/publish/. Making the published figures is the publish layer's job, and it has no
#   reason to sit beside the checker. This looked for it relative to its own folder, so it follows the move.
_gen = _pl.Path(__file__).resolve().parents[1] / "dt" / "publish" / "gen_key_numbers.py"
_p = _pyrun([sys.executable, str(_gen), "--check"])
# The detail is the script's last line, its verdict. On a checkout without the private data root its PASS names the figures it did not
# compare (dt/publish/panel_key_numbers.py, not_compared_suffix), so the skip shows here too.
_tail = (_p.stdout + _p.stderr).strip().splitlines()
check("C15 key_numbers.json = database (one source for the published figures)", _p.returncode == 0,
      _tail[-1] if _tail else "no output")

# C16 ★Self-contained: nothing depends on the old pipeline (the migration audit of 2026-07-28)
#   Why: right after the clean-room migration the explorer called the venv and db_inventory.py of the sibling worktree
#   `202606_TEPCO_LT` by subprocess, five inputs it needed to run had not been carried over, and vendor/ and data/ were left out
#   by .gitignore. It ran only on a development machine with the old pipeline next door; this forbids that by machine.
#   (1) no string literal of the old pipeline or an absolute path in running code; (2) the required inputs are tracked by git;
#   (3) the engine imports
import tokenize as _tk

_root = _pl.Path(__file__).resolve().parent.parent
# The forbidden pattern is built from parts: written whole, this file's own string literal matches it
# (the first version found itself and failed, a side effect of scanning the checker too; solved by splitting, not by an exclusion).
_FORBID = re.compile("202606_" + "TEPCO_LT" + r"|[A-Za-z]:[/\\]{1,2}Users")
_bad_lit = []
# ★The scanned folders follow every move, here. Forget to widen them and the check goes blind the moment code moves:
#   C17 did exactly that (reach 8 -> 3 files) and still reported zero violations.
#   History: Phase 4b to dt/ and pipelines/, Phase 9 scripts/ to governance/.
#         2026-09-13 (IWA-120): orchestration/, the Airflow DAGs. A new code directory is
#         scanned from the day it appears. 2026-12-02: legacy/ and experiments/ left main
#         (git history keeps them), and with them their place here.
_SCAN_DIRS = ("dt", "pipelines", "governance", "orchestration")
for _py in sorted(_p for _d in _SCAN_DIRS for _p in (_root/_d).rglob("*.py")):
    try:
        with open(_py, "rb") as _f:
            for _t in _tk.tokenize(_f.readline):
                if _t.type == _tk.STRING and _FORBID.search(_t.string):
                    _bad_lit.append(f"{_py.relative_to(_root).as_posix()}:{_t.start[0]}")
    except Exception:
        pass
# 2026-11-26 (Zetrach-Solution/power-grid-dt-history#1841, Linux first, step 3): no path of one host in any tracked file of code or configuration, Python or not (the D drive,
# a user profile, a Windows drive as WSL mounts it), outside governance/host_paths.py's allow-list, which only shrinks. A host path is a
# host setting (dt/paths.py, conf/deploy/host.env.template).
import host_paths as _hp

_hp_hits, _hp_stale = _hp.scan(_root)
_bad_lit += _hp_hits + _hp_stale
check("C16a self-contained: no literal of the old pipeline or an absolute path in running code", not _bad_lit,
      f"{len(_bad_lit)} found: {_bad_lit[:4]}" if _bad_lit else "none")

# 2026-12-02 (the public repository plan, pull request 1): C16b also holds the tracked data files to a shrink-only allowlist and sniffs every
# tracked CSV, JSON and Parquet file for a station key beside numeric columns, so no per-station file enters Git unseen. The required
# inputs (REQUIRED) stay tracked. Pull requests 2 and 3 and B5: the per-station files of record, the register and topology files and the
# third-party files left Git; those still kept or read went to the private data root (PRIVATE), and where a checkout has that root, each
# pinned one must be present and hash-equal to its pin. The rule and both lists: governance/data_files.py, governance/data_files_baseline.txt.
import data_files as _df

_df_files = _hp.tracked(_root)
_df_base, _df_probs = _df.load()
_df_found, _df_unread = _df.per_station(_root, _df_files)
_df_private = _df.private_state(_root)
_df_bad = _df.judge(_df_files, _df_base, _df.first(), _df_found, _df_unread, private=_df_private)
_df_here = sum(now is not None for _, now in _df_private.values())
if _df_probs:
    _df_bad["the baseline does not parse"] = _df_probs
_df_bites, _df_lines = _df.self_test()
if not _df_bites:
    _df_bad["the self-test missed a planted fault"] = [l.strip() for l in _df_lines if "FAILED" in l]
check("C16b self-contained: the required inputs are tracked; the tracked data files only shrink and no new one is per-station; "
      "the private data root, where present, holds its pinned files", not _df_bad,
      "; ".join(f"{k}: {v[:4]}" + (f" and {len(v) - 4} more" if len(v) > 4 else "") for k, v in _df_bad.items())
      or f"{len(_df.REQUIRED)} required inputs tracked; {len(_df_base)} tracked data files, as the baseline lists (none added); "
         f"{sum(_df_base.values())} known per-station files (none added); private data root: "
         + (f"{_df_here} of {len(_df_private)} files present, {sum(1 for pin, _ in _df_private.values() if pin)} pinned ones hash-equal"
            if _df_here else f"absent ({len(_df_private)} files not checked: a clone without it)"))

# ★2026-08-01 Phase 4: the engine moved to dt/engine/estimate/v6_5/.
_imp = _pyrun([sys.executable, "-c",
               f"import sys; sys.path.insert(0, r'{_root}'); "
               "from dt.engine.estimate.v6_5 import compute_region"])
check("C16c self-contained: the estimation engine imports", _imp.returncode == 0,
      (_imp.stdout + _imp.stderr).strip().splitlines()[-1][:160] if _imp.returncode else "OK")

# C17 ★The validation firewall, by machine: the estimating side reads no validation-only source (EGC, METI, OCCTO, LT ground truth)
#   Why: discipline 1, "validation data is the answer key", is enforced for LT ground truth by an access layer,
#   public_data.flow_estimation_input, and C1 checks at every run that nothing leaks into it. EGC, METI and OCCTO had no such
#   layer: **the ban was prose only**. It was broken once (the old pipeline's engine.py calibrated the CHUBU and KYUSHU levels with
#   meti_knn on validation-only METI data, a near-circular step), and a person caught it, not a machine. This is that machine.
#   The reachability analysis and the allow table live in governance/firewall_scope.py.
#
#   ★The reachable set is not the import closure alone. Measured, the closure holds only two files and leaves out p0_phantom_lf,
#     which does the calibration: the engine receives the calibration's result as a **file** (out/station_levels_v6.csv). A checker
#     that looks only at imports walks past the path validation data actually takes.
#   ★Only code under analysis is checked. This file and firewall_scope.py carry table names as literals but are not in the closure,
#     so they do not find themselves (a design drawn from the same trap in C16a).
sys.path.insert(0, str(_pl.Path(__file__).resolve().parent))
import firewall_scope as _fw

_viol, _allowed, _closure, _undecl = _fw.audit()
_wanted = _fw.scope()[1]
_orphan = [r for r, (g, _) in _wanted.items() if g is None]
_n_tables = sum(1 for r in _wanted if not r.startswith(("artifacts/", "analysis/")))
check("C17a ★validation firewall: the estimating side reads no validation-only source (outside the allow table)", not _viol,
      f"{len(_viol)} violations: {_viol[:4]}" if _viol
      else f"{len(_closure)} files reached / {len(_allowed)} documented contacts")
# ★2026-09-11 (IWA-83): C17b also covers the database tables the closure reads,
#   not only files. Each table's producer joins the closure, so C17a sees it too.
check("C17b validation firewall: every required input of the engine declares its provenance", not _undecl,
      f"{len(_undecl)} undeclared: {_undecl[:3]}" if _undecl
      else f"declared: {len(_wanted) - _n_tables} files and {_n_tables} tables; "
           f"{len(_orphan)} with no generator anywhere, all on governance/input_provenance_debt.txt")

# C17c ★Prove at every run that the firewall bites (2026-08-01, after it went blind a second time)
#   The self-test sat in a file of its own, to be run "when needed", and ★the assistant did not run it in Phases 7 and 8. Meanwhile
#   the firewall was blind: when the products moved to artifacts/, the declared keys were fixed but the search regex was not, the
#   reach fell from 11 files to 6, and C17a/b kept returning PASS with the five calibration files gone from the closure.
#   A check that can be forgotten is no check. Inside a contract it cannot be.
#   ★Added 2026-08-05: this contract itself was one step from shrinking without a word. The child was given PYTHONUTF8 while the
#   parent read with the locale (cp932); when subprocess's reader thread dies, it returns stdout=None and returncode=0, so it could
#   **pass having read nothing**. The exit code alone is no longer trusted: the self-test's bites are counted and its verdict line
#   must be there. If the output disappears, this fails; disappearing and passing is the accident that happened here three times.
_st = _pyrun([sys.executable, str(_root/"governance"/"firewall_scope_selftest.py")], cwd=_root)
_st_out = (_st.stdout or "") + (_st.stderr or "")
_st_lines = [l for l in _st_out.splitlines() if l.strip()]
_st_bit = sum(1 for l in _st_lines if "bites (as expected)" in l)
# ★2026-09-11: tests 5-7 (table provenance and its debt ledger, IWA-83) raise the
#   minimum from 5 to 8.
# ★2026-09-12: test 8 (`from pkg import mod` and relative imports, IWA-97) raises it to 9,
#   test 9 (the monthly validation aggregate stays out of the estimate, IWA-79) to 10,
#   tests 10-11 (paths built from parts, IWA-108) to 12, and tests 12-14 (names resolved at
#   their uses, forbidden families named as directories, IWA-108) to 15.
# ★2026-09-13: tests 15-16 (a listing of a bare root; `or` resolved like an IfExp), from the
#   review of Zetrach-Solution/power-grid-dt-history#53, raise it to 17.
# 2026-10-24: tests 17a-e (the entry set follows the engine registry, #235) raise it to 22.
# 2026-10-27: test 17f (a challenger's adapter and package are both seeded; the Validator's two surviving mutants on Zetrach-Solution/power-grid-dt-history#872) raises it to 23.
# 2026-11-28: tests 20a-o (a dbt model named as a producer is followed through its sources, refs, views, macros and every schema.table it names,
#   and each fail-closed branch of that following is undeclared) raise it to 38.
_st_ok = (_st.returncode == 0 and "verdict: C17 bites" in _st_out and _st_bit >= 38)
check("C17c the firewall's self-test passes (and has not passed by shrinking)", _st_ok,
      f"{_st_bit} tests bit (at least 38) / " +
      (_st_lines[-1][:100] if _st_lines else "★no output: nothing was read"))

# C19 ★The pure functions at the core have unit tests, and they pass (Phase 2, 2026-08-01)
#   Why: 21,158 lines had not one test. The accidents came mostly from short pure functions (norm2, the purification rules, key
#   collisions between stations of the same name), all of which can be checked at once, with no database. The tests landed in
#   the commit that moved them to dt/core, and they run here at every run: a test nobody runs is no test, so it is a contract.
# ★2026-09-16: renamed from "the core's (dt/core) unit tests": it has run the whole `tests/` suite
#   since well before this rename, not only dt/core's, and the old label undersold what it
#   actually checks (lead's follow-up on Zetrach-Solution/power-grid-dt-history#111/Zetrach-Solution/power-grid-dt-history#112).
# ★2026-09-15: the suite runs once per CI run, not twice. The unit job's JUnit report names
#   the commit it tested; when DT_UNIT_RESULTS points at it and that commit is this
#   checkout's HEAD, C19 reads it (governance/unit_results.py). Otherwise, by hand or with a
#   report for another commit, C19 runs pytest here, as before. Either way it names the
#   tests that failed, and a run with no tests is not a pass.
import os as _os
import tempfile as _tempfile

sys.path.insert(0, str(_root / "governance"))
import unit_results as _ur

# The gate exports the state-contract cache's path and reuse flag to this run. The unit tests are not told: a test that started check_contracts, or called
# state_cache with no path of its own, would otherwise read or write the gate's real record (verify.py pops the same two names).
_STATE_CACHE_ENV = ("PGDT_CONTRACTS_STATE_CACHE", "PGDT_CONTRACTS_STATE_REUSE")
_head = _pyrun(["git", "rev-parse", "HEAD"], cwd=_root).stdout.strip()
# gates.yml: its unit job runs the suite and is itself a required check, so this job neither waits for it nor runs it again. Honoured only inside GitHub
# Actions, so a stray variable in a local shell or in verify.py cannot skip the check.
_judged_by = _os.environ.get("DT_C19_JUDGED_BY") if _os.environ.get("GITHUB_ACTIONS") == "true" else None
if _judged_by:
    _ok, _rc_ok, _c19_detail = True, True, f"judged by {_judged_by}, a required check of the same run"
else:
    _rep, _rc_ok = _os.environ.get("DT_UNIT_RESULTS"), True
    _ch = _ur.choose(_head, _rep)                           # tested in tests/unit/test_unit_results.py
    _src = "the unit job's report" if _ch["use"] else None
    _counts, _bad, _note = _ch.get("counts"), _ch.get("failing") or [], _ch.get("note")
    if _src is None:
        _xml = _pl.Path(_tempfile.mkdtemp()) / "pytest.xml"
        # In parallel when pytest-xdist is installed (the lock file carries it): the suite is 3 min on 8 workers, 8 min serial.
        _par = ["-n", "8"] if __import__("importlib.util").util.find_spec("xdist") else []
        _t = _pyrun([sys.executable, "-m", "pytest", "tests", "-q", *_par, f"--junitxml={_xml}",
                     "-o", f"junit_suite_name={_head}"], cwd=_root, unset=_STATE_CACHE_ENV)
        _rc_ok = _t.returncode == 0
        if _xml.is_file():
            _c, _counts, _bad = _ur.read(_xml)
        else:
            _counts, _bad = dict.fromkeys(_ur.KINDS, 0), []
        _src = "pytest, run here" + (f" ({_note})" if _note else "")
    elif _counts["skipped"]:
        # The report came from the unit job on Linux: run here, on Windows, what it skipped, so
        # that a test which runs only on Windows still runs somewhere.
        _ids = _ur.skipped_node_ids(_rep, _root)
        _xml = _pl.Path(_tempfile.mkdtemp()) / "skipped.xml"
        _t = _pyrun([sys.executable, "-m", "pytest", "-q", f"--junitxml={_xml}", *_ids], cwd=_root, unset=_STATE_CACHE_ENV) if _ids else None
        if _t is not None:
            _rc_ok = _t.returncode in (0, 5)                # 5: nothing collected, all still skipped
            _c2, _n2, _bad2 = _ur.read(_xml) if _xml.is_file() else (None, dict.fromkeys(_ur.KINDS, 0), [])
            _counts = {k: _counts[k] + _n2[k] for k in ("failures", "errors")} | {
                "tests": _counts["tests"], "skipped": _n2["skipped"]}
            _bad = _bad + _bad2
            _src += f"; its {len(_ids)} skipped re-run here: {_n2['tests'] - _n2['skipped']} ran, {_n2['skipped']} still skipped"
        elif _counts["skipped"]:
            _rc_ok, _src = False, _src + f"; {_counts['skipped']} skipped tests could not be named to re-run here"
    _ok, _detail = _ur.verdict(_counts, _bad)
    _c19_detail = f"{_detail} [{_src}]"
check("C19 the unit test suite (tests/) passes", _ok and _rc_ok, _c19_detail if not (_ok and _rc_ok) else _c19_detail[:300])      # a red run names every failing test in full: a cut list hid which five failed on Linux

# C20 ★The layer rule: inside dt/, only dt/db touches the database directly (Phase 3, 2026-08-01)
#   Why: 92 files spelled `docker exec ... psql` by hand, and the fail-closed resolution of the target was copied 26 times. A safety
#   rule in 26 places is a rule fixed in 25 and leaking in one. With it gathered in dt/db, this **keeps a new layer from going the same
#   way**. The old code under analysis/ switches over as Phase 4 moves it into dt/, so only dt/ is looked at here.
#   ★Only code is judged. A plain substring match also caught the comments explaining "moved to the DAO" (the first version did);
#     like the extraction rule of C18 (retired 2026-12-02) tripping on prose, **a checker's own matching must be checked against
#     evidence**.
#   ★2026-08-01 Phase 4b: a ratchet. Phase 3 built dt/db and Phase 4 moved 75 files into dt/, but they do not use the DAO yet.
#     Loosening the contract to "dt/db and everything else" here would let the layer rot quietly, the very state this rebuild set
#     out to end. So a ledger (governance/db_migration_debt.txt) holds them, under the rule that **a file may leave it but never
#     enter it**. Delete the line once the file is converted; the ledger only shrinks.
#   ★2026-09-12 (IWA-111): the scan covers pipelines/ as well as dt/. Outside it, five
#     pipelines/ scripts ran their own docker exec as postgres, bypassing dt/db's target
#     resolution, the DSN route and the per-agent roles, and no ledger listed them.
#     The rule moved to governance/db_layer.py so that unit tests can plant a raw call
#     and watch it fail. Two things are stricter than before: only dt/db itself is
#     exempt (any directory named db used to be), and a file that does not parse
#     fails the contract instead of being skipped.
sys.path.insert(0, str(_root/"governance"))
import db_layer as _dbl

_raw, _unparsable = _dbl.scan(_root)
_new, _gone = _dbl.ratchet(_raw, _dbl.read_ledger(_root/"governance"/"db_migration_debt.txt"))
#   2026-10-08 (Zetrach-Solution/power-grid-dt-history#183, decision 0023): the second half of the rule. A file that spells `-U postgres`
#   itself skips the least-privilege default of dt.db.client.user(). The scan reaches governance/,
#   db/, orchestration/ and .github/ as well, and its ledger
#   (governance/superuser_literal_debt.txt) is a shrink-only baseline like the first one.
_su, _su_unparsable = _dbl.scan_superuser(_root)
_su_new, _su_gone = _dbl.ratchet(_su, _dbl.read_ledger(_root/"governance"/"superuser_literal_debt.txt"))
check("C20 layer rule: in dt/ and pipelines/, only dt/db reaches the database, and nobody spells the superuser by hand (both ledgers only shrink)",
      not _new and not _gone and not _unparsable and not _su_new and not _su_gone and not _su_unparsable,
      (f"new raw database access, not on the ledger: {_new} " if _new else "")
      + (f"on the ledger but converted, delete the line: {_gone} " if _gone else "")
      + (f"could not parse, so not checked: {_unparsable} " if _unparsable else "")
      + (f"new hand-written superuser, not on governance/superuser_literal_debt.txt (take the role from dt.db.client.user()): {_su_new} " if _su_new else "")
      + (f"on the superuser baseline but converted, delete the line: {_su_gone} " if _su_gone else "")
      + (f"could not parse for the superuser scan: {_su_unparsable}" if _su_unparsable else "")
      or f"{len(_raw)} files reach the database directly and {len(_su)} spell the superuser, as the ledgers list (none added)")

# C21 ★Where the provenance lives: the code that made each published run is in this repository (Phase 5, 2026-08-01)
#   Why: on 2026-07-31 the published estimates in the database turned out not to be reproducible from this repository. The commits
#   their provenance records (5751d25 and others) **were not in this repository's history**: values made by the old pipeline, before
#   the migration, were still published. This looks at **where the provenance lives**, not at whether values match, so it is cheap
#   and catches a drift between the products and the workspace early.
#   All 17 handover checks were passing while this was already true.
#   The repository was re-rooted on 2026-12-04 (decision 0056): the code of every run made before then is in the archived history, read-only, which this
#   repository's root superseded. governance/provenance_archive.txt lists those commits, each with that root; a run at one of them has its provenance there,
#   while the root it names is this repository's root. No commit can join the archive now, so the list is bounded by it; a line no published run uses is stale.
_parch_file = _root/"governance"/"provenance_archive.txt"
_parch = dict(l.split()[:2] for l in _parch_file.read_text(encoding="utf-8").splitlines()
              if l.strip() and not l.startswith("#")) if _parch_file.exists() else {}
_roots = set(_sp.run(["git", "rev-list", "--max-parents=0", "HEAD"], cwd=_root, capture_output=True, text=True).stdout.split())
_parch_bad = sorted(o for o, r in _parch.items() if r not in _roots or not re.fullmatch(r"[0-9a-f]{40}", o))


def _archived(sha):
    return len(sha) >= 7 and any(o.startswith(sha) and r in _roots for o, r in _parch.items())


_rows = q("""SELECT run_id, coalesce(git_commit,''), is_published FROM lab_data.estimation_run
             WHERE git_commit IS NOT NULL ORDER BY run_id""")
_orphan_pub, _orphan_any = [], []
_arch_pub = [f"{_rid}@{_sha}" for _rid, _sha, _pub in _rows if _pub == "t" and _archived(_sha)]
_parch_unused = sorted(o for o in _parch if not any(o.startswith(x.split("@")[1]) for x in _arch_pub))
_seen = {_sha: True for _rid, _sha, _pub in _rows if _archived(_sha)}
for _rid, _sha, _pub in _rows:
    if _sha not in _seen:
        _seen[_sha] = _sp.run(["git", "cat-file", "-t", _sha], cwd=_root,
                              capture_output=True).returncode == 0
    if not _seen[_sha]:
        (_orphan_pub if _pub == "t" else _orphan_any).append(f"{_rid}@{_sha}")
#   The known absences sit on a ledger (governance/provenance_debt.txt), the same ratchet as C20. The ten v5R runs were published
#   by the code from before the migration; regenerating them would move published figures, so that is the professor's decision.
#   **A run may leave the ledger but never enter it.**
_pdebt_file = _root/"governance"/"provenance_debt.txt"
_pdebt = {l.strip() for l in _pdebt_file.read_text(encoding="utf-8").splitlines()
          if l.strip() and not l.startswith("#")} if _pdebt_file.exists() else set()
_new_orphan = sorted(set(_orphan_pub) - _pdebt)
_cleared = sorted(_pdebt - set(_orphan_pub))
check("C21 the provenance commit of every published run is in this repository (the debt does not grow)",
      not _new_orphan and not _cleared and not _parch_bad and not _parch_unused,
      (f"★newly published without provenance: {_new_orphan[:3]} ({len(_new_orphan)} runs at {sorted({x.split('@')[1] for x in _new_orphan})}) " if _new_orphan else "")
      + (f"the ledger is stale (resolved): {_cleared[:3]} " if _cleared else "")
      + (f"★provenance_archive.txt names a root that is not this repository's, or a short sha: {_parch_bad[:3]} " if _parch_bad else "")
      + (f"provenance_archive.txt is stale (no published run at): {_parch_unused[:3]}" if _parch_unused else "")
      or f"{sum(1 for r in _rows if r[2]=='t')} published, {len(_orphan_pub)} without provenance"
         f" = as the ledger lists (v5R: regenerating moves figures, so it needs a decision);"
         f" {len(_arch_pub)} at {len(_parch)} commit(s) of the archived history (provenance_archive.txt)")

# C22 DISCLOSURE: the decision for what is handed out exists, is fail-closed, and pins the open-data decision (Phase 6, 2026-08-01; rewritten 2026-11-13)
#   The project lead decided on 2026-11-13 that the public-data estimates are open data behind member login: there is no capacity floor and no coarser grain on offer.
#   What this contract holds: NDA-derived output never leaves at any grain, an unknown grain and an unlabelled simulated value are refused, the public audience is
#   not served station hours, and a signed-in member IS served a station's hourly series. The last row pins the decision: reintroducing a floor fails C22.
sys.path.insert(0, str(_root))
from dt.core.disclosure_rules import decide as _dec  # noqa: E402

_probe = [
    ("NDA-derived output, even aggregated",  _dec("partner", "area_hourly", derived_from_proprietary=True), False),
    ("an unknown grain",     _dec("public", "station_15min"), False),
    ("simulated values without a label are refused", _dec("partner", "area_hourly", evidence_class="simulated", labelled=False), False),
    ("simulated values with a label are allowed", _dec("partner", "area_hourly", evidence_class="simulated", labelled=True), True),
    ("a member is served a station's hourly series (the open-data decision; a floor fails here)", _dec("authenticated", "station_hourly"), True),
    ("the public audience is not served station hours", _dec("public", "station_hourly"), False),
]
_PROBE_ROWS = 6                                                          # the contract names its own size: a shorter list is a failure, not a smaller check
_wrong = [n for n, d, want in _probe if bool(d) != want]
_pol = (_root/"governance"/"policies"/"disclosure.yaml").exists()
check("C22 the disclosure decision exists and is fail-closed", not _wrong and _pol and len(_probe) == _PROBE_ROWS,
      f"★wrong decisions: {_wrong}" if _wrong else
      (f"probe rows: {len(_probe)}, expected {_PROBE_ROWS}" if len(_probe) != _PROBE_ROWS else
      "no policy file" if not _pol else
       f"all {len(_probe)} as expected (rules: governance/policies/disclosure.yaml)"))

# C23 ★The direction of writes between layers: only a declared writer writes to a schema (Phase 8, 2026-08-01)
#   Why: 66 modules write to 6 schemas, and nowhere said which pairs were meant. Whether "the estimating side writes to an evidence
#   schema" was a considered exception or an accident could not be told.
#   It is also **the seam of the tenant boundary**. Once users run their own scenarios, that code writes to a tenant schema and never
#   to ours. Adding a boundary to code that grew without one is expensive; declare it while there is one tenant.
import yaml as _yaml  # noqa: E402

_pol = _yaml.safe_load((_root/"governance"/"policies"/"layering.yaml").read_text(encoding="utf-8"))
_WRITE = re.compile(r"(?:INSERT\s+INTO|UPDATE|DELETE\s+FROM|COPY|CREATE\s+(?:TABLE|VIEW|MATERIALIZED\s+VIEW)"
                    r"|TRUNCATE|DROP\s+TABLE)\s+(?:IF\s+NOT\s+EXISTS\s+)?([a-z_]+)\.([a-z_0-9]+)", re.I)


def _pkg(path):
    p = path.relative_to(_root).as_posix().replace("/", ".")
    return p[:-3] if p.endswith(".py") else p


_bad_write = []
for _py in sorted(list((_root/"dt").rglob("*.py")) + list((_root/"pipelines").rglob("*.py"))):
    _mod = _pkg(_py)
    _txt = _py.read_text(encoding="utf-8", errors="replace")
    for _schema, _table in {(s.lower(), t.lower()) for s, t in _WRITE.findall(_txt)}:
        _spec = _pol["schemas"].get(_schema)
        if _spec is None:
            _bad_write.append(f"{_mod} -> {_schema} (schema not declared)")
            continue
        _writers = _spec.get("writers", [])
        if "*" in _writers or any(_mod == w or _mod.startswith(w + ".") for w in _writers):
            continue
        # An append-only audit table may be written from any layer: an audit record that only privileged code can write misses
        # what it should record. The policy declares it, so the check follows.
        if f"{_schema}.{_table}" in _spec.get("append_only_from_anywhere", []):
            continue
        # a declared exception?
        if any(e.get("who") == _mod and e.get("writes", "").endswith(_table)
               for e in _spec.get("exceptions", [])):
            continue
        _bad_write.append(f"{_mod} -> {_schema}.{_table}")
check("C23 writes between layers go only where declared (the seam of the tenant boundary)", not _bad_write,
      f"★{len(_bad_write)} undeclared writes: {_bad_write[:3]}" if _bad_write
      else f"{len(_pol['schemas'])} schemas, declared writers only (exceptions documented)")

# C24 ★A repository root written as a fixed depth really points at the root (Phase 9, 2026-08-01)
#   Why: a fixed depth such as `parents[2]` is right only at the folder depth the file sits at today. It broke three times during the
#   rebuild: the engine (analysis/unified -> dt/engine/estimate/v6_5), the three scripts moved to pipelines/, and gen_key_numbers
#   (scripts -> dt/publish). Each parsed and imported, and **only said "no input" when it ran**. A check that fails the moment a depth
#   is off works better than rewriting 30 files.
#   ★Judged on the syntax tree. A plain text match catches **the comments that explain this rule** (it did). The same shape as C18
#     (retired 2026-12-02) tripping on the ledger's prose and C20 on a comment about a move: the third time. **Check a checker's own
#     matching, every time.**
import ast as _ast  # noqa: E402

_depth_bad = []
for _py in sorted(_p for _d in ("dt", "pipelines", "governance") for _p in (_root/_d).rglob("*.py")):
    try:
        _tree = _ast.parse(_py.read_text(encoding="utf-8", errors="replace"))
    except SyntaxError:
        continue
    for _node in _ast.walk(_tree):
        # only the form .parents[N]; N can be judged only when it is an integer literal
        if not (isinstance(_node, _ast.Subscript)
                and isinstance(_node.value, _ast.Attribute)
                and _node.value.attr == "parents"
                and isinstance(_node.slice, _ast.Constant)
                and isinstance(_node.slice.value, int)):
            continue
        _n = _node.slice.value
        _parents = _py.resolve().parents
        _target = _parents[_n] if _n < len(_parents) else None
        if _target != _root.resolve():
            _depth_bad.append(f"{_py.relative_to(_root).as_posix()}:{_node.lineno} "
                              f"parents[{_n}] -> {_target.name if _target else 'out of range'}")
check("C24 every repository root written as a fixed depth points at the root", not _depth_bad,
      f"★{len(_depth_bad)} off: {_depth_bad[:3]}" if _depth_bad
      else "every fixed depth points at the root (or a marker file is used)")

# C25 ★No new hard-coded database target (2026-08-01, found during the move to the DAO)
#   44 files wrote the warehouse container's name as a string literal and ignored DT_DB_CONTAINER entirely.
#   CLAUDE.md says never to write to the frozen baseline, and that protection rests on
#   the environment variable. For those 44 files there was no protection: pointed at the freeze
#   bundle, they still reached for the development database. A matter of safety, not hygiene.
#   Moving them to dt/db removes the problem by construction; first, a ratchet like the ledgers keeps it **from growing**.
_hard = []
for _py in sorted(list((_root/"dt").rglob("*.py")) + list((_root/"pipelines").rglob("*.py"))):
    if _py.parent.name == "db":
        continue
    _t = _py.read_text(encoding="utf-8", errors="replace")
    if '"pgdt-db"' in _t and "DT_DB_CONTAINER" not in _t:   # the container by its pgdt name; the name it carries on a host is never in the tree
        _hard.append(_py.relative_to(_root).as_posix())
_hard_ledger = _root/"governance"/"hardcoded_container_debt.txt"
_hd = {l.strip() for l in _hard_ledger.read_text(encoding="utf-8").splitlines()
       if l.strip() and not l.startswith("#")} if _hard_ledger.exists() else set()
_hard_new = sorted(set(_hard) - _hd)
_hard_gone = sorted(_hd - set(_hard))
check("C25 no new hard-coded database target (where the frozen database's protection does not reach)",
      not _hard_new and not _hard_gone,
      (f"★new: {_hard_new[:3]} " if _hard_new else "") + (f"the ledger is stale: {_hard_gone[:3]}" if _hard_gone else "")
      or f"{len(_hard)} hard-coded, as the ledger lists (moving them to dt/db removes them by construction)")

# C26 ★The seal on the incident migrations holds (2026-08-05)
#   Why: apply_migrations --status listed 013 (the incident of 2026-07-28 itself) and 014 (its reversal) as "not applied: apply with
#   --apply". Replaying 013 would move the 40 leaf partitions of the live SSOT (15 GB) into the archive schema, documented as safe to
#   drop, and every contract would keep passing (SET SCHEMA does not detach a partition). The seal is db/SEALED.txt, and the tool
#   refuses --apply altogether without it. This contract checks that the seal exists and is wired.
_seal_p = _root/"db"/"SEALED.txt"
_seal = {l.split("|",1)[0].strip() for l in _seal_p.read_text(encoding="utf-8").splitlines()
         if l.strip() and not l.startswith("#") and "|" in l} if _seal_p.exists() else set()
_am_src = (_root/"db"/"apply_migrations.py").read_text(encoding="utf-8", errors="replace")
_seal_wired = "SEALED.txt" in _am_src and "_load_sealed" in _am_src
check("C26 the seal on the incident migrations (013/014) exists and is wired",
      {"013","014"} <= _seal and _seal_wired,
      ("★the seal file is missing, or 013/014 are gone from it" if not ({"013","014"} <= _seal)
       else "★the tool does not read the seal file" if not _seal_wired
       else f"{len(_seal)} sealed; apply_migrations requires the seal file (fail-closed)"))

# C28 the publication surface is declared, not improvised (2026-09-08)
#
#   Phase 1 splits the database into a development copy that stays here and a
#   publication copy that travels. However that dump is written, it decides what
#   leaves the machine -- and before this contract nothing recorded the decision:
#   canonical and release held 30 base tables and metadata.table_catalog knew
#   about none of them.
#
#   So this asks the one question a dump command cannot answer for itself: has a
#   human classified every table on the publication face? A table added to
#   canonical is unclassified until someone says what it is, and until then it
#   must not ship. C12 already proves no view there reaches into proprietary;
#   this proves nothing arrives there unlabelled.
#
#   It earned its keep before it shipped. canonical.audit_scorecard holds our own
#   self-assessment, graded per dimension with the violations in text, currently
#   including a C. Nothing about its name or its schema would have kept it out of
#   a dump driven by schema name; migrate_017 marks it lab.
#   (Enumerated through pg_class for the same reason as C13: the information schema hides a table the role has no grant on.)
r = q("""SELECT n.nspname, t.relname FROM pg_class t JOIN pg_namespace n ON n.oid = t.relnamespace
         WHERE n.nspname IN ('canonical','release') AND t.relkind IN ('r', 'p')
           AND NOT EXISTS (SELECT 1 FROM metadata.table_catalog c
                           WHERE c.schema_name=n.nspname AND c.table_name=t.relname)
         ORDER BY 1,2""")
_unclassified = [f"{a}.{b}" for a, b in r]
#   A publication-face table marked proprietary is a contradiction rather than an
#   omission: the catalogue would be saying the NDA data sits in the schema that
#   gets served. Fail loudly instead of trusting the dump to filter it out.
r2 = q("""SELECT schema_name||'.'||table_name FROM metadata.table_catalog
          WHERE schema_name IN ('canonical','release') AND sensitivity='proprietary'
          ORDER BY 1""")
_nda_on_face = [a for (a,) in r2]
r3 = q("""SELECT count(*) FILTER (WHERE sensitivity='public'),
                 count(*) FILTER (WHERE sensitivity='lab')
          FROM metadata.table_catalog WHERE schema_name IN ('canonical','release')""")
_n_pub, _n_lab = int(r3[0][0]), int(r3[0][1])
check("C28 publication surface fully classified (canonical/release)",
      not _unclassified and not _nda_on_face,
      (f"★unclassified {len(_unclassified)}: {_unclassified[:6]}" if _unclassified else "")
      + (f" ★proprietary on the publication face: {_nda_on_face}" if _nda_on_face else "")
      or f"public {_n_pub} / lab {_n_lab}, every base table registered")

# C29 ★Every tracked path has exactly one owner (decision 0015 §3, 2026-09-15)
#   Charter §5 as data: governance/policies/roles.yaml maps each path to its owning role,
#   its review tier and, where decision 0010 §2 reserves it, a reserved class. The longest
#   matching rule wins, so a path has one owner by construction; this fails on a path no
#   rule reaches, on an owner, tier or reserved class the file does not declare, and on a
#   .github/CODEOWNERS that roles.yaml would not generate. Its self-test must bite first:
#   an ownership check that passes by checking nothing is the failure CLAUDE.md warns of.
import importlib.util as _ilu

_ps = _ilu.spec_from_file_location("_policy", _root / "governance" / "policy.py")
_pol = _ilu.module_from_spec(_ps)
_ps.loader.exec_module(_pol)
_pol_ok, _pol_lines = _pol.self_test()
_tracked_all = _pol.tracked_paths(_root)
_pol_probs = _pol.problems(_tracked_all)
# The guard of the result is its own file (governance/policies/guarded_paths.yaml, read by guard_diff.py): well formed, and every rule matches a tracked path.
sys.path.insert(0, str(_root / "governance"))
import guarded_paths as _gp

_gp_ok, _gp_lines = _gp.self_test()
_pol_ok = _pol_ok and _gp_ok
_pol_lines = _pol_lines + _gp_lines
if _gp.FILE.is_file():
    _pol_probs += _gp.problems(_gp.load(), _tracked_all)
_co = _root / ".github" / "CODEOWNERS"
if not _co.exists() or _co.read_text(encoding="utf-8") != _pol.codeowners():
    _pol_probs.append(".github/CODEOWNERS is not what roles.yaml generates (governance/policy.py --codeowners)")
check("C29 every tracked path has exactly one owner (governance/policies/roles.yaml)",
      _pol_ok and not _pol_probs,
      ("★the self-test does not bite: " + "; ".join(l.strip() for l in _pol_lines if "FAILED" in l)) if not _pol_ok
      else ("★" + "; ".join(_pol_probs[:5]) if _pol_probs
            else f"{len(_tracked_all)} paths, one owner each; CODEOWNERS generated; self-test bites"))

# C30 A measured device with a secondary voltage is a transformer (decision 0020, consequences; the guard for the Kansai retype)
#   Only a transformer has two sides, so `voltage_kv_sec` present on a row typed anything else means the type is wrong. Kansai's 130
#   transformers were typed `line` until the 2026-10-14 reload; the loader's rule is now in the data, and this keeps it there.
#   It guards the STORED DATA: it moves no estimate (the Validator measured 0 of 1,271 Kansai stations changed by the retype).
#   One direction only: a transformer with no secondary voltage is allowed (TEPCO's rows have none; 40 of Hokkaido's 74 have none).
#   Two things make it hard to pass by looking at nothing: it must examine devices (a floor, not a share), and its own predicate is
#   run first over synthetic rows, one of them with a NULL type (`<> 'transformer'` is NULL there, so a naive test misses it).
#   One scan of flow_measured answers both numbers (it was two): the rows with a secondary voltage, grouped per device; every group is a device that carries one, and a
#   group with a row of another type is a violation. The self-test runs the same statement.
def _c30_counts(source):
    """(violations, devices seen): devices (utility, fiscal_year, equipment_id) in `source` with a secondary voltage whose type is not 'transformer', and devices with a
    secondary voltage at all."""
    v, n = q(f"""SELECT count(*) FILTER (WHERE bad), count(*) FROM (
                   SELECT bool_or(equipment_type IS DISTINCT FROM 'transformer') AS bad FROM ({source}) s
                    WHERE voltage_kv_sec IS NOT NULL GROUP BY utility, fiscal_year, equipment_id) d""")[0]
    return int(v), int(n)


def _c30_violations(source):
    """The self-test's count: the live read's statement, on synthetic rows."""
    return _c30_counts(source)[0]


_C30 = "C30 a measured device with a secondary voltage is a transformer"
_c30_synth = lambda *rows: "SELECT * FROM (VALUES " + ", ".join(rows) + ") AS t(utility, fiscal_year, equipment_id, equipment_type, voltage_kv_sec)"
_c30_bites = (_c30_violations(_c30_synth("('X', 2024, 'a', 'line', 33.0)")) == 1                                   # a line with a secondary voltage
              and _c30_violations(_c30_synth("('X', 2024, 'a', NULL, 33.0)")) == 1                                # a NULL type with one
              and _c30_violations(_c30_synth("('X', 2024, 'a', 'transformer', 33.0)")) == 0                       # a transformer with one: fine
              and _c30_violations(_c30_synth("('X', 2024, 'a', 'line', NULL)", "('X', 2024, 'b', 'transformer', NULL)")) == 0   # none: fine
              and _c30_violations(_c30_synth("('X', 2024, 'a', 'line', 33.0)", "('X', 2025, 'a', 'line', 33.0)",
                                             "('Y', 2024, 'a', 'line', 33.0)")) == 3)                              # counted per utility, year and id
_c30_bad, _c30_seen = _c30_counts("SELECT utility, fiscal_year, equipment_id, equipment_type, voltage_kv_sec FROM public_data.flow_measured")
check(_C30, _c30_bites and _c30_bad == 0 and _c30_seen >= 100,
      ("the predicate does not bite on its synthetic rows" if not _c30_bites
       else f"{_c30_bad} devices have a secondary voltage and are not a transformer" if _c30_bad
       else f"only {_c30_seen} devices carry a secondary voltage: the contract is looking at (almost) nothing" if _c30_seen < 100
       else f"self-test bites; {_c30_seen} devices carry a secondary voltage, none is typed as anything but a transformer"))

# C31-C33 ★Decision 0020: the usage of each relation, and the ledger of answer-key equipment (migrate_028)
#   Why: the list of "tables the estimating side must not read" existed only as a hand-written Python list, with nothing to keep it
#   equal to the database. The answer key was a flag on 60 million rows, and the only check was "zero leaked" (a member left
#   unflagged could not be seen).
#   ★Until migrate_028 is applied these three pass **and say so** (never silently: the detail reads pending). Once applied they bite,
#   which a mutation test on a throwaway database confirms (IWA-W1).

# C31 FORBIDDEN (the firewall's list) equals the catalog's evaluation_only + source
if _m028:
    _cat = {r[0] for r in q("SELECT schema_name || '.' || table_name FROM metadata.table_catalog "
                            "WHERE usage IN ('evaluation_only', 'source')")}
    # An entry created by a later migration is pending on THAT MIGRATION (governance/firewall_scope.py
    # PENDING_MIGRATION / PENDING_CATALOG), never on the table's absence: a typo in an entry must fail at once.
    _applied = {r[0] for r in q("SELECT version FROM metadata.schema_migrations")}
    # Existence is read from the catalog, not with to_regclass(): to_regclass needs USAGE on the table's schema, and the read-only CI role (pgdt_ci_ro, migrate_072) has none
    # on raw_data, archive, proprietary and the other schemas of the firewall list. pg_class and pg_namespace are readable by every role.
    def _relations_present(names):
        return {r[0] for r in q("SELECT n FROM unnest(ARRAY[" + ",".join("'" + t + "'" for t in sorted(names)) + "]) AS n WHERE EXISTS "
                                "(SELECT 1 FROM pg_class c JOIN pg_namespace ns ON ns.oid = c.relnamespace WHERE ns.nspname || '.' || c.relname = n)")}
    _exists = _relations_present(_fw.FORBIDDEN)
    # The probe must bite, under whatever role runs the contracts: of one relation that exists and one that does not, it returns exactly the one that exists.
    _probe_ok = _relations_present({"lab_data.substation_master", "validation.no_such_relation_c31_probe"}) == {"lab_data.substation_master"}
    _list, _pend, _fw_problems = _fw.pending_split(_applied, _exists)
    _cat_cmp = _cat - {n for n, _v in _pend}
    check("C31 the firewall list equals the catalog's evaluation_only + source (decision 0020)",
          _cat_cmp == _list and not _fw_problems and _probe_ok,
          (f"only in FORBIDDEN {sorted(_list - _cat_cmp)}; only in the catalog {sorted(_cat_cmp - _list)}; "
           f"{'; '.join(_fw_problems) or 'no entry problems'}{'' if _probe_ok else '; the existence probe does not bite'}") if (_cat_cmp != _list or _fw_problems or not _probe_ok)
          else f"{len(_list)} tables, the same in both; {len(_pend)} entries pending on a migration not applied yet: "
               f"{sorted(set(v for _n, v in _pend)) or 'none'}")
else:
    check("C31 the firewall list equals the catalog's evaluation_only + source (decision 0020)", True, _PENDING)

# C32 What an evaluation-only relation is built from is evaluation-only or source, and every validation relation has a usage
if _m028:
    _bad_dep = q("""
      WITH RECURSIVE ev AS (
        SELECT c.oid FROM metadata.table_catalog t
          JOIN pg_namespace n ON n.nspname = t.schema_name
          JOIN pg_class c ON c.relnamespace = n.oid AND c.relname = t.table_name
         WHERE t.usage = 'evaluation_only'),
      dep(view_oid, ref_oid) AS (
        SELECT r.ev_class, d.refobjid FROM pg_rewrite r
          JOIN pg_depend d ON d.objid = r.oid AND d.classid = 'pg_rewrite'::regclass
                          AND d.refclassid = 'pg_class'::regclass
         WHERE d.refobjid <> r.ev_class),
      closure(oid) AS (
        SELECT oid FROM ev UNION
        SELECT dep.ref_oid FROM closure JOIN dep ON dep.view_oid = closure.oid)
      SELECT DISTINCT n.nspname || '.' || c.relname
        FROM closure JOIN pg_class c ON c.oid = closure.oid JOIN pg_namespace n ON n.oid = c.relnamespace
       WHERE c.relkind IN ('r', 'v', 'm', 'p') AND n.nspname NOT IN ('pg_catalog', 'information_schema')
         AND NOT EXISTS (SELECT 1 FROM metadata.table_catalog t
                          WHERE t.schema_name = n.nspname AND t.table_name = c.relname
                            AND t.usage IN ('evaluation_only', 'source'))
       ORDER BY 1""")
    _no_use = q("""SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                    WHERE n.nspname = 'validation' AND c.relkind IN ('r', 'v', 'm', 'p')
                      AND NOT EXISTS (SELECT 1 FROM metadata.table_catalog t
                                       WHERE t.schema_name = 'validation' AND t.table_name = c.relname
                                         AND t.usage IS NOT NULL) ORDER BY 1""")
    check("C32 what an evaluation-only relation is built from is evaluation-only or source; every validation relation has a usage",
          not _bad_dep and not _no_use,
          f"built from relations that are not evaluation_only/source: {[x[0] for x in _bad_dep]}; "
          f"validation relations without a usage: {[x[0] for x in _no_use]}" if (_bad_dep or _no_use)
          else "closure and the validation schema are marked")
else:
    check("C32 what an evaluation-only relation is built from is evaluation-only or source; every validation relation has a usage", True, _PENDING)

# C33 The ledger of answer-key equipment agrees with the flag (both ways), with the derivation rules (both ways) and with the block on the
#   estimation input
if _m028:
    _flag_col = q("SELECT count(*) FROM information_schema.columns WHERE table_schema = 'public_data' "
                  "AND table_name = 'flow_measured' AND column_name = 'is_lt_truth'")[0][0] == "1"
    _lost = _gained = "n/a (the flag column has been dropped)"
    if _flag_col:
        _lost, _gained = q(f"""
          WITH f AS (SELECT utility, {_KY} AS fy, equipment_id FROM public_data.flow_measured
                      WHERE is_lt_truth GROUP BY 1, 2, 3)
          SELECT (SELECT count(*) FROM f WHERE NOT EXISTS (SELECT 1 FROM validation.flow_truth_membership m
                    WHERE m.utility = f.utility AND m.fiscal_year = f.fy AND m.equipment_id = f.equipment_id)),
                 (SELECT count(*) FROM validation.flow_truth_membership m WHERE NOT EXISTS
                    (SELECT 1 FROM f WHERE m.utility = f.utility AND m.fiscal_year = f.fy AND m.equipment_id = f.equipment_id))""")[0]
    _d_lost, _d_gained = q("""
      WITH d AS (SELECT DISTINCT equipment_id FROM public_data.flow_measured
                  WHERE utility = 'TEPCO' AND fiscal_year = 2023 AND scope IN ('KT', 'LL6')),
           m AS (SELECT equipment_id FROM validation.flow_truth_membership
                  WHERE utility = 'TEPCO' AND fiscal_year = 2023)
      SELECT (SELECT count(*) FROM d WHERE equipment_id NOT IN (SELECT equipment_id FROM m)),
             (SELECT count(*) FROM m WHERE equipment_id NOT IN (SELECT equipment_id FROM d))""")[0]
    # members that are measured devices (the year the views give) and are visible in the estimation input: from C1's one read of the input (_input_read, 'leak')
    _leak = str(_input_n["leak"])
    _orph = q("""SELECT count(*) FROM validation.flow_truth_membership m
                  WHERE NOT EXISTS (SELECT 1 FROM validation.flow_truth_rule r WHERE r.utility = m.utility AND r.rule = m.rule
                                       AND r.rule_version = m.rule_version)""")[0][0]
    _ok33 = (str(_lost) in ("0",) or not _flag_col) and (str(_gained) in ("0",) or not _flag_col) \
            and _d_lost == "0" and _d_gained == "0" and _leak == "0" and _orph == "0" \
            and not (_m041 and _fy.bad(_year_problems, _fy.C33_NAMES))
    check("C33 the truth membership agrees with the flag and with TEPCO FY2023's rule, in both directions, and none of it reaches the estimation input",
          _ok33,
          f"flagged but not members {_lost}; members not flagged {_gained}; TEPCO FY2023 rule: missing {_d_lost}, extra {_d_gained}; "
          f"members visible in the estimation input {_leak}; members without a rule {_orph}; "
          f"years: {_fy.describe(_year_problems, _fy.C33_NAMES) if _m041 else _PENDING_041}" if not _ok33
          else f"flag={'agrees' if _flag_col else 'dropped'}; TEPCO FY2023 rule agrees; no member reaches the input; every member has its rule; years: "
               + (_fy.describe(_year_problems, _fy.C33_NAMES) if _m041 else _PENDING_041))
else:
    check("C33 the truth membership agrees with the flag and with TEPCO FY2023's rule, in both directions, and none of it reaches the estimation input", True, _PENDING)

import hold_rows as _hr  # governance/hold_rows.py: what a row that holds something back must carry

# C34 ★Held equipment (kept out of the estimation input until it is classified, migrate_029) is not in the answer key and does not reach the input
_m029 = q("SELECT count(*) FROM metadata.schema_migrations WHERE version = '029'")[0][0] == "1"
_C34 = "C34 devices held out of the estimation input are not answer-key members and do not reach the input"
if _m029:
    _h_member = q("""SELECT count(*) FROM public_data.flow_input_hold h JOIN validation.flow_truth_membership m
                      USING (utility, fiscal_year, equipment_id)""")[0][0]
    _h_reach = str(_input_n["hold"])          # held devices in the estimation input: from C1's one read of the input (_input_read, 'hold')
    _h_n = q(_hr.COUNT)[0][0]
    # a reason, a decider and an explicit year on every hold; with migrate_041, a declared year, and a rule that says why for a held year (governance/hold_rows.py)
    _h_noreason, _h_badyear = q(_hr.BLANK)[0][0], q(_hr.BAD_YEAR)[0][0]
    _h_decl = q(_hr.DECLARATION_TABLE)[0][0] == "t"
    _h_undecl, _h_nowhy, _h_norule = ((q(_hr.UNDECLARED)[0][0], q(_hr.HELD_WITHOUT_WHY)[0][0], q(_hr.HELD_RULE_MISSING)[0][0]) if _h_decl else (None, None, None))
    _h_ok, _h_detail = _hr.verdict(_h_n, _h_noreason, _h_badyear, _h_undecl, _h_nowhy, _h_norule)
    # a hold that matches no measured row passes every other test silently (the checker that shrank
    # instead of failing); the hold must name something that exists
    _h_dangling = q("""SELECT count(*) FROM public_data.flow_input_hold h
                        WHERE NOT EXISTS (SELECT 1 FROM public_data.flow_measured f
                                           WHERE f.utility = h.utility AND f.fiscal_year = h.fiscal_year
                                             AND f.equipment_id = h.equipment_id)""")[0][0]
    check(_C34, _h_member == "0" and _h_reach == "0" and _h_dangling == "0" and _h_ok,
          f"members among them {_h_member}; reaching the input {_h_reach}; matching no measured row {_h_dangling}; {_h_detail}")
else:
    check(_C34, True, "migrate_029 is not applied yet: PENDING, this contract bites from the window (decision 0020)")

# C35 The area-weighted PV roll-up on the 500 m grid (migrate_031, IWA-154, decision 0019 phase 1) conserves,
#     loses no station, and moves nothing for a mesh that lies wholly in the station the old allocation chose.
#     A comparison only: canonical.substation_pv is unchanged and no estimate reads the grid relations.
#     The numbers are computed and recorded by the dbt models pv_rollup_report and pv_rollup_movement, which
#     grid.pv_rollup_report and grid.pv_rollup_movement are views over since migrate_067 (migrate_031 computed
#     them first, as tables); this recomputes the totals from the cells and the roll-up themselves, so a report
#     that disagrees with them cannot pass, and reports the border loss of the raw-area weighting as a
#     diagnostic (a computed finding, not a threshold).
_m031 = q("SELECT count(*) FROM metadata.schema_migrations WHERE version = '031'")[0][0] == "1"
_C35 = "C35 the area-weighted PV roll-up conserves capacity, loses no station, and moves nothing for a mesh wholly inside its old station"
if _m031:
    def _rep(item):
        r = q(f"SELECT pv_res_kw, pv_com_kw FROM grid.pv_rollup_report WHERE item = '{item}'")
        return (float(r[0][0]), float(r[0][1])) if r else (None, None)
    _tot = q("""SELECT (SELECT coalesce(sum(pv_res_kw),0) FROM grid.pv_capacity_cell),
                       (SELECT coalesce(sum(pv_com_kw),0) FROM grid.pv_capacity_cell),
                       (SELECT coalesce(sum(pv_res_kw),0) FROM grid.substation_pv_area_weighted),
                       (SELECT coalesce(sum(pv_com_kw),0) FROM grid.substation_pv_area_weighted),
                       (SELECT coalesce(sum(pv_res_kw),0) FROM grid.pv_rollup_movement),
                       (SELECT coalesce(sum(pv_com_kw),0) FROM grid.pv_rollup_movement)""")[0]
    _cell_r, _cell_c, _roll_r, _roll_c, _mov_r, _mov_c = (float(x) for x in _tot)
    _unc_r, _unc_c = _rep("uncovered_cells")
    _in_r, _in_c = _rep("mesh_1km_total")
    _lost_r, _lost_c = _rep("no_registry_child")
    _bl_r, _bl_c = _rep("raw_area_border_loss")
    _missing = [n for n, v in (("uncovered_cells", _unc_r), ("mesh_1km_total", _in_r), ("no_registry_child", _lost_r),
                               ("raw_area_border_loss", _bl_r)) if v is None]

    def _close(a, b):
        return abs(a - b) <= 1e-6 * max(abs(a), abs(b), 1.0)
    _split_ok = not _missing and _close(_in_r - _lost_r, _cell_r) and _close(_in_c - _lost_c, _cell_c)
    _roll_ok = not _missing and _close(_cell_r - _unc_r, _roll_r) and _close(_cell_c - _unc_c, _roll_c)
    _mov_ok = _close(_cell_r, _mov_r) and _close(_cell_c, _mov_c)          # the movement classes are the whole
    _stat_lost = q("""SELECT count(*) FROM canonical.substation_pv p
                       WHERE coalesce(p.pv_total_kw, 0) > 0
                         AND NOT EXISTS (SELECT 1 FROM grid.substation_pv_area_weighted w
                                          WHERE w.utility = p.utility AND w.station_id = p.station_id AND w.pv_total_kw > 0)""")[0][0]
    _exact = q("""SELECT coalesce(sum(abs(pv_res_moved) + abs(pv_com_moved)), 0), coalesce(sum(meshes), 0)
                    FROM grid.pv_rollup_movement
                   WHERE class = 'not straddling: every child cell lies wholly in the old station'""")[0]
    _moved_exact, _n_exact = float(_exact[0]), int(_exact[1])
    _exact_ok = _n_exact > 0 and _moved_exact <= 1e-3    # kW, absolute: a class that is empty proves nothing, and a tolerance relative to the national total would hide a planted 5 kW
    _by_class = q("SELECT class || ' ' || meshes || ' ' || round((pv_res_moved / 1e3)::numeric, 1) FROM grid.pv_rollup_movement ORDER BY class")
    check(_C35, _split_ok and _roll_ok and _mov_ok and _stat_lost == "0" and _exact_ok,
          f"split conserves {_split_ok}; roll-up conserves {_roll_ok}; movement classes sum to the whole {_mov_ok}; "
          f"stations with PV lost {_stat_lost}; whole-in-old-station class {_n_exact} meshes moved {_moved_exact:.6f} kW; "
          f"{'missing report rows ' + str(_missing) + '; ' if _missing else ''}"
          f"raw-area border loss {(_bl_r or 0) / 1e3:.1f} MW residential, {(_bl_c or 0) / 1e3:.1f} MW commercial (diagnostic); "
          f"MW moved (residential) by class: {'; '.join(r[0].rsplit(' ', 2)[0] + ' ' + r[0].rsplit(' ', 1)[1] for r in _by_class)}")
else:
    check(_C35, True, "migrate_031 is not applied yet: PENDING, this contract bites from the window")

# C36 The grid feature tables (migrate_032, IWA-154, grid step 2) carry their provenance, conserve, and are not doubled.
#     Feature tables only: nothing reads them. Every row says where its value came from (native_resolution,
#     derivation); the database already refuses a missing or inconsistent pair, and this checks that each table holds
#     the pair its source implies (dwellings from 250 m and land use from 100 m are nested sums; census is an equal
#     split and climate a copy of 1 km values), that no weighted mean is undefined above a stated bound, that the
#     census totals equal the 1 km table's (recomputed here, not read from the loader's report), that the climate
#     values are exactly the parent's, and that land use is not doubled (a 500 m cell holds at most 25 cells of 100 m,
#     and its classes sum to n100). PENDING until migrate_032 is applied AND the loader has run.
UNDEFINED_ZERO_WEIGHT_BOUND = 0      # rows with derivation undefined_zero_weight, over all four tables
_m032 = q("SELECT count(*) FROM metadata.schema_migrations WHERE version = '032'")[0][0] == "1"
_C36 = "C36 the grid feature tables carry their provenance, conserve the 1 km totals, and are not doubled"
_f_loaded = _m032 and q("SELECT count(*) FROM grid.feature_report WHERE item = 'loaded'")[0][0] == "1"
if _f_loaded:
    _expect = {"feature_dwelling_500m": ("250m", "nested_sum"), "feature_landuse_500m": ("100m", "nested_sum"),
               "feature_census_500m": ("1km", "equal_split"), "feature_climate_500m": ("1km", "replicated")}
    _bad_pair, _rows = [], {}
    for _t, (_nr, _dv) in _expect.items():
        _rows[_t] = int(q(f"SELECT count(*) FROM grid.{_t}")[0][0])
        _bad = int(q(f"SELECT count(*) FROM grid.{_t} WHERE native_resolution <> '{_nr}' OR derivation <> '{_dv}'")[0][0])
        if _bad or not _rows[_t]:
            _bad_pair.append(f"{_t}: {_bad} rows with another pair, {_rows[_t]} rows")
    _undef = int(q("""SELECT (SELECT count(*) FROM grid.feature_dwelling_500m WHERE derivation = 'undefined_zero_weight')
                         + (SELECT count(*) FROM grid.feature_landuse_500m WHERE derivation = 'undefined_zero_weight')
                         + (SELECT count(*) FROM grid.feature_census_500m WHERE derivation = 'undefined_zero_weight')
                         + (SELECT count(*) FROM grid.feature_climate_500m WHERE derivation = 'undefined_zero_weight')""")[0][0])
    _cen = q("""SELECT (SELECT coalesce(sum(population), 0) FROM grid.feature_census_500m),
                       (SELECT coalesce(sum(households), 0) FROM grid.feature_census_500m),
                       (SELECT coalesce(sum(c.population), 0) FROM public_data.census_mesh_1km c
                         WHERE EXISTS (SELECT 1 FROM grid.cell_500m g WHERE left(g.mesh_code, 8) = c.mesh_1km)),
                       (SELECT coalesce(sum(c.households), 0) FROM public_data.census_mesh_1km c
                         WHERE EXISTS (SELECT 1 FROM grid.cell_500m g WHERE left(g.mesh_code, 8) = c.mesh_1km))""")[0]
    _cp, _ch, _sp, _sh = (float(x) for x in _cen)
    _cen_ok = abs(_cp - _sp) <= 1e-6 * max(_sp, 1.0) and abs(_ch - _sh) <= 1e-6 * max(_sh, 1.0)
    _clim_bad = int(q("""SELECT count(*) FROM grid.feature_climate_500m f
                          JOIN public_data.climate_mesh_1km c ON c.mesh_1km = left(f.mesh_code, 8)
                         WHERE f.solar_annual_mj IS DISTINCT FROM c.solar_annual_mj::float8 OR f.temp_annual_c IS DISTINCT FROM c.temp_annual_c::float8
                            OR f.temp_aug_c IS DISTINCT FROM c.temp_aug_c::float8 OR f.temp_jan_c IS DISTINCT FROM c.temp_jan_c::float8
                            OR f.snow_max_cm IS DISTINCT FROM c.snow_max_cm::float8""")[0][0])
    _lu = q("""SELECT count(*) FILTER (WHERE n100 > 25), count(*) FILTER (WHERE n100 <> n_source_cells),
                      count(*) FILTER (WHERE abs(paddy + agri + forest + waste + building + road + rail + other + water + beach + sea + golf - n100) > 1e-9)
                 FROM grid.feature_landuse_500m""")[0]
    _lu_over, _lu_n, _lu_sum = (int(x) for x in _lu)
    _dw_over = int(q("SELECT count(*) FROM grid.feature_dwelling_500m WHERE n_source_cells > 4")[0][0])
    _rep = {r[0]: int(float(r[1])) for r in q("SELECT item, value FROM grid.feature_report WHERE item LIKE 'rows\\_%'")}
    _rep_ok = all(_rep.get("rows_" + _t.split("_")[1]) == _rows[_t] for _t in _expect)
    check(_C36,
          not _bad_pair and _undef <= UNDEFINED_ZERO_WEIGHT_BOUND and _cen_ok and _clim_bad == 0
          and _lu_over == 0 and _lu_n == 0 and _lu_sum == 0 and _dw_over == 0 and _rep_ok,
          f"rows {_rows}; wrong pair {_bad_pair or 'none'}; undefined weighted means {_undef} (bound {UNDEFINED_ZERO_WEIGHT_BOUND}); "
          f"census population {_cp:,.0f} vs 1 km {_sp:,.0f}, households {_ch:,.0f} vs {_sh:,.0f}; climate values differing from the parent {_clim_bad}; "
          f"land use: cells over 25 {_lu_over}, n100 differing from the source-cell count {_lu_n}, classes not summing to n100 {_lu_sum}; "
          f"dwelling cells over 4 source cells {_dw_over}; loader report equals the tables {_rep_ok}")
elif _m032:
    check(_C36, True, "migrate_032 is applied but the loader has not run (grid.feature_report has no 'loaded' row): PENDING")
else:
    check(_C36, True, "migrate_032 is not applied yet: PENDING, this contract bites from the window")

# C37 The factorised PV store (migrate_033, IWA-154 step b1, decision 0013): both share bases sum to 1 in every area,
#     the view reproduces the owner's series where it is sampled, every row carries the uniform-shape caveat, and
#     the marked objects are not readable by the estimating role. The comparison numbers (distance, correlation, the
#     stations on one side only) are REPORTED, never bounded: they are the finding. PENDING until 033 is applied.
_m033 = q("SELECT count(*) FROM metadata.schema_migrations WHERE version = '033'")[0][0] == "1"
_C37 = "C37 the factorised PV store: shares sum to 1 per area, the view reproduces the owner's series, the caveat is in every row"
if _m033:
    _sums = q("SELECT utility, round(sum(w_pv1)::numeric, 9), round(sum(w_grid)::numeric, 9) FROM grid.pv_station_weight GROUP BY 1 ORDER BY 1")
    _one = ("1.000000000", "")                       # an area with no station on a basis has no sum on it
    _sum_bad = [r[0] for r in _sums if r[1] not in _one or r[2] not in _one]
    _caveat_bad = q("""SELECT count(*) FROM grid.pv_station_weight
                        WHERE shape_assumption IS DISTINCT FROM 'area_uniform' OR coalesce(basis_source, '') = '' OR coalesce(provenance, '') = ''""")[0][0]
    _view_caveat_bad = q("""SELECT count(*) FROM grid.v_pv_generation_station
                             WHERE ts = (SELECT min(ts) FROM lab_data.pv1_totalgen_regional)
                               AND (shape_assumption IS DISTINCT FROM 'area_uniform' OR coalesce(basis_source, '') = '' OR coalesce(provenance, '') = '')""")[0][0]
    # the view at three hours per area (the first, the last and the peak of the owner's series) against the series itself
    _gap = q("""WITH pick AS (
                  SELECT utility, unnest(ARRAY[min(ts), max(ts), (array_agg(ts ORDER BY totalgen_lowhi_mw DESC, ts))[1]]) AS ts
                    FROM lab_data.pv1_totalgen_regional GROUP BY utility)
                SELECT coalesce(max(abs(s.totalgen_lowhi_mw - v.m)), 1e9), count(*)
                  FROM pick p JOIN lab_data.pv1_totalgen_regional s USING (utility, ts)
                  JOIN LATERAL (SELECT sum(mw) AS m FROM grid.v_pv_generation_station w
                                 WHERE w.utility = p.utility AND w.ts = p.ts AND w.weight_basis = 'pv1') v ON true""")[0]
    _gap_max, _gap_n = float(_gap[0]), int(_gap[1])
    _stored_gap = q("SELECT value FROM grid.pv_weight_report WHERE utility = 'ALL' AND item = 'max_gap_mw_pv1'")
    _stored_ok = bool(_stored_gap) and float(_stored_gap[0][0]) <= 1e-6
    # Decision 0003 and check_role_grants: the estimation role reads the whole grid and lab_data schemas, so the owner's
    # output is readable by that role today. The fence is C17's (code). A role-level one is the project lead's grant
    # decision (D17(b)); here the role-readable objects are REPORTED, never failed.
    _est_reads = q("""SELECT count(*) FROM unnest(ARRAY['grid.pv_station_weight', 'grid.pv_weight_report', 'grid.v_pv_generation_station',
                                                          'lab_data.pv1_totalgen_regional', 'lab_data.pv1_k_monthly', 'lab_data.pv1_haihen_capacity', 'lab_data.pv1_accuracy', 'lab_data.pv_estimation_run']) t
                       WHERE has_table_privilege('pgdt_estimation', t, 'SELECT')""")[0][0]
    _cmp = q("""SELECT utility || ' both ' || max(CASE WHEN item = 'n_both' THEN value END)::bigint
                       || ' grid-only ' || max(CASE WHEN item = 'n_grid_only' THEN value END)::bigint
                       || ' pv1-only ' || max(CASE WHEN item = 'n_pv1_only' THEN value END)::bigint
                       || ' TV ' || coalesce(round(max(CASE WHEN item = 'tv_distance' THEN value END)::numeric, 3)::text, 'n/a')
                  FROM grid.pv_weight_report WHERE utility <> 'ALL' GROUP BY utility ORDER BY utility""")
    check(_C37,
          bool(_sums) and not _sum_bad and _caveat_bad == "0" and _view_caveat_bad == "0" and _gap_n > 0 and _gap_max <= 1e-6
          and _stored_ok,
          f"areas {len(_sums)}; areas whose shares do not sum to 1 {_sum_bad or 'none'}; weight rows without the caveat {_caveat_bad}; "
          f"view rows without it (first hour) {_view_caveat_bad}; view vs the owner's series at {_gap_n} sampled area-hours, largest gap {_gap_max:.2e} MW; "
          f"stored all-hours gap ok {_stored_ok}; of the 8 marked objects, readable by pgdt_estimation (reported, D17(b)) {_est_reads}; "
          f"comparison (reported, not bounded): {'; '.join(r[0] for r in _cmp)}")
else:
    check(_C37, True, "migrate_033 is not applied yet: PENDING, this contract bites from the window")

# C42 Every 1 km mesh goes to a station of its own utility area connected to it through the land grid, or is recorded as unallocated (Zetrach-Solution/power-grid-dt-history#1240, 2026-11-10)
#   The builders gave each mesh to its nearest register station nationally, so the Daito islands (Okinawa's area, no register station) sat on Kyushu's Kikai,
#   about 300 km away, and the engine summed their households into Kikai's covariates. The rule and its check are dt/foundation/area_allocation.py; the
#   Validator's ruling of 2026-11-10 (Addenda 5 and 6) fixes the invariants. This contract reads the final tables, after every repair step, so no step
#   can put a crossing back. Its self-test plants nine faults (six in the tables, three in the PENDING state) and must see each fail. Two limits it states every run: inside a split prefecture the
#   border is the project's own (nearest station), with no public line to check it against; and connectivity is a statement about the 1 km grid.
#   Until the real rebuild writes canonical.mesh_allocation_unallocated (a release decision), it reports PENDING with today's crossings counted.
#   PENDING ends by a machine check (area_allocation.pending_problems): it fails if that rebuild is logged without the table, if the table
#   cannot be read, or if an estimate-* release tag whose tree carries C42 exists while it is PENDING; grid-* and data-platform-* tags carrying
#   it while PENDING are named in the line, not failed (PENDING_ENDS says why).
_C42 = "C42 every mesh is allocated within its own utility area and within reach, or recorded as unallocated"
from dt.foundation import area_allocation as _aa

_c42_st_ok, _c42_st = _aa.self_test()
try:
    _c42_served, _c42_status = _aa.served_label()
    _c42_label = f"{_aa.LABEL_STATEMENT} (status {_c42_status})"
except ValueError as _e:
    _c42_served, _c42_label = None, f"★the served-prefecture label is not the pinned one: {_e}"
if not _c42_st_ok or _c42_served is None:
    check(_C42, False, ("★the self-test does not bite: " + "; ".join(l for l in _c42_st if "FAILED" in l)) if not _c42_st_ok else _c42_label)
else:
    import pandas as _pd
    def _c42_frame(sql, cols):
        return _pd.DataFrame(q(sql), columns=cols)
    _c42_meshes = _c42_frame("""SELECT g.mesh_1km, coalesce(p.pref, '') FROM canonical.mesh_grid g
      LEFT JOIN (SELECT DISTINCT ON (mesh_1km) mesh_1km, left(municipality_code, 2) AS pref
                   FROM (SELECT left(mesh_code, 8) AS mesh_1km, municipality_code, sum(overlap_area_m2) AS a
                           FROM grid.crosswalk_municipality GROUP BY 1, 2) s
                  ORDER BY mesh_1km, a DESC, municipality_code) p ON p.mesh_1km = g.mesh_1km""", ["mesh_code", "pref"])
    _c42_meshes["pref"] = _c42_meshes.pref.replace("", None)
    _c42_stations = _c42_frame("""SELECT utility, station_id, ST_Y(geom), ST_X(geom) FROM lab_data.substation_master
      WHERE node_type = 'haihen' AND geom IS NOT NULL""", ["utility", "station_id", "lat", "lon"]).astype({"lat": float, "lon": float})
    _c42_alloc = _c42_frame("SELECT mesh_code, utility, station_id FROM canonical.mesh_substation_allocation", ["mesh_code", "utility", "station_id"])
    _c42_comp = _aa.components(_c42_meshes.mesh_code)
    _c42_n = sum(1 for l in _c42_st if "bites" in l)
    _c42_tags, _c42_named = [], []
    for _fam, _how in _aa.RELEASE_FAMILIES.items():
        for _t in subprocess.run(["git", "-C", str(_root), "tag", "-l", _fam], capture_output=True, text=True).stdout.split():
            _src = subprocess.run(["git", "-C", str(_root), "show", f"{_t}:governance/check_contracts.py"], capture_output=True, text=True, encoding="utf-8", errors="replace")
            if _src.returncode == 0 and "# C42 " in _src.stdout:
                (_c42_tags if _how == "fail" else _c42_named).append(_t)
    _c42_logged = q("""SELECT count(*) FROM canonical.correction_log WHERE actor = 'build_mesh_allocation_v2.py'
      AND target = 'canonical.mesh_substation_allocation' AND action LIKE 'rebuilt within utility areas%'""")[0][0] != "0"
    _c42_limits = "inside a split prefecture the border is the project's own, with no public line to check it against; connectivity is a statement about the 1 km grid"
    _c42_exists = q("SELECT to_regclass('canonical.mesh_allocation_unallocated') IS NOT NULL")[0][0] == "t"
    _c42_un = None
    if _c42_exists:
        try:
            _c42_un = _c42_frame("SELECT mesh_code, reason, households, employees FROM canonical.mesh_allocation_unallocated",
                                 ["mesh_code", "reason", "households", "employees"]).astype({"households": float, "employees": float})
        except Exception:
            _c42_un = None
    _c42_pend = _aa.pending_problems(_c42_exists, _c42_logged, _c42_tags, residual_readable=_c42_un is not None)
    if _c42_pend:
        check(_C42, False, "★" + "; ".join(_c42_pend))
    elif _c42_exists:
        _c42_census = _c42_frame("""SELECT g.mesh_1km, coalesce(c.households, 0), coalesce(e.emp_total, 0) FROM canonical.mesh_grid g
          LEFT JOIN public_data.census_mesh_1km c ON c.mesh_1km = g.mesh_1km
          LEFT JOIN public_data.econ_census_mesh_1km e ON e.mesh_1km = g.mesh_1km""", ["mesh_code", "households", "employees"]).astype({"households": "int64", "employees": "int64"})
        _c42_bad = _aa.check(_c42_alloc, _c42_un, _c42_meshes, _c42_stations, _c42_served, comp=_c42_comp, census=_c42_census)
        # Inside a split prefecture any utility of its set may take a mesh, so the area test is blind there (Addendum 8): the share is measured, not typed.
        _c42_split = _c42_meshes.pref.map(lambda p: isinstance(p, str) and len(_c42_served.get(p, ())) > 1)
        _c42_split_hh = _c42_census.set_index("mesh_code").households.reindex(_c42_meshes.mesh_code[_c42_split]).fillna(0).sum()
        check(_C42, not _c42_bad,
              ("★" + "; ".join(_c42_bad)) if _c42_bad else
              f"{len(_c42_alloc)} allocated, {len(_c42_un)} unallocated, every mesh of the grid once; census identities exact; self-test bites ({_c42_n} faults); "
              f"{_c42_label}; the area test is blind in the split prefectures: {int(_c42_split.sum())} meshes, {_c42_split_hh / _c42_census.households.sum():.1%} "
              f"of households; {_c42_limits}")
    else:
        _c42_now = _aa.check(_c42_alloc, _c42_alloc.iloc[:0].assign(reason=[]), _c42_meshes, _c42_stations, _c42_served, comp=_c42_comp)
        check(_C42, True, f"PENDING (counted with the passes until the runner has a PENDING line): {_aa.PENDING_ENDS}; "
              f"{_aa.pending_named(_c42_named)}; today's table: {'; '.join(_c42_now) or 'no fault'}; self-test bites ({_c42_n} faults); {_c42_label}")

# C43 Every table in the warehouse and publish schemas is declared in dbt, as a source or a model (decision 0049, rule 3: the declared-table contract, 2026-11-26)
#   A table that is not declared, and is not on the baseline list (governance/undeclared_tables_baseline.txt), fails. The baseline list may shrink and never grow:
#   a line its first committed version did not hold fails, and so does a listed table that is now declared or gone. The catalogue is the warehouse database's, read
#   here through q() (read-only, as every database contract reads), with the publish schema from db/pub/grants.yml; the declarations are dbt's sources and models
#   from a fresh `dbt parse` (dbt/.venv). What is out of scope, and why, is governance/declared_tables.py. Its self-test plants each fault and must see it fail first.
_C43 = "C43 every table in the lab and publish schemas is declared in dbt, or is on the baseline list, which only shrinks"
import declared_tables as _dtb
import yaml as _c43_yaml

_c43_root = _pl.Path(__file__).resolve().parent.parent
_c43_st_ok, _c43_st = _dtb.self_test()
_c43_err = None
try:
    _c43_manifest = _dtb.parse_manifest(_c43_root)
except _dtb.ManifestError as _c43_exc:
    _c43_manifest, _c43_err = None, str(_c43_exc)
if not _c43_st_ok:
    check(_C43, False, "★the self-test does not bite: " + "; ".join(l.strip() for l in _c43_st if "FAILED" in l))
elif _c43_manifest is None:
    check(_C43, False, f"★dbt's declarations could not be read: {_c43_err}")
else:
    _c43_lab, _c43_left, _c43_hidden = _dtb.lab_catalogue(q(_dtb.CATALOGUE_SQL, _dtb.CATALOGUE_PARAMS))
    _c43_pub = _dtb.publish_catalogue(_c43_yaml.safe_load(_dtb.PUB_GRANTS.read_text(encoding="utf-8")))
    _c43_dec = _dtb.declared(_c43_manifest)
    _c43_asof, _c43_base, _c43_bad = _dtb.read_baseline(_dtb.BASELINE.read_text(encoding="utf-8"))
    try:
        _c43_first_text = _dtb.first_version(_dtb.BASELINE, _c43_root)
        _c43_first = None if _c43_first_text is None else _dtb.read_baseline(_c43_first_text)[1]
    except RuntimeError as _c43_exc:
        _c43_first, _c43_bad = {}, _c43_bad + [f"the baseline list's first version could not be read, so its growth cannot be judged: {_c43_exc}"]
    # On the development copy (the database job's server, told by the mark check.sql sets on it and nowhere else), a baseline line of a schema the copy withholds
    # and lacks cannot be judged gone: those lines are set aside and named below. Any other server, the warehouse among them, is judged as before (declared_tables).
    _c43_setting, _c43_value = _dtb.copy_setting()
    _c43_copy = q(_dtb.COPY_SQL, (_c43_setting,))[0][0] == _c43_value
    _c43_absent = []
    if _c43_copy:
        _c43_withheld = list(_dtb.withheld_schemas())
        _c43_absent = sorted(set(_c43_withheld) - {r[0] for r in q(_dtb.PRESENT_SQL, (_c43_withheld,))})
    _c43_unheld = _dtb.unheld(_c43_base, _c43_absent, _c43_copy)
    _c43_v = _dtb.judge(_c43_lab | _c43_pub, _c43_dec, _c43_base, _c43_first, _dtb.roles(), _c43_unheld)
    if not _c43_lab or not _c43_pub or not _c43_dec:
        _c43_bad.append(f"a set is empty (lab {len(_c43_lab)}, publish {len(_c43_pub)}, declared {len(_c43_dec)}): the comparison would look at nothing")
    _c43_by = {}
    for _c43_r in _c43_base:
        _c43_by[_c43_r.rsplit(".", 1)[0]] = _c43_by.get(_c43_r.rsplit(".", 1)[0], 0) + 1
    _c43_fail = ["{} ({}): {}{}".format(k, len(v), ", ".join(v[:5]), " ..." if len(v) > 5 else "") for k, v in _c43_v.items()] + _c43_bad
    _c43_listed = ", ".join(f"{k} {v}" for k, v in sorted(_c43_by.items()))
    _c43_out = "; ".join("{} {}".format(v, k.split(":")[0]) for k, v in sorted(_c43_left.items())) or "nothing else"
    _c43_growth = "growth judged against its first commit" if _c43_first is not None else "not committed yet: the working copy is the first version"
    check(_C43, not _c43_fail,
          ("★" + "; ".join(_c43_fail)) if _c43_fail else
          f"{len(_c43_lab)} lab relations ({len(_c43_hidden)} hidden from this role by information_schema, read from pg_class) and {len(_c43_pub)} of the publish schema; "
          f"{len(_c43_dec)} declared by dbt; baseline of {_c43_asof}, {len(_c43_base)} undeclared and listed ({_c43_listed}); {_c43_growth}; "
          f"left out: the schemas {', '.join(sorted(_dtb.OUT_OF_SCOPE_SCHEMAS))} and pg_*, then {_c43_out}; self-test bites ({len(_c43_st) - 1} faults)"
          + (f"; not judged gone here: {len(_c43_unheld)} listed lines of {', '.join(_c43_absent)}, which this server, the development copy, "
             f"withholds; judged on the warehouse" if _c43_unheld else ""))

# C44 One canonical mechanism per registered concern (the concern registry, `concerns` in docs/architecture/model.yaml; the architecture review of 2026-11-26)
#   For each concern with a signature (a backup is a call of pg_dump, a scheduled task is a registration, an alert is a Slack, mail or Healthchecks
#   ping, a stack is a compose file, a lock is a lock file, a record is a numbered decision file), a tracked file outside the concern's canonical
#   mechanism and allow-list that implements it fails. Known second mechanisms are on the allow-list with their issue, and the list only shrinks:
#   an entry the concern's first committed version did not hold needs a decision record, and a new second mechanism always fails. What each
#   signature reads, and what is out of scope, is governance/concern_registry.py. No database; its self-test plants each kind and must see it first.
_C44 = "C44 each registered concern has one canonical mechanism: no file outside its allow-list implements it, and the list only shrinks"
import concern_registry as _crg

_c44_st_ok, _c44_st = _crg.self_test()
if not _c44_st_ok:
    check(_C44, False, "★the self-test does not bite: " + "; ".join(l.strip() for l in _c44_st if "FAILED" in l))
else:
    try:
        _c44_bad, _c44_sum = _crg.scan(_pl.Path(__file__).resolve().parent.parent)
    except RuntimeError as _c44_exc:
        _c44_bad, _c44_sum = [f"the registry's first version could not be read, so its growth cannot be judged: {_c44_exc}"], None
    check(_C44, not _c44_bad,
          ("★" + "; ".join(_c44_bad[:4]) + (f" (and {len(_c44_bad) - 4} more)" if len(_c44_bad) > 4 else "")) if _c44_bad else
          f"{_c44_sum['concerns']} concerns: {_c44_sum['scanned']} scanned in {_c44_sum['files']} files, {_c44_sum['delegated']} held by another contract, "
          f"{_c44_sum['manual']} manual; {_c44_sum['second_in_tree']} known second mechanisms in the tree and {_c44_sum['second_elsewhere']} elsewhere; "
          + (f"growth judged against {_c44_sum['first']}" if _c44_sum["first"] else "not committed yet: the working copy is the first version")
          + f"; self-test bites ({sum(1 for l in _c44_st if ' is found' in l)} faults)")

# C45 The dependencies' licences (to-do row B5; the code is under PolyForm Shield 1.0.0, LICENSE, decision 0057): every package of requirements_lock.txt, every
#   platform's pins included, of dbt/uv.lock and of web/package-lock.json declares a permissive or weak-copyleft licence, or governance/licence_exceptions.txt holds a
#   reviewed line for it that names the licence it declares now. A Python pin that is not installed here is judged from governance/licence_declarations.txt, which
#   must equal the metadata wherever the pin is installed. A stale line fails too, and a pin not installed as locked fails closed. No database.
#   governance/licence_check.py holds the rules; its self-test plants each fault and must find it first. It retires for GitHub's dependency review.
_C45 = "C45 every locked dependency's licence is permissive, or a reviewed exception names it; the exceptions only shrink with the lock"
import licence_check as _lic

_c45_st_ok, _c45_st = _lic.self_test()
if not _c45_st_ok:
    check(_C45, False, "★the self-test does not bite: " + "; ".join(ln.strip() for ln in _c45_st if "FAILED" in ln))
else:
    _c45_bad, _c45_sum, _c45_exc = _lic.scan()
    check(_C45, not _c45_bad,
          ("★" + "; ".join(_c45_bad[:4]) + (f" (and {len(_c45_bad) - 4} more)" if len(_c45_bad) > 4 else "")) if _c45_bad else
          "; ".join(_c45_sum) + f"; {len(_c45_exc)} reviewed exceptions; self-test bites ({sum(1 for ln in _c45_st if ' is found' in ln)} faults)")

# C27 ★What the repository says about itself matches the real count (2026-08-05)
#   Why: README and CLAUDE.md still said "25 contracts" when there were 29. key_numbers.json guards the published figures (C15), but
#   nobody guarded the numbers the repository states about itself. Only the running checker knows the count, so it compares here.
#   This must be **the last check()** (it compares the total, itself included).
_n_now = len(PASSES) + len(FAILS) + 1   # +1 = this check itself
_doc_counts = []
for _f, _pat in ((_root/"README.md", r"\|\s*contracts\s*\|\s*(\d+)\s*\|"),
                 (_root/"CLAUDE.md", r"(\d+)\s+contracts|contracts[^\d]{0,20}(\d+)\s+of them|`,\s*(\d+)\s+of them")):
    _txt = _f.read_text(encoding="utf-8", errors="replace")
    for _m in re.finditer(_pat, _txt):
        _v = next(g for g in _m.groups() if g)
        _doc_counts.append((_f.name, int(_v)))
_stale = [(f, v) for f, v in _doc_counts if v != _n_now]
check("C27 the repository's own contract count matches the runner (README, CLAUDE.md)",
      bool(_doc_counts) and not _stale,
      f"★mismatch {_stale}; the runner has {_n_now}" if _stale
      else ("★no contract count found in the documents" if not _doc_counts
            else f"all {len(_doc_counts)} mentions say {_n_now}"))
# end of contracts: the closing code below (timings, summary, exit status) is in no section, so no cut can blank it (contract_scope.END_MARKER)
_total = sum(s for _, s in TIMES)
print(f"\ntimings: {_total:.0f} s in {len(TIMES)} contracts; slowest: " + "; ".join(f"{n.split()[0]} {s:.0f} s" for n, s in sorted(TIMES, key=lambda x: -x[1])[:6]))
_tp = __import__("os").environ.get("PGDT_CONTRACT_TIMINGS")
if _tp:
    import json as _json
    _pl.Path(_tp).write_text(_json.dumps({"total_s": round(_total, 1), "contracts": [{"name": n, "seconds": s} for n, s in TIMES]}, ensure_ascii=False, indent=1), encoding="utf-8")
if "_SC_REC" in globals():                       # a full run watched by the state-contract cache (see the launcher above)
    import state_cache as _sc
    _w, _why = _SC_REC.finish(_SC_CACHE[0], _SC_CACHE[1], _SC_CACHE[2], _sc.failed_state_ids(FAILS, _cs0.STATE_CONTRACTS),   # noqa: F821  (injected by the launcher's exec)
                              fp_after=_sc.fingerprint(_sc.docker_query(_SC_CACHE[2], _dbc.user())))  # noqa: F821
    print(f"state contracts: {'pass recorded for reuse' if _w else 'pass not recorded: ' + str(_why)}", flush=True)
_skipped = sum(1 for n in PASSES if "skipped by the fast tier" in str(n))
print(f"\npassed {len(PASSES)} / failed {len(FAILS)}" + (f"   (of the passes, {_skipped} skipped by the fast tier: not run)" if _skipped else ""))
if FAILS:
    print("★contracts broken:")
    for n, d in FAILS: print(f"   - {n}: {d}")
    sys.exit(1)
print("every contract holds")
