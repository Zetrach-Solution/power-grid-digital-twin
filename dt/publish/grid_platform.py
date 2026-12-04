#!/usr/bin/env python3
"""grid-0.1.0, the grid platform: one self-contained page that shows the 500 m grid (Demo 1, IWA-154, decision 0019).

    DT_DB_CONTAINER=pgdt-db python dt/publish/grid_platform.py            # writes output/grid_platform.html and output/grid_platform_internal.html
    DT_DB_CONTAINER=pgdt_grid  python dt/publish/grid_platform.py --source-label "rehearsal throwaway" \
        --source-label-ja "リハーサル用の複製(本番データベースではない)"  # cjk-ok: ja-ui

What the page shows
  * PV capacity (residential + commercial, kW) per 500 m cell of grid.pv_capacity_cell. Zoomed out, the same cells summed to
    1 km, 10 km and 80 km (the JIS mesh nests, so the sums are exact and nothing is resampled).
  * One dot per substation, sized by PV capacity, with a switch between the register's allocation (canonical.substation_pv) and
    the area-weighted roll-up of the cells (grid.substation_pv_area_weighted), and the difference between the two.
  * The published station count comes from docs/key_numbers.json (discipline 2). Every other figure is a build output computed
    here and written to the sidecar JSON next to the page; the page says so in a banner and never presents them as published.

What it reads, read-only, through dt.db (default role): grid.pv_capacity_cell, grid.substation_pv_area_weighted,
canonical.substation_pv, lab_data.substation_master. Nothing from proprietary, validation, raw_data, an examiner statistic or the
owner's fitted pv1 tables. The target is DT_DB_CONTAINER and it must be set: this tool has no default database.
"""

import argparse
import base64
import datetime
import json
import os
import pathlib
import re
import sys
import zlib

import numpy as np
import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parents[2]
from dt.publish import area_lines as al  # noqa: E402
from dt.publish import product_text  # noqa: E402
from dt.publish import register_sources as rs  # noqa: E402

# The standard internal-preview banner every page carries (the same two strings as register_page.BANNER; a test holds them equal). The page used to carry its own "Internal demo" wording
# beside the standard badge, which made two banners (audit E, W3).
BANNER = (
    "Internal preview, not for publication: figures are build outputs, not published key numbers"
)
BANNER_JA = (
    "内部プレビュー(公表不可):数値は作成処理による計算値であり、公表値ではない"  # cjk-ok: ja-ui
)
COPY_FILE = "docs/product/copy/grid-page.md"
SOURCES_FILE = "docs/product/copy/register-sources.md"
SOURCE_KEY = "FIT per facility"  # the sources-table row the page's source line is taken from
# level, digits of the code, and the cell edge in metres the page draws it at (the page switches level by zoom)
LEVELS = ((1, 4, 80000.0), (2, 6, 10000.0), (3, 8, 1000.0), (4, 9, 500.0))

# The vendored libraries are embedded in the page, so they are pinned: sha256 of the file text with line ends normalised to LF
# (a Windows checkout turns LF into CRLF). The engine-id check below leaves them out, because minified code holds digit runs by
# chance; the pin is what stops a forbidden string from being put into them. Changing a library is a change to this table.
VENDOR_SHA256 = {
    "deckgl.min.js": "6ddd95ee72dafb70693f02816accf8a665fa73c40f3fb1a09cb5aa7208377fea",  # deck.gl 8.9.35
    "maplibre.js": "c46084df69bbaa995b301a515274a86ec53905c78459b80dccbc27a0c0b8d13b",  # maplibre-gl 3.6.2
    "maplibre.css": "731181d400d65a8b09d842f55b70bc4dc11010b15b8549e2c65a69d233fbdd2e",
}
VENDOR_FILES = (("deckjs", "deckgl.min.js"), ("mlbjs", "maplibre.js"), ("mlbcss", "maplibre.css"))
VENDOR_REFUSE = (
    "proprietary",
    "lab_database",
    "pgdt-db",  # the warehouse's own names, retired and pgdt alike: a deny-list keeps the old ones (model.yaml, section names)
    "pgdt_db",
    "occto",
    "examiner",
    "key_numbers",
    "flow_measured",
)


def vendor_refuse():
    """VENDOR_REFUSE and the names this host gives the warehouse and the frozen baseline (host settings, dt/db/retired_names.py), which the
    repository does not write."""
    from dt.db import retired_names

    host = {*retired_names.names_of("pgdt-db"), *retired_names.frozen_names()}
    return (*VENDOR_REFUSE, *sorted(n.lower() for n in host if n.lower() not in VENDOR_REFUSE))


def check_vendor(texts):
    """texts: {file name: text}. Refuse a file whose hash is not the pinned one, or whose text names anything this project keeps off
    a page. Raises SystemExit with the reason."""
    import hashlib

    for name, pin in VENDOR_SHA256.items():
        text = texts[name].replace("\r\n", "\n")
        got = hashlib.sha256(text.encode("utf-8")).hexdigest()
        if got != pin:
            raise SystemExit(
                f"vendored {name} is not the pinned file (sha256 {got[:12]}, pinned {pin[:12]}): "
                "a library change is a change to VENDOR_SHA256 in a reviewed commit"
            )
        low = text.lower()
        hit = [w for w in vendor_refuse() if w in low]
        if hit:
            raise SystemExit(f"vendored {name} names {hit}: not a plain library")


CELLS_SQL = "SELECT mesh_code, pv_res_kw, pv_com_kw FROM grid.pv_capacity_cell ORDER BY mesh_code"
STATIONS_SQL = """
SELECT coalesce(w.utility, r.utility) AS utility, coalesce(w.station_id, r.station_id) AS station_id,
       m.lon, m.lat, r.pv_total_kw AS register_kw, w.pv_total_kw AS grid_kw, w.pv_res_kw AS grid_res_kw, w.pv_com_kw AS grid_com_kw,
       coalesce(b.bridged, false)::int AS bridged
  FROM grid.substation_pv_area_weighted w
  FULL JOIN canonical.substation_pv r ON r.utility = w.utility AND r.station_id = w.station_id
  LEFT JOIN lab_data.substation_master m
         ON m.utility = coalesce(w.utility, r.utility) AND m.station_id = coalesce(w.station_id, r.station_id)
  LEFT JOIN (SELECT utility, station_id, bool_or(station_key IS NOT NULL) AS bridged
               FROM grid.crosswalk_substation GROUP BY utility, station_id) b
         ON b.utility = w.utility AND b.station_id = w.station_id
 ORDER BY 1, 2"""


# ---- pure functions: no database, no files ------------------------------------------------------------------------------------
def aggregate_levels(cells):
    """cells: DataFrame(code, res, com). Returns {level: DataFrame(code, res, com)} with each coarser level the exact sum of the
    cells inside it (a mesh code's ancestors are its prefixes)."""
    out = {}
    for level, digits, _ in LEVELS:
        if digits == 9:
            g = cells[["code", "res", "com"]].copy()
        else:
            g = (
                cells.assign(code=cells["code"].str[:digits])
                .groupby("code", as_index=False, sort=True)[["res", "com"]]
                .sum()
            )
        out[level] = g.sort_values("code").reset_index(drop=True)
    return out


def centres(codes):
    """Centre longitude and latitude (float64 arrays) of mesh codes of ONE length (4, 6, 8 or 9 digits), vectorised.
    Agrees with dt.grid.jis_mesh.mesh_bounds, which the tests check on real-looking codes."""
    s = pd.Series(list(codes), dtype="string")
    n = int(s.str.len().iloc[0]) if len(s) else 0
    d = lambda i, j: s.str.slice(i, j).astype(int).to_numpy()  # noqa: E731
    lat = d(0, 2) * 40 / 60
    lon = d(2, 4) + 100.0
    dlat, dlon = 40 / 60, 1.0
    if n >= 6:
        lat = lat + d(4, 5) * 5 / 60
        lon = lon + d(5, 6) * 0.125
        dlat, dlon = 5 / 60, 0.125
    if n >= 8:
        lat = lat + d(6, 7) * 0.5 / 60
        lon = lon + d(7, 8) * 0.0125
        dlat, dlon = 0.5 / 60, 0.0125
    if n == 9:
        q = d(8, 9)
        lat = lat + ((q - 1) // 2) * 0.25 / 60
        lon = lon + ((q - 1) % 2) * 0.00625
        dlat, dlon = 0.25 / 60, 0.00625
    return lon + dlon / 2, lat + dlat / 2


def pack(*columns):
    """float32 columns, concatenated, zlib-compressed, base64 text (the browser inflates it with DecompressionStream)."""
    raw = b"".join(np.asarray(c, dtype="<f4").tobytes() for c in columns)
    return base64.b64encode(zlib.compress(raw, 9)).decode("ascii")


def unpack(text, n_columns):
    raw = zlib.decompress(base64.b64decode(text))
    a = np.frombuffer(raw, dtype="<f4")
    return a.reshape(n_columns, -1)


def level_payload(level_frames):
    out = []
    for level, digits, size in LEVELS:
        f = level_frames[level]
        lon, lat = centres(f["code"])
        out.append(
            {
                "level": level,
                "digits": digits,
                "size_m": size,
                "n": int(len(f)),
                "cols": pack(lon, lat, f["res"].to_numpy(), f["com"].to_numpy()),
            }
        )
    return out


def figures(cells, stations, headline):
    """The figures the page shows, computed from the data it holds (nothing typed). Returns a plain dict."""
    both = stations.dropna(subset=["register_kw", "grid_kw"])
    # The bridge from the grid roll-up's crosswalk basis to the register: a station is bridged when its crosswalk rows carry a
    # validation.station_key_map (kind='master') key (grid.crosswalk_substation.station_key, migrate_027, resolved on
    # (utility, station_id = src_name)). This is the basis of DATA_CONTRACT's "99.1% bridge" (6,048 of 6,105 at migrate_027). It is a
    # different thing from `matched`, which is only "also present in canonical.substation_pv".
    on_grid = stations["grid_kw"].notna()
    bridged = int((on_grid & (stations["bridged"].fillna(0) > 0)).sum())
    return {
        "headline_stations": int(headline),  # from docs/key_numbers.json
        "grid_rollup_stations": int(stations["grid_kw"].notna().sum()),
        "matched": int(len(both)),
        "bridged_to_register": bridged,
        "bridge_denominator": int(
            on_grid.sum()
        ),  # the roll-up stations the bridge is counted over (shown on the bridge row)
        "bridged_pct_of_grid": round(100.0 * bridged / max(1, int(on_grid.sum())), 1),
        "matched_pct_of_grid": round(
            100.0 * len(both) / max(1, int(stations["grid_kw"].notna().sum())), 1
        ),
        "register_only": int((stations["register_kw"].notna() & stations["grid_kw"].isna()).sum()),
        "grid_only": int((stations["register_kw"].isna() & stations["grid_kw"].notna()).sum()),
        "without_location": int(stations["lon"].isna().sum()),
        "cells_with_pv": int(len(cells)),
        "cells_total_mw": float((cells["res"].sum() + cells["com"].sum()) / 1000.0),
        "register_total_mw": float(stations["register_kw"].sum() / 1000.0),
        "grid_rollup_total_mw": float(stations["grid_kw"].sum() / 1000.0),
        "moved_mw": float((both["grid_kw"] - both["register_kw"]).abs().sum() / 2000.0),
    }


# Station counts that are not on the published ladder (CLAUDE.md): never typed into the page's text, and never shown as a figure
# other than where their basis is named. 6,270 and 6,105 are never shown; 6,095 (the grid roll-up basis, internal) appears only in the
# roll-up row, whose label names it, and in the figures computed from it.
INTERNAL_COUNTS = {
    6270: "the engine-id station count",
    6105: "the grid crosswalk basis count",
    6095: "the internal grid roll-up count",
    6378: "the distribution register count",
}
COUNT_KEY_ENDINGS = ("stations", "rows", "matched", "only", "denominator", "register")
ROLLUP_BASIS_KEYS = {"grid_rollup_stations", "matched", "bridge_denominator", "bridged_to_register"}


def assert_no_engine_id_count(template, figures_):
    """6,270 is the engine-id basis count (CLAUDE.md, the station-count ladder): it is never published. A substring search over the
    built page cannot check that: the packed cell columns are base64 and the coordinates are decimals, and both hold "6270" by chance
    (the first two builds stopped on exactly that). What can carry the count is the template's own text and the figures the page
    prints, so those are what is checked. The published ladder is 5,968 (register coverage) and 5,964 (decision layer)."""
    for count, what in INTERNAL_COUNTS.items():
        for needle in (str(count), f"{count:,}"):
            if needle in template:
                raise SystemExit(
                    f"the template carries {needle}, {what}, which is never typed into the page"
                )
    for key, value in figures_.items():
        if not (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and key.endswith(COUNT_KEY_ENDINGS)
        ):
            continue
        if int(value) in (6270, 6105, 6378):
            raise SystemExit(
                f"the figure {key} is {int(value)}, {INTERNAL_COUNTS[int(value)]}, which is never shown: check the register line"
            )
        if int(value) == 6095 and key not in ROLLUP_BASIS_KEYS:
            raise SystemExit(
                f"the figure {key} is 6095, {INTERNAL_COUNTS[6095]}: it may appear only in the roll-up row and the figures built from it"
            )


def stations_payload(stations):
    rows = []
    for r in stations.itertuples(index=False):
        if pd.isna(r.lon) or pd.isna(r.lat):
            continue
        rows.append(
            [
                round(float(r.lon), 5),
                round(float(r.lat), 5),
                r.utility,
                str(r.station_id),
                None if pd.isna(r.register_kw) else round(float(r.register_kw), 1),
                None if pd.isna(r.grid_kw) else round(float(r.grid_kw), 1),
                None if pd.isna(r.grid_res_kw) else round(float(r.grid_res_kw), 1),
                None if pd.isna(r.grid_com_kw) else round(float(r.grid_com_kw), 1),
            ]
        )
    return rows


_COLS = re.compile(r'"cols":"[A-Za-z0-9+/=]*"')


def find_internal_rungs(text):
    """Station counts that are not on the published ladder, found in a page's text: 6,270 (engine ids), 6,105 (the crosswalk basis),
    6,095 (the roll-up basis) and 6,039 (the bridged count). A number counts only as a whole: not inside a longer number, not as a
    coordinate, kW fraction or exponent (the vendored map library holds 6378e3, the Earth's radius), and not inside the packed cell columns, where digit runs occur by chance. Returns the hits."""
    body = _COLS.sub('"cols":""', text)
    hits = []
    for n in INTERNAL_COUNTS:
        for pat in (
            rf"(?<![\d.]){n}(?![\d.]|[eE]\d)",
            rf"(?<![\d,.]){n // 1000},{n % 1000:03d}(?![\d,])",
        ):
            if re.search(pat, body):
                hits.append(n)
                break
    for n in (6039,):
        if re.search(rf"(?<![\d.]){n}(?![\d.]|[eE]\d)", body) or re.search(
            rf"(?<![\d,.]){n // 1000},{n % 1000:03d}(?![\d,])", body
        ):
            hits.append(n)
    return hits


INTERNAL_PAGE = "grid_platform_internal.html"  # opened locally by the validator and the PM; never on the gateway
PUBLIC_META = (
    "generated",
    "banner",
    "title",
    "headlineSentence",
    "sourceLine",
    "legRescale",
    "tiles",
    "ui",
)  # the only meta keys the public file carries; the container name and the source label stay in the internal file and the sidecar
UI_KEYS = (
    "ctlZoomIn",
    "ctlZoomOut",
    "ctlCompass",
    "ctlCredits",
    "ctlMap",
    "failed",
    "error",
    "figNote",
)  # copy rows the page reads into its strings and the map's control labels
PUBLIC_FIGURES = (
    "headline_stations",
)  # the only figure the public file carries: read from docs/key_numbers.json at build time


def public_data(data):
    """The payload of the PUBLIC file: the published headline and what the public view draws, nothing else. The internal figures
    (every other count and total, the register allocation per station) are not in these bytes at all, so no reader can find them
    in the page source. A station without a roll-up row is not drawn publicly, so it is not carried."""
    rows = [
        r[:4] + [None] + r[5:] for r in data["stations"] if r[5] is not None
    ]  # position 4 is the register allocation
    return {
        "meta": {k: data["meta"][k] for k in PUBLIC_META},
        "figures": {k: data["figures"][k] for k in PUBLIC_FIGURES},
        "levels": data["levels"],
        "stations": rows,
    }


_INTERNAL_BLOCK = re.compile(r"/\*INTERNAL_BEGIN\*/.*?/\*INTERNAL_END\*/", re.DOTALL)


def build_html(template, vendor, data, internal=True):
    """Fill the template. `vendor` = {'deckjs', 'mlbjs', 'mlbcss'} text; `data` = the JSON-able payload. The internal file carries the
    table-name hints and the validation view; the public file has that block cut out and is given public_data()."""
    html = template
    if not internal:
        html = _INTERNAL_BLOCK.sub("const INT_TIPS={en:{},ja:{}};", html)
    html = html.replace("__INTERNAL__", "true" if internal else "false")
    html = html.replace(
        "__LANG_JS__",
        pathlib.Path(__file__).with_name("lang_choice.js").read_text(encoding="utf-8").rstrip("\n"),
    )
    for key, text in (
        ("__MLBCSS__", vendor["mlbcss"]),
        ("__MLBJS__", vendor["mlbjs"]),
        ("__DECKJS__", vendor["deckjs"]),
    ):
        html = html.replace(key, text)
    html = html.replace("__BANNER_JSON__", json.dumps(BANNER, ensure_ascii=False))
    html = html.replace("__BANNER_JA_JSON__", json.dumps(BANNER_JA, ensure_ascii=False))
    return html.replace("__DATA__", json.dumps(data, separators=(",", ":"), ensure_ascii=False))


# ---- the side that reads and writes -------------------------------------------------------------------------------------------
def _frame(sql, names, num):
    from dt import db

    return db.frame(sql, names, num=num)


def load_cells():
    f = _frame(CELLS_SQL, ["code", "res", "com"], num=("res", "com"))
    return f.sort_values("code").reset_index(drop=True)


def load_stations():
    f = _frame(
        STATIONS_SQL,
        [
            "utility",
            "station_id",
            "lon",
            "lat",
            "register_kw",
            "grid_kw",
            "grid_res_kw",
            "grid_com_kw",
            "bridged",
        ],
        num=("lon", "lat", "register_kw", "grid_kw", "grid_res_kw", "grid_com_kw", "bridged"),
    )
    return f.sort_values(["utility", "station_id"]).reset_index(drop=True)


VINTAGE_HEADING = "## Data vintage of the FIT sources"
VINTAGE_KEYS = ("fit_city_month", "fit_facility_saved", "fit_facility_retrieved")


def fit_vintage(sources_text):
    """{"en": {key: value}, "ja": {key: value}} from the sources file's "Data vintage of the FIT sources" section: the English list items (`- `key`: value. ...`, the value is the
    text up to the first ". ") and the first text fence's "key: value" lines. Each of the three keys must occur exactly once in each language: the dates are written in one place only."""
    i = sources_text.find(VINTAGE_HEADING)
    if i < 0:
        raise SystemExit(
            f"stop: {SOURCES_FILE} has no section {VINTAGE_HEADING!r}; the source line's FIT dates come only from there"
        )
    sec = sources_text[i + len(VINTAGE_HEADING) :]
    nxt = re.search(r"^## ", sec, re.M)
    sec = sec[: nxt.start()] if nxt else sec
    en = {}
    for m in re.finditer(r"^- `([a-z_]+)`: (.+?)(?:\. |\.$|$)", sec, re.M):
        en.setdefault(m.group(1), []).append(m.group(2).strip())
    fence = re.search(r"^```text\s*$(.*?)^```\s*$", sec, re.M | re.S)
    ja = {}
    for line in fence.group(1).splitlines() if fence else []:
        if ": " in line:
            k, v = line.split(": ", 1)
            ja.setdefault(k.strip(), []).append(v.strip())
    out = {}
    for lang, found in (("en", en), ("ja", ja)):
        bad = [k for k in VINTAGE_KEYS if len(found.get(k, [])) != 1]
        if bad:
            raise SystemExit(
                f"stop: {SOURCES_FILE}: the FIT vintage entries {bad} must each occur exactly once ({lang})"
            )
        out[lang] = {k: found[k][0] for k in VINTAGE_KEYS}
    return out


def page_copy(copy_text, kn, sources, generated, vintage):
    """{"title": ..., "headline": {"en", "ja"}, "source": {"en", "ja"}} from the product manager's grid-page copy file. The FIT dates in the source line come from `vintage` (fit_vintage), never typed. The headline sentence may hold {kn:path} (filled from the key
    numbers). The source line holds {source} and {read}, filled from the FIT-per-facility row of the sources table (its Publisher and Date read cells), and {built}, the build date.
    The database container's name appears nowhere. A missing row stops the build."""
    c = product_text.parse(copy_text, "grid-page.md")
    en_rows, ja_rows = c.en, c.ja
    idx = len(rs.UTILITY_KEYS) + rs.OTHER_KEYS.index(SOURCE_KEY)
    row = sources[idx]

    def text(cell):
        return "".join(t for t, _ in cell)

    out = {}
    for key, name in (
        ("title", "Title"),
        ("headline", "Headline sentence"),
        ("source", "Source line"),
        ("legRescale", "Legend, rescale note"),
        ("tiles", "Tile line"),
        ("ctlZoomIn", "Map control, zoom in"),
        ("ctlZoomOut", "Map control, zoom out"),
        ("ctlCompass", "Map control, reset bearing"),
        ("ctlCredits", "Map control, credits"),
        ("ctlMap", "Map control, map label"),
        ("failed", "Status line, failed"),
        ("error", "Failure line"),
        ("figNote", "Figure note"),
    ):
        out[key] = {}
        for lang, rows in (("en", en_rows), ("ja", ja_rows)):
            hits = [
                v for k, v in rows.items() if k == name or k.startswith(name + " (")
            ]  # the file names a row "Source line (`source`)"
            if len(hits) != 1:
                raise SystemExit(
                    f"stop: the grid page copy file has {len(hits)} rows {name!r} ({lang}), expected 1; the page has no wording of its own ({COPY_FILE})"
                )
            t = hits[0]
            if key == "source":
                t = (
                    t.replace("{source}", text(row[lang][1]))
                    .replace("{read}", text(row[lang][4]))
                    .replace("{built}", generated)
                )
                for k, v in vintage[lang].items():
                    t = t.replace("{" + k + "}", v)
            out[key][lang] = al.fill(t, kn, f"{lang} {name}")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(
        description=__doc__.split("\n\n")[0],
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="The target is DT_DB_CONTAINER; there is no default database.",
    )
    ap.add_argument("--out", default=str(ROOT / "output" / "grid_platform.html"))
    ap.add_argument(
        "--source-label-ja", default=None, help="the same label as the Japanese page shows it"
    )
    ap.add_argument(
        "--source-label",
        default=None,
        help="the label the sidecar file records for the data (the page itself shows the copy file's source line)",
    )
    ap.add_argument("--copy", default=None, help="the product manager's page text, " + COPY_FILE)
    ap.add_argument("--sources", default=None, help="the sources table, " + SOURCES_FILE)
    args = ap.parse_args(argv)
    target = os.environ.get("DT_DB_CONTAINER")
    if not target:
        sys.exit(
            "DT_DB_CONTAINER is not set: name the database this page is built from (no default)."
        )
    out = pathlib.Path(args.out)
    vendor_dir = ROOT / "output" / "vendor"
    vendor = {k: (vendor_dir / fn).read_text(encoding="utf-8") for k, fn in VENDOR_FILES}
    check_vendor({fn: vendor[k] for k, fn in VENDOR_FILES})
    template = (pathlib.Path(__file__).with_name("grid_platform.template.html")).read_text(
        encoding="utf-8"
    )
    kn = json.loads((ROOT / "docs" / "key_numbers.json").read_text(encoding="utf-8"))
    headline = kn["stations"]["headline"]
    copy_path, sources_path = (
        pathlib.Path(args.copy or ROOT / COPY_FILE),
        pathlib.Path(args.sources or ROOT / SOURCES_FILE),
    )
    for flag, path in (("--copy", copy_path), ("--sources", sources_path)):
        if not path.is_file():
            sys.exit(f"stop: {flag} {path} is not a file")
    generated = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    sources_text = sources_path.read_text(encoding="utf-8")
    lines = page_copy(
        copy_path.read_text(encoding="utf-8"),
        kn,
        rs.load_sources(sources_text),
        generated[:10],
        fit_vintage(sources_text),
    )
    cells, stations = load_cells(), load_stations()
    fig = figures(cells, stations, headline)
    data = {
        "meta": {
            "source": args.source_label or target,
            "source_ja": args.source_label_ja,
            "container": target,
            "generated": generated,
            "banner": BANNER,
            "title": lines["title"],
            "headlineSentence": lines["headline"],
            "sourceLine": lines["source"],
            "legRescale": lines["legRescale"],
            "tiles": lines["tiles"],
            "ui": {k: lines[k] for k in UI_KEYS},
        },
        "figures": fig,
        "levels": level_payload(aggregate_levels(cells)),
        "stations": stations_payload(stations),
    }
    assert_no_engine_id_count(template, fig)
    out.parent.mkdir(parents=True, exist_ok=True)
    internal_out = out.with_name(
        INTERNAL_PAGE
    )  # a new file carries no version in its name (decision 0026)
    html = build_html(template, vendor, public_data(data), internal=False)
    found = find_internal_rungs(html)
    if found:
        raise SystemExit(f"the public file carries internal counts {found}: it is not written")
    out.write_text(html, encoding="utf-8")
    internal_html = build_html(template, vendor, data, internal=True)
    internal_out.write_text(internal_html, encoding="utf-8")
    side = out.with_name(out.stem + "_figures.json")
    side.write_text(
        json.dumps({"meta": data["meta"], "figures": fig}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(
        f"[grid_platform] public {out} ({len(html) / 1e6:.1f} MB); internal {internal_out.name} ({len(internal_html) / 1e6:.1f} MB); "
        f"figures {side.name}; source: {data['meta']['source']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
