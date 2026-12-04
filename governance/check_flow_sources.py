#!/usr/bin/env python3
"""Check the raw measured-flow sources against their one declaration.

data/flow_sources.yaml declares which files each utility publishes for each fiscal year, under
the publisher's own names. This checks the two other records against it, and edits neither:

  data/MANIFEST.yaml        what is on disk (path, size, sha256)
  data/flow_retrievals.csv  the append-only log of fetch events
  --db: metadata.source_catalog and public_data.flow_measured, what was loaded (read-only)

Without that declaration, "we ingested half of what the utility publishes" is invisible: a
loader that globs whatever is in a directory cannot tell a missing file from a file that was
never meant to be there (CHUBU's backbone was never ingested for that reason).

  python governance/check_flow_sources.py            declaration, disk manifest, retrieval log
  python governance/check_flow_sources.py --db       also the database (needs DT_DB_CONTAINER or DT_DSN)
  python governance/check_flow_sources.py --self-test

The self-test plants each fault the check exists to catch and requires the check to name it, and
requires the clean case to pass: a check that passes by examining nothing is the failure
CLAUDE.md warns of.
"""
import argparse
import csv
import pathlib
import re
import sys

import yaml

sys.stdout.reconfigure(encoding="utf-8")

ROOT = pathlib.Path(__file__).resolve().parents[1]
DECLARED = ROOT / "data" / "flow_sources.yaml"
MANIFEST = ROOT / "data" / "MANIFEST.yaml"
LEDGER = ROOT / "data" / "flow_retrievals.csv"
LEDGER_COLUMNS = ["utility", "fiscal_year", "filename", "url", "sha256", "size_bytes",
                  "retrieved_at", "last_modified", "etag", "method"]
_SHA = re.compile(r"^[0-9a-f]{64}$")
_TS = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}")
_REQUIRED = ("utility", "fiscal_year", "publisher", "official_page", "download_base",
             "raw_dir", "fetch_dir", "naming", "files")
_HOUR = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$")
LEGACY_YEAR = 2024     # dt.ingest.flow_declaration.LEGACY_YEAR: no other year's load writes into it (the Lead, 2026-10-30)


def accepted(entry):
    """A Validator ruling counts only when it begins "accepted" (as dt.ingest.flow_declaration.accepted)."""
    return str(entry.get("validator_ruling") or "").strip().lower().startswith("accepted")


def other_year_entry_problems(s):
    """The declaration side of `rows_from_other_years`: rows of another year's files that a held leaf already holds
    (a FY2024 file's last hour, stamped 24:00 and kept as the next year's first; a publisher's mislabelled year, which
    migrate_004's precedent leaves as written in the raw layer). Allowed on a held block, and on a block whose hold a
    pull request lifted (`load_authority`): the rows stay in the leaf when the year's own files load beside them
    (KYUSHU FY2023, the Lead's GO of 2026-11-01). Each entry names the other year, its files, an hour range inside this
    leaf's fiscal year, the exact row count, its evidence and an accepted Validator ruling."""
    out, tag = [], f"{s.get('utility')} FY{s.get('fiscal_year')}"
    entries = s.get("rows_from_other_years")
    if entries is None:
        return out
    if not s.get("hold") and not s.get("load_authority"):
        return [f"{tag}: rows_from_other_years is declared on a year that is not held and names no load authority"]
    fy, seen = s.get("fiscal_year"), set()
    for i, e in enumerate(entries if isinstance(entries, list) else [None]):
        label = f"{tag}: rows_from_other_years[{i}]"
        if not isinstance(e, dict):
            out.append(f"{label} is not an entry")
            continue
        if not isinstance(e.get("from_fiscal_year"), int) or e.get("from_fiscal_year") == fy:
            out.append(f"{label}: from_fiscal_year must be another fiscal year")
        files = e.get("files")
        if not files or not isinstance(files, list) or not all(isinstance(f, str) and f for f in files):
            out.append(f"{label}: files must list the other year's file names")
        else:
            out += [f"{label}: {f!r} is claimed by two entries" for f in files if f in seen]
            seen.update(files)
        lo, hi = str(e.get("ts_from", "")), str(e.get("ts_to", ""))
        if not (_HOUR.match(lo) and _HOUR.match(hi) and lo <= hi):
            out.append(f"{label}: ts_from and ts_to must be 'YYYY-MM-DD HH:MM' hours, in order")
        elif isinstance(fy, int) and not (f"{fy}-04-01 00:00" <= lo and hi < f"{fy + 1}-04-01 00:00"):
            out.append(f"{label}: {lo} to {hi} lies outside FY{fy}, the leaf these rows sit in")
        if not isinstance(e.get("rows"), int) or isinstance(e.get("rows"), bool) or e["rows"] <= 0:
            out.append(f"{label}: rows must be the exact positive row count")
        if not str(e.get("evidence") or "").strip():
            out.append(f"{label}: gives no evidence")
        if not accepted(e):
            out.append(f"{label}: not accepted by the Validator (a ruling must begin 'accepted')")
    return out


def held_leaf_problems(tag, s, per_file):
    """A held leaf holds nothing undeclared, and every declared entry matches exactly: its files' rows add up to
    `rows`, all within ts_from..ts_to, and every declared file has rows there. `per_file`: {source_file:
    (first ts, last ts, rows)}, the hours as 'YYYY-MM-DD HH:MM' in Japan time (ts is timestamptz, so the query names the
    zone instead of trusting the session's), from the database."""
    out, entries = [], s.get("rows_from_other_years") or []
    claimed = {f for e in entries for f in (e.get("files") or [])}
    undeclared = sorted(f for f in per_file if f not in claimed)
    if undeclared:
        more = f" and {len(undeclared) - 5} more" if len(undeclared) > 5 else ""
        out.append(f"{tag}: held from load ({s['hold']}) but loaded: {undeclared[:5]}{more}")
    return out + other_year_rows_problems(tag, s, per_file)


def other_year_rows_problems(tag, s, per_file):
    """Each `rows_from_other_years` entry against the leaf: its files' rows add up to `rows`, all within ts_from..ts_to,
    and every declared file has rows there. `per_file` as in held_leaf_problems."""
    out = []
    for e in s.get("rows_from_other_years") or []:
        files = e.get("files") or []
        got = {f: per_file[f] for f in files if f in per_file}
        label = f"{tag}: rows from FY{e.get('from_fiscal_year')}"
        n = sum(v[2] for v in got.values())
        if n != e.get("rows"):
            out.append(f"{label}: declared {e.get('rows')} rows, the leaf holds {n}")
        absent = sorted(set(files) - set(got))
        if absent:
            out.append(f"{label}: declared files hold no rows in this leaf: {absent[:5]}")
        lo, hi = str(e.get("ts_from", "")), str(e.get("ts_to", ""))
        outside = sorted(f for f, (first, last, _) in got.items() if first < lo or last > hi)
        if outside:
            out.append(f"{label}: rows outside the declared {lo} to {hi}: {outside[:5]}")
        if not accepted(e):
            out.append(f"{label}: not accepted by the Validator")
    return out


def load_declared(path=DECLARED):
    return yaml.safe_load(pathlib.Path(path).read_text(encoding="utf-8"))


def load_manifest_files(path=MANIFEST):
    """{relative path: (size, sha256)} from data/MANIFEST.yaml."""
    d = yaml.safe_load(pathlib.Path(path).read_text(encoding="utf-8"))
    return {k: (v[0], v[1]) for k, v in (d.get("files") or {}).items()}


def load_ledger(path=LEDGER):
    p = pathlib.Path(path)
    if not p.exists():
        return []
    with open(p, encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def declared_files(declared):
    """Every (source, file entry) pair."""
    return [(s, f) for s in declared.get("sources", []) for f in s.get("files", [])]


def declared_paths(sources):
    """{raw_dir: every path under data/ the sources sharing that raw_dir account for}: held copies, exclusions, and
    the verbatim copies in fetch_dir. Several years may share one raw_dir (a publisher archive spanning years), so a
    file one year declares is not undeclared for another."""
    out = {}
    for s in sources:
        acc = out.setdefault(s.get("raw_dir", ""), set())
        for f in s.get("files", []):
            acc.add(f"{s.get('fetch_dir', '')}/{f.get('filename', '')}")
            if f.get("held_as"):
                acc.add(f["held_as"])
        acc.update(e.get("held_as") for e in s.get("excluded", []))
    return out


def problems(declared, manifest, ledger):
    """What disagrees with the declaration. Each entry is a sentence naming the fault."""
    out = []
    seen_names, seen_held = set(), set()
    sources = declared.get("sources") or []
    if not sources:
        return ["the declaration lists no sources (a check that examines nothing)"]
    accounted = declared_paths(sources)
    if manifest is not None:
        # nothing directly under a raw_dir may be undeclared: neither a source's file nor an exclusion
        for raw_dir, acc in sorted(accounted.items()):
            for path in manifest:
                if path.startswith(raw_dir + "/") and "/" not in path[len(raw_dir) + 1:] and path not in acc:
                    out.append(f"{raw_dir}: {path!r} is on disk (manifest) but neither declared nor excluded")
    for s in sources:
        tag = f"{s.get('utility')} FY{s.get('fiscal_year')}"
        for k in _REQUIRED:
            if k not in s:
                out.append(f"{tag}: missing field {k!r}")
        if not isinstance(s.get("fiscal_year"), int):
            out.append(f"{tag}: fiscal_year must be an integer")
        try:
            naming = re.compile(s.get("naming", ""))
        except re.error as e:
            out.append(f"{tag}: naming is not a valid pattern ({e})")
            naming = None
        if "hold" in s and not str(s.get("hold") or "").strip():
            out.append(f"{tag}: hold gives no reason")
        out += other_year_entry_problems(s)
        for f in s.get("files", []):
            fn, held = f.get("filename", ""), f.get("held_as")
            if naming is not None and not naming.fullmatch(fn):
                out.append(f"{tag}: {fn!r} does not match the publisher's declared naming scheme")
            if (s.get("utility"), s.get("fiscal_year"), fn) in seen_names:
                out.append(f"{tag}: {fn!r} is declared twice")
            seen_names.add((s.get("utility"), s.get("fiscal_year"), fn))
            if held:
                if held in seen_held:
                    out.append(f"{tag}: held copy {held!r} is declared for two files")
                seen_held.add(held)
                if manifest is not None and held not in manifest:
                    out.append(f"{tag}: held copy {held!r} of {fn!r} is not in data/MANIFEST.yaml")
            elif manifest is not None and f"{s.get('fetch_dir')}/{fn}" not in manifest:
                # with no held copy, the verbatim copy in fetch_dir is the only one; a declaration of a file we do not hold
                # claims what is not there
                out.append(f"{tag}: {fn!r} has no held copy and its verbatim copy {s.get('fetch_dir')}/{fn} is not in "
                           "data/MANIFEST.yaml")
        for e in s.get("excluded", []):
            if not e.get("reason"):
                out.append(f"{tag}: exclusion of {e.get('held_as')!r} gives no reason")
    # the retrieval log: every row about a declared file, with a real hash and time
    names = {(s["utility"], s["fiscal_year"], f["filename"]): s for s, f in declared_files(declared)}
    latest = {}
    for i, r in enumerate(ledger, start=1):
        key = (r.get("utility"), int(r["fiscal_year"]) if str(r.get("fiscal_year", "")).isdigit() else r.get("fiscal_year"),
               r.get("filename"))
        if key not in names:
            out.append(f"retrieval log row {i}: {r.get('filename')!r} is not a declared file")
            continue
        if not _SHA.match(r.get("sha256", "")):
            out.append(f"retrieval log row {i}: sha256 for {r.get('filename')!r} is not a full 64-hex digest")
        if not _TS.match(r.get("retrieved_at", "")):
            out.append(f"retrieval log row {i}: retrieved_at for {r.get('filename')!r} is missing or not ISO 8601")
        latest[key] = r
    # a file held only as fetched has its provenance in the log or nowhere
    for s, f in declared_files(declared):
        key = (s["utility"], s["fiscal_year"], f["filename"])
        if not f.get("held_as") and key not in latest:
            out.append(f"{s['utility']} FY{s['fiscal_year']}: {f['filename']!r} has no held copy and no retrieval in "
                       "data/flow_retrievals.csv")
    # the newest retrieval of a file must be the bytes on disk, when that file is on disk
    if manifest is not None:
        for key, r in latest.items():
            s = names[key]
            on_disk = manifest.get(f"{s['fetch_dir']}/{key[2]}")
            if on_disk is not None and on_disk[1] != r.get("sha256"):
                out.append(f"{key[2]}: the newest retrieval says {r.get('sha256', '')[:12]}... but data/MANIFEST.yaml "
                           f"has {on_disk[1][:12]}... on disk")
    return out


def revisions(ledger):
    """Publisher filenames retrieved more than once with different content: silent revisions."""
    by = {}
    for r in ledger:
        by.setdefault((r["utility"], r["fiscal_year"], r["filename"]), set()).add(r["sha256"])
    return {k: v for k, v in by.items() if len(v) > 1}


def db_problems(declared, run):
    """What the database says against the declaration (read-only). `run(sql)` returns rows."""
    out = []
    for s in declared.get("sources", []):
        u, fy = s["utility"], s["fiscal_year"]
        sid = f"tso_flow_{u.lower()}_fy{fy}"
        rows = run(f"SELECT official_url FROM metadata.source_catalog WHERE source_id = '{sid}'")
        if not rows:
            out.append(f"{u} FY{fy}: source_catalog has no row {sid!r}")
        elif rows[0][0] != s["official_page"]:
            out.append(f"{u} FY{fy}: source_catalog official_url {rows[0][0]!r} differs from the declared {s['official_page']!r}")
        per_file = {r[0]: (r[1], r[2], int(r[3])) for r in run(
            f"SELECT source_file, to_char(min(ts) AT TIME ZONE 'Asia/Tokyo', 'YYYY-MM-DD HH24:MI'), "
            f"to_char(max(ts) AT TIME ZONE 'Asia/Tokyo', 'YYYY-MM-DD HH24:MI'), "
            f"count(*) FROM public_data.flow_measured WHERE utility = '{u}' AND fiscal_year = {fy} "
            f"GROUP BY source_file ORDER BY source_file")}
        if s.get("hold"):
            # declared for collection and held from load: anything in the leaf is the fault, except the rows of another
            # year's files that the block declares exactly (rows_from_other_years)
            out += held_leaf_problems(f"{u} FY{fy}", s, per_file)
            continue
        held = {pathlib.PurePosixPath(f["held_as"]).name for f in s["files"] if f.get("held_as")}
        verbatim = {f["filename"] for f in s["files"]}
        # Besides the year's own files, a loaded leaf may hold two kinds of rows from another year's files:
        # - the rows its block declares exactly (rows_from_other_years), checked as on a held leaf;
        # - the previous year's last hour, which an hour-ending file dates at this year's first hour, 1 April 00:00, and
        #   flow_reload.spill_plan writes into this leaf (KYUSHU's backbone workbooks): files of the previous year's block,
        #   every row at that one hour. A file of that block with a row at any other hour stays an undeclared file.
        #   Never into FY2024: another year's load never changes it (the Lead, 2026-10-30), and its loader drops that hour
        #   (flow_reload.outside_the_year: KYUSHU FY2023's 186 rows), so a FY2023 file's row in the FY2024 leaf is a fault.
        claimed = {f for e in s.get("rows_from_other_years") or [] for f in (e.get("files") or [])}
        if claimed:
            out += other_year_rows_problems(f"{u} FY{fy}", s, {f: v for f, v in per_file.items() if f in claimed})
        prev = [x for x in declared.get("sources", []) if x["utility"] == u and x["fiscal_year"] == fy - 1]
        prev_names = {n for x in prev for f in x["files"]
                      for n in (f["filename"], pathlib.PurePosixPath(f.get("held_as") or f["filename"]).name)}
        first = f"{fy}-04-01 00:00"
        spill = {f for f, (lo, hi, _) in per_file.items()
                 if fy != LEGACY_YEAR and f in prev_names and f not in verbatim | held and lo == hi == first}
        loaded = set(per_file) - claimed - spill
        if not loaded:
            out.append(f"{u} FY{fy}: nothing is loaded")
            continue
        missing = sorted(verbatim - loaded) if loaded <= verbatim else sorted(held - loaded)
        extra = sorted(loaded - (verbatim if loaded <= verbatim else held))
        if missing:
            out.append(f"{u} FY{fy}: declared but not loaded: {missing}")
        if extra:
            out.append(f"{u} FY{fy}: loaded but not declared: {extra}")
    return out


def _good():
    d = {"sources": [{
        "utility": "X", "fiscal_year": 2024, "publisher": "p", "official_page": "http://e/p", "download_base": "http://e/d/",
        "raw_dir": "x/raw", "fetch_dir": "x/raw/fy2024", "naming": r"^jisseki_(line|tr)_2024_[0-9]{2}\.csv$",
        "files": [{"tier": "t", "kind": "line", "filename": "jisseki_line_2024_05.csv", "held_as": "x/raw/line.csv"},
                  {"tier": "t", "kind": "tr", "filename": "jisseki_tr_2024_05.csv", "held_as": "x/raw/tr.csv"}],
        "excluded": [{"held_as": "x/raw/capa.csv", "reason": "capacity"}]}]}
    m = {"x/raw/line.csv": (1, "a" * 64), "x/raw/tr.csv": (1, "b" * 64), "x/raw/capa.csv": (1, "c" * 64)}
    led = [{"utility": "X", "fiscal_year": "2024", "filename": "jisseki_line_2024_05.csv", "url": "u",
            "sha256": "d" * 64, "size_bytes": "1", "retrieved_at": "2026-10-06T11:28:00+09:00",
            "last_modified": "", "etag": "", "method": "m"}]
    return d, m, led


def self_test():
    import copy
    lines, ok = [], True

    def expect(label, d, m, led, needle):
        nonlocal ok
        got = problems(d, m, led)
        hit = any(needle in p for p in got) if needle else not got
        ok &= hit
        lines.append(f"  {'ok  ' if hit else 'FAIL'} {label}" + ("" if hit else f"  -- got {got}"))

    d, m, led = _good()
    expect("clean declaration, disk and log pass", d, m, led, None)
    d2 = copy.deepcopy(d); d2["sources"][0]["files"][0]["filename"] = "line_2024.csv"
    expect("a filename outside the publisher's scheme is named", d2, m, led, "naming scheme")
    m2 = {k: v for k, v in m.items() if k != "x/raw/tr.csv"}
    expect("a declared held copy missing from the disk manifest is named", d, m2, led, "not in data/MANIFEST.yaml")
    m3 = dict(m); m3["x/raw/stray.csv"] = (1, "e" * 64)
    expect("an undeclared file in raw_dir is named", d, m3, led, "neither declared nor excluded")
    m4 = dict(m); m4["x/raw/fy2024/jisseki_line_2024_05.csv"] = (1, "f" * 64)
    expect("newest retrieval disagreeing with the bytes on disk is named", d, m4, led, "on disk")
    led2 = [dict(led[0], filename="jisseki_other_2024_05.csv")]
    expect("a retrieval of an undeclared file is named", d, m, led2, "not a declared file")
    led3 = [dict(led[0], sha256="abc123")]
    expect("a 12-hex digest in the log is refused", d, m, led3, "64-hex")
    expect("an empty declaration is refused, not passed", {"sources": []}, m, led, "examines nothing")
    rv = revisions([dict(led[0]), dict(led[0], sha256="9" * 64)])
    hit = len(rv) == 1; ok &= hit
    lines.append(f"  {'ok  ' if hit else 'FAIL'} one name with two hashes is reported as a revision")
    row = lambda f, lo="2024-04-01 00:00", hi="2025-03-31 23:00", n="8760": [f, lo, hi, n]   # source_file, first, last, rows
    dbq = lambda sql: ([["http://e/p"]] if "source_catalog" in sql else [row("jisseki_line_2024_05.csv"), row("jisseki_tr_2024_05.csv")])
    hit = not db_problems(d, dbq); ok &= hit
    lines.append(f"  {'ok  ' if hit else 'FAIL'} database in step with the declaration passes")
    dbq2 = lambda sql: ([["http://elsewhere"]] if "source_catalog" in sql else [row("jisseki_line_2024_05.csv")])
    got = db_problems(d, dbq2)
    hit = any("official_url" in p for p in got) and any("not loaded" in p for p in got); ok &= hit
    lines.append(f"  {'ok  ' if hit else 'FAIL'} a stale catalog URL and a half-loaded year are both named")
    # two years held only as fetched, sharing one directory (a publisher archive that spans years), held from load
    y, ym, yl = _years()
    expect("two years sharing a fetched archive pass", y, ym, yl, None)
    ym2 = {k: v for k, v in ym.items() if not k.endswith("arc_b.zip")}
    expect("a file held only as fetched, absent from the disk manifest, is named", y, ym2, yl, "verbatim copy")
    yl2 = [r for r in yl if not (r["filename"] == "arc_b.zip" and r["fiscal_year"] == "2023")]
    expect("a file held only as fetched, with no retrieval, is named", y, ym, yl2, "no retrieval")
    ym3 = dict(ym); ym3["y/raw/fy2022-fy2023/stray.zip"] = (1, "e" * 64)
    expect("an undeclared file in a shared directory is named", y, ym3, yl, "neither declared nor excluded")
    y2 = copy.deepcopy(y); y2["sources"][0]["hold"] = " "
    expect("a hold with no reason is named", y2, ym, yl, "hold gives no reason")
    dbq3 = lambda sql: [["http://e/p"]] if "source_catalog" in sql else []
    hit = not db_problems(y, dbq3); ok &= hit
    lines.append(f"  {'ok  ' if hit else 'FAIL'} a year held from load with nothing loaded passes")
    dbq4 = lambda sql: [["http://e/p"]] if "source_catalog" in sql else [["arc_a.zip", "2022-05-01 00:00", "2022-05-01 03:00", "4"]]
    hit = any("held from load" in p for p in db_problems(y, dbq4)); ok &= hit
    lines.append(f"  {'ok  ' if hit else 'FAIL'} a year held from load with rows loaded is named")

    # a held leaf that already holds another year's rows, declared exactly (as a FY2024 file's last hour in FY2025)
    def leaf(rows):
        return lambda sql: ([["http://e/p"]] if "source_catalog" in sql
                            else [list(r) for r in rows] if "GROUP BY source_file" in sql and "fiscal_year = 2022" in sql else [])
    entry = {"from_fiscal_year": 2021, "files": ["old_a.csv", "old_b.csv"], "ts_from": "2022-04-01 00:00",
             "ts_to": "2022-04-01 00:00", "rows": 5, "evidence": "the 3/31 24:00 stamp, kept as 4/1 00:00",
             "validator_ruling": "accepted, 2026-10-30, the spill is kept"}
    yr = copy.deepcopy(y)
    yr["sources"][0]["rows_from_other_years"] = [entry]
    a, b = ("old_a.csv", "2022-04-01 00:00", "2022-04-01 00:00", "3"), ("old_b.csv", "2022-04-01 00:00", "2022-04-01 00:00", "2")

    def db_expect(label, decl, rows, needle):
        nonlocal ok
        got = db_problems(decl, leaf(rows))
        hit = any(needle in p for p in got) if needle else not got
        ok &= hit
        lines.append(f"  {'ok  ' if hit else 'FAIL'} {label}" + ("" if hit else f"  -- got {got}"))

    def changed(**kw):
        d2 = copy.deepcopy(yr)
        for k, v in kw.items():
            if v is None:
                d2["sources"][0]["rows_from_other_years"][0].pop(k, None)
            else:
                d2["sources"][0]["rows_from_other_years"][0][k] = v
        return d2

    expect("a declared entry of another year's rows passes the declaration check", yr, ym, yl, None)
    db_expect("a held leaf holding exactly its declared rows from another year passes", yr, [a, b], None)
    db_expect("one row more than declared is named", yr, [a, b[:3] + ("3",)], "declared 5 rows, the leaf holds 6")
    db_expect("one row fewer than declared is named", yr, [a, b[:3] + ("1",)], "declared 5 rows, the leaf holds 4")
    db_expect("a declared file's row at another hour is named", yr, [a, (b[0], b[1], "2022-04-01 01:00", b[3])],
              "rows outside the declared")
    db_expect("an undeclared file beside the declared rows is named", yr,
              [a, b, ("arc_a.zip", "2022-05-01 00:00", "2022-05-01 00:00", "1")], "held from load")
    db_expect("a declared file with no rows in the leaf is named", yr, [a[:3] + ("5",)], "declared files hold no rows")
    expect("an entry without an accepted ruling is named", changed(validator_ruling="pending"), ym, yl,
           "not accepted by the Validator")
    db_expect("an entry without an accepted ruling is named against the database too", changed(validator_ruling="pending"),
              [a, b], "not accepted by the Validator")
    unheld = copy.deepcopy(yr)
    del unheld["sources"][0]["hold"]
    expect("an entry on a year that is not held is named", unheld, ym, yl, "not held")
    expect("an hour range outside the leaf's fiscal year is named", changed(ts_to="2023-04-01 00:00"), ym, yl,
           "lies outside FY2022")
    expect("an entry naming the leaf's own year is named", changed(from_fiscal_year=2022), ym, yl, "another fiscal year")
    expect("an entry with no exact row count is named", changed(rows=0), ym, yl, "exact positive row count")
    expect("an entry with no evidence is named", changed(evidence=" "), ym, yl, "gives no evidence")

    # a lifted year (load_authority, no hold), loaded: its own files, the previous year's last hour (an hour-ending file's
    # 1 April 00:00, written here by spill_plan), and the rows of another year's files it declares exactly
    lifted_decl = copy.deepcopy(yr)
    del lifted_decl["sources"][0]["hold"]
    lifted_decl["sources"][0]["load_authority"] = "a GO by hash"
    lifted = copy.deepcopy(lifted_decl)                              # for the database side, a previous year's block:
    lifted["sources"][1]["fiscal_year"] = 2021                       # its files may spill their last hour into FY2022
    lifted["sources"][1]["files"] = [{"filename": "prev.xlsx"}]
    own = [("arc_a.zip", "2022-04-01 01:00", "2023-03-31 23:00", "8759"), ("arc_b.zip", "2022-04-01 00:00", "2023-03-31 23:00", "8760")]
    spilled = ("prev.xlsx", "2022-04-01 00:00", "2022-04-01 00:00", "162")
    expect("an entry of another year's rows on a lifted year passes the declaration check", lifted_decl, ym, yl, None)
    db_expect("a lifted year loaded with its files, the previous year's last hour and its declared rows passes", lifted,
              own + [spilled, a, b], None)
    db_expect("a previous year's file with a row at another hour is named", lifted,
              own + [(spilled[0], spilled[1], "2022-04-01 01:00", "163"), a, b], "loaded but not declared")
    db_expect("a file of no neighbouring block at the first hour is named", lifted,
              own + [("other.csv", "2022-04-01 00:00", "2022-04-01 00:00", "1"), a, b], "loaded but not declared")
    db_expect("one declared other-year row too many on a lifted year is named", lifted, own + [spilled, a, b[:3] + ("3",)],
              "declared 5 rows, the leaf holds 6")
    db_expect("a lifted year missing one of its own files is named", lifted, own[:1] + [spilled, a, b], "declared but not loaded")
    db_expect("a previous year's file whose first row is before 1 April 00:00 is named", lifted,
              own + [(spilled[0], "2022-03-31 23:00", spilled[2], "163"), a, b], "loaded but not declared")
    # FY2024 takes no spill: a FY2023 file's 2024-04-01 00:00 row in the FY2024 leaf is named (the Reviewer on Zetrach-Solution/power-grid-dt-history#985)
    fy24 = copy.deepcopy(lifted)
    fy24["sources"][0]["fiscal_year"], fy24["sources"][1]["fiscal_year"] = 2024, 2023
    del fy24["sources"][0]["rows_from_other_years"]
    own24 = [("arc_a.zip", "2024-04-01 01:00", "2025-03-31 23:00", "8759"), ("arc_b.zip", "2024-04-01 00:00", "2025-03-31 23:00", "8760")]
    leaf24 = lambda rows: (lambda sql: [["http://e/p"]] if "source_catalog" in sql
                           else [list(r) for r in rows] if "GROUP BY source_file" in sql and "fiscal_year = 2024" in sql else [])
    for label, rows, needle in (
            ("the FY2024 leaf with its own files only passes", own24, None),
            ("a previous year's last hour in the FY2024 leaf is named", own24 + [("prev.xlsx", "2024-04-01 00:00", "2024-04-01 00:00", "186")],
             "loaded but not declared")):
        got = db_problems(fy24, leaf24(rows))
        hit = any(needle in p for p in got) if needle else not got
        ok &= hit
        lines.append(f"  {'ok  ' if hit else 'FAIL'} {label}" + ("" if hit else f"  -- got {got}"))
    return ok, lines


def _years():
    blk = lambda fy: {
        "utility": "Y", "fiscal_year": fy, "publisher": "p", "official_page": "http://e/p", "download_base": "http://e/d/",
        "raw_dir": "y/raw/fy2022-fy2023", "fetch_dir": "y/raw/fy2022-fy2023", "naming": r"^arc_[ab]\.zip$",
        "hold": "not loaded", "files": [{"filename": "arc_a.zip"}, {"filename": "arc_b.zip"}]}
    d = {"sources": [blk(2022), blk(2023)]}
    m = {"y/raw/fy2022-fy2023/arc_a.zip": (1, "a" * 64), "y/raw/fy2022-fy2023/arc_b.zip": (1, "b" * 64)}
    led = [{"utility": "Y", "fiscal_year": str(fy), "filename": f"arc_{x}.zip", "url": "u", "sha256": x * 64,
            "size_bytes": "1", "retrieved_at": "2026-10-29T12:00:00+09:00", "last_modified": "", "etag": "", "method": "m"}
           for fy in (2022, 2023) for x in "ab"]
    return d, m, led


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", action="store_true", help="also check the database (read-only)")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    ok, lines = self_test()
    print("self-test:" + (" bites" if ok else " DOES NOT BITE"))
    for l in lines:
        print(l)
    if not ok:
        return 1
    if a.self_test:
        return 0
    declared = load_declared()
    probs = problems(declared, load_manifest_files(), load_ledger())
    for k, v in revisions(load_ledger()).items():
        print(f"  note: {k[2]} was retrieved with {len(v)} different contents (a silent revision)")
    if a.db:
        from dt import db as _db
        probs += db_problems(declared, lambda sql: _db.rows(sql))
    n = len(declared_files(declared))
    print(f"{n} declared files in {len(declared['sources'])} source(s); " + (f"{len(probs)} PROBLEM(S)" if probs else "no problems"))
    for p in probs:
        print("  -", p)
    return 1 if probs else 0


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    sys.exit(main())
