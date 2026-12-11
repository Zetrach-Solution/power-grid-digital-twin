"""Recording quantities the pipeline derives from data.

This module exists because of one incident. In July 2026 the level calibration
gained a closure factor, PLOAD_SCALE = 1.0383. The number was written into a commit
message and nowhere else — never into code, never into a config file, never into a
run record. `git log -S PLOAD_SCALE` returns nothing across the entire history of
both repositories. A later migration dropped the artifact that carried its effect,
and every level in the country sat 3.8% low for eleven days with all twenty
contracts passing.

The lesson is not "migrate more carefully". It is that a derived quantity which
lives only in prose is a quantity that will be lost, and nothing will notice.

So: anything computed from data — a calibration constant, a fitted coefficient, a
gate outcome — is written here, next to the inputs it came from, at the moment it
is computed. Configuration is for choices; this is for results.

    from dt.registry import derived
    derived.record("v6_5", "LF_REAL", 0.4058,
                   how="sum(truth) / sum(loaded capacity), TEPCO purified roster",
                   inputs={"loaded_stations": 1196, "capacity_mw": 56757.0,
                           "truth_mw": 23031.0})

The file is committed. It is small, readable, and it is the difference between
"the level dropped 3.8% and nobody knows why" and "the level dropped because
LF_REAL moved from 0.4213 to 0.4058, and here is what went into it".
"""

import json
import os
import pathlib
import time
from typing import Any, TypeVar

T = TypeVar("T")

ROOT = pathlib.Path(__file__).resolve().parents[2]
STORE = ROOT / "artifacts" / "calibration"
# The environment variable that names the pipeline run writing the record: pgdt_pipeline's station_levels task sets
# it to the Airflow run's id, and record() keeps it as _meta.run_id.
RUN_ID_ENV = "PGDT_RUN_ID"


def path(version: str = "v6_5") -> pathlib.Path:
    return STORE / f"{version}.json"


def load(version: str = "v6_5") -> dict[str, Any]:
    p = path(version)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def record(version: str, name: str, value: T, how: str, inputs: dict[str, Any] | None = None) -> T:
    """Store one derived quantity, with how it was obtained and what fed it.

    `how` is not decoration. A bare number cannot be checked; a number with its
    formula can be recomputed by someone who doubts it, which is the whole point.
    """
    STORE.mkdir(parents=True, exist_ok=True)
    doc = load(version)
    doc.setdefault("_meta", {})["model_version"] = version
    doc["_meta"]["updated"] = time.strftime("%Y-%m-%d %H:%M:%S")
    # The pipeline run that wrote the record (RUN_ID_ENV), so a record can be traced to its run; a write outside a
    # pipeline run removes an older run's id rather than leave it beside a newer value.
    run_id = os.environ.get(RUN_ID_ENV, "").strip()
    if run_id:
        doc["_meta"]["run_id"] = run_id
    else:
        doc["_meta"].pop("run_id", None)
    doc[name] = {"value": value, "how": how, "inputs": inputs or {}}
    path(version).write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return value


def values(version: str = "v6_5") -> dict[str, Any]:
    """Just the numbers, for embedding in a run record."""
    return {k: v["value"] for k, v in load(version).items() if not k.startswith("_")}
