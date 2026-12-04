#!/usr/bin/env python3
"""Fetch the FY2024 power-flow actuals nationally (the four areas outside TEPCO): the raw files from each
utility's official "past data / by fiscal year" publication.
Source fidelity: the values exactly as published (no estimation, interpolation or processing of any kind). After
the download, data/flow_fy2024_manifest.csv records each file's sha256 and period.
Provenance (checked 2026-07-16; each utility publishes the files live in its "past data" section, except energia,
whose live copy has been replaced, so its file comes from the Wayback archive):
  CHUGOKU: energia replaced the live file with _2025_07, so the _2024_07 copy on Wayback (web.archive.org) is
           used (its content is the official original)
  SHIKOKU: yonden data.html, "past data" section, _2024_08 (live)
  KYUSHU : kyuden grid information disclosure, "past" section, _2024_09 (live; var/rev0/0870/89xx)
  CHUBU  : chuden rule page "FY2024 power-flow actuals", rule_82 (transmission lines, 154 kV + 77 kV) /
           rule_83 (transformers) (live)
Every file was checked to cover FY2024 (2024-04-01 to 2025-03-31, 8760 h)."""

# Requests go through dt/ingest/polite_http.py (a user agent naming the project, robots.txt, one request at a time,
# a gap per site), and a utility whose `collection` entry in data/flow_sources.yaml is not `allowed` is refused before
# any request. A file already held is never overwritten.
import os
import sys

sys.stdout.reconfigure(encoding="utf-8")
ROOT = str(__import__("pathlib").Path(__file__).resolve().parents[2])
from dt.ingest import flow_declaration, polite_http  # noqa: E402

WB = "https://web.archive.org/web/2025id_/"  # Wayback original (id_ = unmodified)

SRC = {
    # CHUGOKU: energia _2024_07 (Wayback; the live copy has been replaced)
    "chugoku": (
        "data/chugoku/raw/fy2024",
        WB + "https://www.energia.co.jp/nw/service/retailer/keitou/access/csv/",
        [
            f"jisseki_{p}_2024_07.csv"
            for p in [
                "kikan00_line",
                "kikan00_tr",
                "local10_line",
                "local10_tr",
                "local20_line",
                "local20_tr",
                "local30_line",
                "local30_tr",
                "local40_line",
                "local40_tr",
                "local50_line",
                "local50_tr",
            ]
        ],
    ),
    # SHIKOKU: yonden past data _2024_08 (live); the path splits into main/ and local/
    "shikoku": (
        "data/shikoku/raw/fy2024",
        "https://www.yonden.co.jp/nw/assets/line_access/",
        [("main/", "jisseki_kikan01_line_2024_08.csv"), ("main/", "jisseki_kikan01_tr_2024_08.csv")]
        + [
            (f"local/", f"jisseki_local0{i}_{k}_2024_08.csv")
            for i in [1, 2, 3, 4]
            for k in ["line", "tr"]
        ],
    ),
    # KYUSHU: kyuden past data _2024_09 (live; a numeric-id path)
    "kyushu": (
        "data/kyushu/raw/fy2024",
        "https://www.kyuden.co.jp/var/rev0/0870/",
        [
            ("8914/", "jisseki_kikan00_line_2024_09.csv"),
            ("8915/", "jisseki_kikan00_tr_2024_09.csv"),
            ("8917/", "jisseki_local00_line_2024_09.csv"),
            ("8918/", "jisseki_local00_tr_2024_09.csv"),
        ],
    ),
    # CHUBU: chuden FY2024 power-flow actuals rule_82 (line) / rule_83 (tr) (live)
    "chubu": (
        "data/chubu/raw/fy2024",
        "https://powergrid.chuden.co.jp/resource/goannai/hatsuden_kouri/takuso_kyokyu/rule/",
        ["rule_82.xlsx", "rule_83.xlsx"],
    ),
}

CLIENT = polite_http.PoliteClient()


def dl(url, out):
    """Save one file verbatim; (size, ok). A refusal (robots.txt, HTTP error, HTML page) is a failure."""
    try:
        body, _ = CLIENT.get(url)
    except Exception as e:  # noqa: BLE001  (every failure is reported per file, as before)
        print(f"    {url}: {e}")
        return 0, False
    with open(out, "wb") as fh:
        fh.write(body)
    return len(body), len(body) > 1000


if __name__ == "__main__":
    declared = flow_declaration.load()
    for reg, (outdir, base, files) in SRC.items():
        try:
            flow_declaration.require_collection_allowed(declared, reg.upper())  # before any request
        except SystemExit as e:
            print(e)
            continue
        os.makedirs(f"{ROOT}/{outdir}", exist_ok=True)
        n = 0
        for f in files:
            if isinstance(f, tuple):
                sub, fn = f
                url = base + sub + fn
            else:
                fn = f
                url = base + fn
            if os.path.exists(f"{ROOT}/{outdir}/{fn}"):
                # the held copies are pinned in data/MANIFEST.yaml and loaded; a re-fetch never overwrites them
                print(
                    f"  {reg:8} {fn:38} held already; not fetched (use fetch_flow_sources.py to check for a revision)"
                )
                continue
            sz, ok = dl(url, f"{ROOT}/{outdir}/{fn}")
            n += ok
            print(f"  {reg:8} {fn:38} {sz / 1e6:5.1f}MB {'OK' if ok else 'FAIL'}")
        print(f"[{reg}] {n}/{len(files)}")
    print("\nDone. Check the sha256 and period of each file in data/flow_fy2024_manifest.csv.")
