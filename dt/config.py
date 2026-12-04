"""Typed access to conf/, split three ways by what a change to it means.

    conf/model/   scientific parameters. Changing one changes the answer, so these
                  enter the run fingerprint and belong to a method version.
    conf/run/     what to compute: which regions, which year, which weeks.
    conf/deploy/  where things live. Nothing here moves a number.

The split exists because those three kinds of value were previously the same kind
of value — spelled into source files, 318 occurrences of them. Someone adjusting a
container name and someone adjusting the physical band were doing visibly identical
work, though one is deployment and the other is a change of method.

**Derived quantities do not belong in any of these files.** LF_REAL and PLOAD_SCALE
are computed from data on every run. A derived number written into configuration
stops being derived and becomes a number somebody once typed — which is exactly how
a 3.8% level shift survived a repository migration unnoticed. `fingerprint()` below
covers conf/model only; derived values are recorded by the run registry, next to
the inputs they came from.
"""

import functools
import hashlib
import json
import os
import pathlib

import yaml

from dt.db import retired_names

ROOT = pathlib.Path(__file__).resolve().parents[1]
CONF = ROOT / "conf"


def _load(rel):
    p = CONF / rel
    if not p.exists():
        raise FileNotFoundError(f"missing config: {p.relative_to(ROOT).as_posix()}")
    return yaml.safe_load(p.read_text(encoding="utf-8")) or {}


@functools.cache
def model(version="v6_5"):
    """Scientific parameters for a method version."""
    return _load(f"model/{version}.yaml")


@functools.cache
def run(name="fy2024"):
    """Run parameters: regions, period, representative weeks."""
    return _load(f"run/{name}.yaml")


@functools.cache
def deploy():
    """Environment, with conf/deploy/local.yaml layered on top if present.

    Environment variables win over both. A host-specific value that has to be
    edited into a tracked file is a value that gets committed by accident.
    """
    cfg = _load("deploy/default.yaml")
    local = CONF / "deploy" / "local.yaml"
    if local.exists():
        for k, v in (yaml.safe_load(local.read_text(encoding="utf-8")) or {}).items():
            cfg[k] = {**cfg.get(k, {}), **v} if isinstance(v, dict) else v
    db = cfg.setdefault("database", {})
    if os.environ.get("DT_DB_CONTAINER"):
        db["container"] = os.environ["DT_DB_CONTAINER"]
    if os.environ.get("DT_DSN"):
        db["dsn"] = os.environ["DT_DSN"]
    # The files name the container and the database by their pgdt names; a caller gets the names they carry on the host today.
    for key in ("container", "name"):
        if db.get(key):
            db[key] = retired_names.live(db[key])
    return cfg


def regions(name="fy2024"):
    """Region order. TEPCO first — it is the calibration basis for the rest."""
    return list(run(name)["regions"])


def representative_week(region, name="fy2024"):
    rw = run(name)["representative_week"]
    return rw.get(region, rw["default"])


def fingerprint(version="v6_5"):
    """Digest of the scientific parameters, for the run registry.

    Only conf/model is covered. Deployment does not change an answer, and run
    selection is recorded explicitly rather than hashed, so that two runs over
    different regions are visibly different rather than merely unequal.
    """
    blob = json.dumps(model(version), sort_keys=True, ensure_ascii=False)
    return {
        "model_version": version,
        "model_sha256": hashlib.sha256(blob.encode()).hexdigest()[:16],
    }
