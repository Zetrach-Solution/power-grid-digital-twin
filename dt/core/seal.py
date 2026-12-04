"""The seal of a publication run: the one name, the one floor and the one reading of the acceptance file (grid-0.5.2 fill, Lead's rulings of 2026-10-23).

A run in `pgdt_pub` is SERVED only once it is sealed: the build definition `run_sealed` names the run (`dt/api/store.py` resolves only sealed runs, so an unsealed run is
invisible to every route and every view and answers exactly as no run does). The seal is written by `db/pub/seal_run.py`, by the Operator, only after the Validator's first-fill
acceptance has passed for the whole of fill 1 and the Lead has given the GO. No loader writes it, and a loader refuses to write into a sealed run (`apply_pub.refuse_if_sealed`):
a sealed run never changes, its words included. Unsealing is `seal_run.py --rollback`.

The floor below is code, not an argument: the seal script takes no list of tables from its caller. `pub.area_series` and `metadata.metric_catalogue` are not in fill 1 (no loader and
no route yet) and are not on the floor.
"""

import re

SEAL_NAME = "run_sealed"
RUN_ID = re.compile(r"[A-Za-z0-9_.-]{1,64}")
STAGES = ("A", "B", "C")
ACCEPTANCE_KEYS = {"run_id", "stage", "result", "tables", "go"}
TABLE = re.compile(r"(pub|pub_internal|metadata)\.[a-z_]+")

# Every table of fill 1, which a run must hold before it is served (the loader map, PGDT_state/platform/fill_loader_map_2026-10-23.md). Each has a run_id column.
FILL_1_TABLES = (
    "metadata.build_info",
    "metadata.build_definition",
    "pub.area",
    "pub.station",
    "pub_internal.station_internal",
    "pub.service_area",
    "pub.station_series",
    "pub.station_mean",
    "pub.station_typical",
    "pub.key_number",
    "pub.frames",
    "pub.station_rank",
    "pub_internal.station_rank_strict",
    "pub.finding",
    "pub_internal.finding",
    "pub.station_headroom",
    "pub.headroom_load",
    "pub.headroom_flags",
    "pub.product_copy",
)


def check_acceptance(doc, run):
    """The problems with an acceptance file for `run`, as a list of sentences (empty when the file may seal the run). The file is the Validator's record that first_fill_acceptance
    passed: {"run_id", "stage" (A, B or C: the stage that completed fill 1), "result": "pass", "tables": [every table accepted], "go": where the Lead's GO is recorded}."""
    if not isinstance(doc, dict):
        return ["the acceptance file is not a JSON object"]
    problems = []
    if set(doc) != ACCEPTANCE_KEYS:
        problems.append(
            f"the acceptance file must hold exactly {sorted(ACCEPTANCE_KEYS)}, not {sorted(doc)}"
        )
        return problems
    if not RUN_ID.fullmatch(str(run)):
        problems.append(f"run id {run!r} is not a plain run id")
    if doc["run_id"] != run:
        problems.append(f"the acceptance file is for run {doc['run_id']!r}, not {run!r}")
    if doc["result"] != "pass":
        problems.append(f"the acceptance result is {doc['result']!r}, not 'pass'")
    if doc["stage"] not in STAGES:
        problems.append(f"the stage is {doc['stage']!r}, not one of {STAGES}")
    tables = doc["tables"]
    if not isinstance(tables, list) or not all(
        isinstance(t, str) and TABLE.fullmatch(t) for t in tables
    ):
        problems.append(
            "tables must be a list of schema.table names in pub, pub_internal or metadata"
        )
    else:
        missing = [t for t in FILL_1_TABLES if t not in tables]
        if missing:
            problems.append(
                f"the acceptance does not cover every table of fill 1; missing {missing}"
            )
    if not isinstance(doc["go"], str) or len(doc["go"].strip()) < 3:
        problems.append("go must name where the Lead's GO is recorded")
    return problems
