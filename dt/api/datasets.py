"""The published datasets, as dbt's manifest defines them: what the Data page lists and the dataset files are built from.

Layer: serve. Single source: the dataset definition (decision 0049, row "Dataset definition"), which is dbt: a source entry in
dbt/models/published/<dataset>.yml, its columns and its `meta.dataset` block, read here from the manifest.json that `dbt parse` writes. Nothing
about a dataset is written in this module or in the page; a dataset that the manifest marks `published: true` is listed, and one it does not is not.

Where the manifest is: PGDT_DBT_MANIFEST, else dbt/target/manifest.json in this working tree. A missing manifest means the catalogue is not switched
on (the routes answer 503). The API image carries the manifest cut to its published sources (`published_manifest`, written by
conf/deploy/build_bundle.py from a `dbt parse` of the tagged checkout), which this module reads the same way.
A published definition that lacks a required field, or names a value this module does not know, stops the whole catalogue
with DefinitionError rather than serving the rest: a definition is a build input, and a broken one is a build failure (tests/unit/test_api_datasets.py
runs every real definition through `definition`).

The title and the one-line summary are copy rows (`<copy>, title` and `<copy>, summary`, where `copy` is `stem.row prefix`, as pub.product_copy keys a
row: docs/product/copy/workbench.md) because the language rule keeps
Japanese interface text in the copy files. Period and areas are declared as a rule (`hours`, `fiscal_year`, `built`; `register`) and counted from the
built file by dt/api/dataset_export.py, never typed. There is no dataset version here: the rule of decision 0049 needs a recorded first version and a
record of named corrections, and neither exists yet, so nothing is shown rather than a typed number.
"""

import json
import os
import pathlib
import re
import threading
from dataclasses import dataclass
from typing import Any

from dt.core import disclosure_rules as rules

REPO = pathlib.Path(__file__).resolve().parents[2]
MANIFEST_ENV = "PGDT_DBT_MANIFEST"
DEFAULT_MANIFEST = REPO / "dbt" / "target" / "manifest.json"

GROUPS = ("estimate", "measured", "register_grid", "mesh")  # the page's group order
GRAINS = ("station_hour", "station_year", "station")
PERIODS = ("hours", "fiscal_year", "built")
AREAS = ("register",)
SHAPES = ("hourly_series", "table", "headroom")
VARIABLES = (
    "net",
    "pv",
    "demand",
)  # an hourly_series dataset's variable: the API's names (dt/api/store.py SERIES_COLUMN)
CSV_PACKAGING = ("file", "zip_by_area")
TYPES = ("text", "real", "integer", "boolean", "date", "timestamp with time zone")
REQUIRED = (
    "id",
    "order",
    "group",
    "copy",
    "grain",
    "period",
    "areas",
    "shape",
    "disclosure_grain",
    "csv",
    "file_notes",
)
SERVED_FROM = "pgdt_pub"
IDENTIFIER = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")
COPY_KEY = re.compile(r"^[a-z][a-z-]*\.[^{}\n]{1,120}$")  # stem.row, as pub.product_copy keys a row


class DefinitionError(ValueError):
    """A published dataset definition in the manifest is incomplete or names a value this module does not know."""


@dataclass(frozen=True)
class Column:
    name: str
    description: str
    data_type: str
    unit: str | None
    source: str  # the table column it is read from (`meta.from`; the name itself when absent)


@dataclass(frozen=True)
class Dataset:
    id: str
    order: int
    group: str
    copy: str
    description: str
    unit: str | None
    grain: str
    period: str
    areas: str
    shape: str
    table: str  # the pgdt_pub table the source entry names (its identifier)
    variable: str | None
    order_by: tuple[str, ...]
    disclosure_grain: str
    csv: str
    file_notes: tuple[str, ...]
    columns: tuple[Column, ...]

    @property
    def column_names(self) -> tuple[str, ...]:
        return tuple(c.name for c in self.columns)


def _meta(node: dict[str, Any]) -> dict[str, Any]:
    return (node.get("config") or {}).get("meta") or node.get("meta") or {}


def definition(node: dict[str, Any]) -> Dataset | None:
    """The dataset a manifest source entry defines, None when it defines none or is not published. Raises DefinitionError for a broken one."""
    d = _meta(node).get("dataset")
    if not isinstance(d, dict) or d.get("published") is not True:
        return None
    where = node.get("unique_id") or node.get("name") or "?"
    missing = [k for k in REQUIRED if k not in d]
    if missing:
        raise DefinitionError(f"{where}: meta.dataset lacks {missing}")
    if (node.get("source_meta") or {}).get("served_from") != SERVED_FROM or node.get(
        "schema"
    ) != "pub":
        raise DefinitionError(
            f"{where}: a published dataset is a source in schema pub of {SERVED_FROM} (source meta served_from)"
        )
    checks = (
        ("id", IDENTIFIER.match(str(d["id"])) is not None),
        ("group", d["group"] in GROUPS),
        ("grain", d["grain"] in GRAINS),
        ("period", d["period"] in PERIODS),
        ("areas", d["areas"] in AREAS),
        ("shape", d["shape"] in SHAPES),
        ("disclosure_grain", d["disclosure_grain"] in rules.GRAINS),
        ("csv", d["csv"] in CSV_PACKAGING),
        ("order", isinstance(d["order"], int) and not isinstance(d["order"], bool)),
        ("copy", isinstance(d["copy"], str) and COPY_KEY.match(d["copy"] + ", title") is not None),
        ("unit", d.get("unit") is None or isinstance(d.get("unit"), str)),
        (
            "file_notes",
            isinstance(d["file_notes"], list)
            and all(isinstance(k, str) and COPY_KEY.match(k) for k in d["file_notes"]),
        ),
        (
            "variable",
            (d.get("variable") in VARIABLES)
            if d["shape"] == "hourly_series"
            else d.get("variable") is None,
        ),
        ("csv for the shape", d["csv"] == "zip_by_area" if d["shape"] == "hourly_series" else True),
    )
    bad = [name for name, ok in checks if not ok]
    if bad:
        raise DefinitionError(f"{where}: meta.dataset has a value this API does not know for {bad}")
    columns = []
    for name, c in (node.get("columns") or {}).items():
        cm = _meta(c)
        if (
            not IDENTIFIER.match(name)
            or not (c.get("description") or "").strip()
            or c.get("data_type") not in TYPES
        ):
            raise DefinitionError(
                f"{where}: column {name!r} needs a plain name, a description and a data_type of {TYPES}"
            )
        source = cm.get("from") or name
        if not IDENTIFIER.match(str(source)):
            raise DefinitionError(
                f"{where}: column {name!r} reads from {source!r}, which is not a plain column name"
            )
        columns.append(
            Column(name, c["description"].strip(), c["data_type"], cm.get("unit"), source)
        )
    if not columns:
        raise DefinitionError(f"{where}: a published dataset declares its columns")
    table = node.get("identifier") or node.get("name")
    order_by = tuple(d.get("order_by") or ())
    if not IDENTIFIER.match(str(table)) or not all(IDENTIFIER.match(str(c)) for c in order_by):
        raise DefinitionError(f"{where}: the identifier and order_by are plain names")
    if d["shape"] == "table" and not order_by:
        raise DefinitionError(
            f"{where}: a table dataset names its order (order_by), so the file's row order is fixed"
        )
    return Dataset(
        id=d["id"],
        order=d["order"],
        group=d["group"],
        copy=d["copy"].strip(),
        description=(node.get("description") or "").strip(),
        unit=d.get("unit"),
        grain=d["grain"],
        period=d["period"],
        areas=d["areas"],
        shape=d["shape"],
        table=str(table),
        variable=d.get("variable"),
        order_by=order_by,
        disclosure_grain=d["disclosure_grain"],
        csv=d["csv"],
        file_notes=tuple(d["file_notes"]),
        columns=tuple(columns),
    )


def published(manifest: dict[str, Any]) -> list[Dataset]:
    """Every published dataset of the manifest, in the page's order (group, then the declared order, then the id). Raises DefinitionError for a
    broken definition and for two definitions with one id."""
    found = [
        d
        for node in (manifest.get("sources") or {}).values()
        if (d := definition(node)) is not None
    ]
    ids = [d.id for d in found]
    if len(ids) != len(set(ids)):
        raise DefinitionError(
            f"two published datasets share an id: {sorted(i for i in ids if ids.count(i) > 1)}"
        )
    return sorted(found, key=lambda d: (GROUPS.index(d.group), d.order, d.id))


def published_manifest(manifest: dict[str, Any]) -> dict[str, Any]:
    """The manifest cut to what this module reads: dbt's version stamp and the source entries of the published datasets, nothing else (no model,
    no SQL, no other source). Every published definition is checked first, so a broken one stops the cut as it would stop the catalogue."""
    if not published(manifest):
        raise DefinitionError("the manifest defines no published dataset")
    stamp = {
        k: v
        for k, v in (manifest.get("metadata") or {}).items()
        if k in ("dbt_schema_version", "dbt_version", "generated_at")
    }
    sources = {
        k: node
        for k, node in (manifest.get("sources") or {}).items()
        if definition(node) is not None
    }
    return {"metadata": stamp, "sources": sources}


def manifest_path(env: Any = None) -> pathlib.Path:
    value = ((env if env is not None else os.environ).get(MANIFEST_ENV) or "").strip()
    return pathlib.Path(value) if value else DEFAULT_MANIFEST


_cache: dict[str, Any] = {}
_cache_lock = threading.Lock()


def load(env: Any = None) -> list[Dataset] | None:
    """The published datasets of the current manifest, or None when there is no manifest (the catalogue is not switched on). Read again when the file
    changes (its modification time and size), so a new `dbt parse` is served without a restart."""
    path = manifest_path(env)
    try:
        stat = path.stat()
    except OSError:
        return None
    stamp = (str(path), stat.st_mtime_ns, stat.st_size)
    with _cache_lock:
        if _cache.get("stamp") == stamp:
            return list(_cache["datasets"])
    found = published(json.loads(path.read_text(encoding="utf-8")))
    with _cache_lock:
        _cache.update(stamp=stamp, datasets=found)
    return list(found)


def by_id(datasets: list[Dataset], dataset_id: str) -> Dataset | None:
    return next((d for d in datasets if d.id == dataset_id), None)
