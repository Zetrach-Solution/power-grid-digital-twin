"""The accuracy panel's figures, from the scorer's output and the tier file. No database.

Reads four files and writes two (see `build`):

  station_scores.csv   one row per station that has truth, from dt/validate/h0_rescore.py (the scorer's own output; this module computes no score)
  monthly_blind.csv    the scorer's per-area monthly sales ratios (12 months, median, minimum, maximum)
  run_info.json        the container, code commit and the ten run ids the scorer ran with
  tier_notes.json      the Validator's tier file of the build (dt/validate/tier_notes.py): per register station, its engine ids and tier

The scorer works on engine ids (the estimate's own station keys). A published count is on the register basis, so each scored row is mapped through the tier file to the register
stations that own its engine id. A whole-station comparison counts a register station whose tier is T1; a partial comparison counts every register station its engine id reaches.
Where two register stations share an engine id (the norm2 key collisions, all in Kansai) the row counts once for each register station it reaches in its block, so a collision
that reaches one T1 station and one other station gives one whole-station comparison. A scored engine id that no register station owns drops out.

What the panel shows, and the rules the output follows (the Lead's rulings of 2026-11-07, recorded in docs/ACCURACY.md once the supersession lands):
  * one block per area, no pooled national figure;
  * an area with fewer than MIN_FOR_MEDIAN comparisons shows the station values, not a median;
  * the calibration area is marked, because a comparison with measurements there is not independent of the calibration;
  * whole-station and partial comparisons are separate blocks and never pooled (truth covers only part of the flow in a partial one);
  * an area with no station-level truth is named as such;
  * the monthly ratio is over every station the estimate covers, which is the basis of the area capture, not the register basis.

    python -m dt.validate.accuracy_panel --scores S --monthly M --run-info R --tier-notes T --out artifacts/validation/accuracy_panel
"""

import argparse
import collections
import hashlib
import json
import math
import pathlib
import sys

import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parents[2]
MIN_FOR_MEDIAN = 5  # below this many comparisons an area shows its station values
CALIBRATION_AREA = "TEPCO"  # glossary: calibration area. The only area whose measurements the estimate was calibrated on
T1 = "T1_measured"
OUT_FILES = ("accuracy_panel.json", "manifest.json")
BASIS_WHOLE = "register stations compared with their own measurement over the year"
BASIS_PARTIAL = "register stations whose measurement covers only part of their flow"
BASIS_MONTHLY = (
    "every station the estimate covers (the basis of the area capture), not the register basis"
)


def sha256_of(path):
    """sha256 of the file's bytes as they are: the inputs are not tracked files, and the tier file's digest must equal the one the build record carries."""
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


def engine_to_register(stations):
    """{(area, engine id): [register key, ...]} from the tier file's stations ('AREA/<register id>' -> record with engine_ids and tier_code)."""
    out = collections.defaultdict(list)
    for key, rec in stations.items():
        area = key.split("/", 1)[0]
        for engine_id in rec["engine_ids"]:
            out[(area, engine_id)].append(key)
    return {k: sorted(v) for k, v in out.items()}


def expand(scores, stations, whole):
    """Rows of `scores` of one measurement quality, one per register station they reach: a DataFrame with the columns of the score row plus `register_key`.
    whole=True keeps the 'station' rows and only the register stations of tier T1; whole=False keeps the 'partial' rows and every register station."""
    owners = engine_to_register(stations)
    wanted = scores[scores["mq"] == ("station" if whole else "partial")]
    rows = []
    for row in wanted.to_dict("records"):
        for reg in owners.get((row["area"], row["station_key"]), []):
            if whole and stations[reg]["tier_code"] != T1:
                continue
            rows.append({**row, "register_key": reg})
    columns = list(scores.columns) + ["register_key"]
    return pd.DataFrame(rows, columns=columns)


def _num(x, places):
    return (
        None if x is None or (isinstance(x, float) and math.isnan(x)) else round(float(x), places)
    )


def summarise(rows):
    """{n, r_median, cv_rmse_median, values}: medians when n >= MIN_FOR_MEDIAN, else None and the station values (sorted by register key)."""
    n = int(len(rows))
    out = {"n": n, "r_median": None, "cv_rmse_median": None, "values": []}
    if n >= MIN_FOR_MEDIAN:
        out["r_median"] = _num(rows["r"].median(), 3)
        out["cv_rmse_median"] = _num(rows["cv_rmse"].median(), 1)
    else:
        ordered = rows.sort_values("register_key", kind="stable")
        out["values"] = [
            {"register_key": r.register_key, "r": _num(r.r, 3), "cv_rmse": _num(r.cv_rmse, 1)}
            for r in ordered.itertuples()
        ]
    return out


def monthly(monthly_blind):
    """{area: {median, min, max, n_months}} from the scorer's monthly ratios."""
    return {
        r.utility: {
            "median": _num(r.ratio_med, 3),
            "min": _num(r.ratio_min, 3),
            "max": _num(r.ratio_max, 3),
            "n_months": int(r.n_months),
        }
        for r in monthly_blind.sort_values("utility", kind="stable").itertuples()
    }


def panel(scores, stations, monthly_blind, areas):
    """The panel's content, one entry per area of `areas`."""
    whole = expand(scores, stations, True)
    partial = expand(scores, stations, False)
    ratios = monthly(monthly_blind)
    out = {}
    for area in sorted(areas):
        w, p = whole[whole["area"] == area], partial[partial["area"] == area]
        has_truth = bool((scores["area"] == area).any())
        out[area] = {
            "calibration_area": area == CALIBRATION_AREA,
            "station_level_truth": has_truth,
            "whole_station": summarise(w) if has_truth else None,
            "partial": summarise(p) if len(p) else None,
            "monthly_ratio": ratios.get(area),
        }
    return out


def build(scores_path, monthly_path, run_info_path, tier_notes_path, out_dir, command):
    """Write accuracy_panel.json and manifest.json into out_dir. Returns the content."""
    out_dir = pathlib.Path(out_dir)
    if "h0" in out_dir.resolve().parts and "validation" in out_dir.resolve().parts:
        raise SystemExit("stop: this module does not write into artifacts/validation/h0")
    scores = pd.read_csv(scores_path)
    monthly_blind = pd.read_csv(monthly_path)
    run_info = json.loads(pathlib.Path(run_info_path).read_text(encoding="utf-8"))
    stations = json.loads(pathlib.Path(tier_notes_path).read_text(encoding="utf-8"))["stations"]
    areas = sorted(run_info["runs"])
    content = {
        "basis": {
            "whole_station": BASIS_WHOLE,
            "partial": BASIS_PARTIAL,
            "monthly_ratio": BASIS_MONTHLY,
            "min_for_median": MIN_FOR_MEDIAN,
        },
        "fiscal_year": 2024,
        "areas": panel(scores, stations, monthly_blind, areas),
    }
    whole_total = sum((a["whole_station"] or {}).get("n", 0) for a in content["areas"].values())
    partial_total = sum((a["partial"] or {}).get("n", 0) for a in content["areas"].values())
    manifest = {
        "run_ids": {area: run_info["runs"][area] for area in areas},
        "scorer_code_commit": run_info["code_commit"],
        "scorer_container": run_info["container"],
        "inputs": {
            "station_scores.csv": sha256_of(scores_path),
            "monthly_blind.csv": sha256_of(monthly_path),
            "run_info.json": sha256_of(run_info_path),
            "tier_notes.json": sha256_of(tier_notes_path),
        },
        "command": command,
        "counts": {
            "whole_station_register_basis": whole_total,
            "partial_register_basis": partial_total,
            "scored_rows_engine_id_basis": int(len(scores)),
        },
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, data in (("accuracy_panel.json", content), ("manifest.json", manifest)):
        (out_dir / name).write_bytes(
            (json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
        )
    return content


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    for name in ("scores", "monthly", "run-info", "tier-notes"):
        ap.add_argument("--" + name, required=True)
    ap.add_argument("--out", default=str(ROOT / "artifacts" / "validation" / "accuracy_panel"))
    a = ap.parse_args(argv)
    command = "python -m dt.validate.accuracy_panel --scores station_scores.csv --monthly monthly_blind.csv --run-info run_info.json --tier-notes tier_notes.json"
    content = build(a.scores, a.monthly, a.run_info, a.tier_notes, a.out, command)
    for area, entry in content["areas"].items():
        whole = entry["whole_station"]
        print(
            f"{area:9} whole-station n={whole['n'] if whole else 'no station-level truth'}  partial n={entry['partial']['n'] if entry['partial'] else 0}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
