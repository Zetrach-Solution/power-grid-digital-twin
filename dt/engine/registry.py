"""The engine registry (decision 0034, Zetrach-Solution/power-grid-dt-history#792): one entry per engine in `conf/model/engines/<id>.yaml`.

Why a subfolder and not keys in `conf/model/<version>.yaml`: the run fingerprint hashes the whole of that file (`dt.config.fingerprint`), so adding registry keys there would change
every run's `model_sha256`. The scientific parameters stay where they are; the registry, one folder down, names the engine, its class and its aliases. The fingerprint reads
only `conf/model/<version>.yaml`, and a test holds that.

An entry has:
    id            the engine's id, equal to the file name; the class attribute `engine_id` of its entry point must equal it
    entry_point   "package.module:Class", a `BaseEngine` subclass
    module        the estimation package the entry runs (what a run record stores as its engine); it must exist, and is not imported here
    engine_class  R, S, F or W (decision 0036); the class attribute `engine_class` of the entry point must equal it
    aliases       a list of `champion` and `challenger`
    params        the scientific parameters' version under conf/model (optional)

`load()` stops on anything wrong: it never skips an entry. Exactly one entry is the champion (the champion is one national method by default; a per-area champion is not
a field here).
"""

import importlib
import importlib.util
import pathlib

import yaml

from dt.engine.interface import ENGINE_CLASSES, BaseEngine

ROOT = pathlib.Path(__file__).resolve().parents[2]
ENGINES_DIR = ROOT / "conf" / "model" / "engines"
ALIASES = ("champion", "challenger")
FIELDS = {"id", "entry_point", "module", "engine_class", "aliases", "params", "description"}


class RegistryError(Exception):
    pass


def load_entry_class(entry_point):
    module, _, name = entry_point.partition(":")
    if not module or not name:
        raise RegistryError(f"entry point {entry_point!r} is not 'package.module:Class'")
    try:
        return getattr(importlib.import_module(module), name)
    except (ImportError, AttributeError) as e:
        raise RegistryError(f"entry point {entry_point!r} does not import: {e}") from e


def _entry(path):
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict):
        raise RegistryError(f"{path.name}: not a mapping")
    unknown = set(doc) - FIELDS
    if unknown:
        raise RegistryError(f"{path.name}: unknown fields {sorted(unknown)}")
    for field in ("id", "entry_point", "module", "engine_class", "aliases"):
        if field not in doc:
            raise RegistryError(f"{path.name}: missing {field}")
    if doc["id"] != path.stem:
        raise RegistryError(f"{path.name}: id {doc['id']!r} is not the file name")
    if doc["engine_class"] not in ENGINE_CLASSES:
        raise RegistryError(
            f"{path.name}: engine_class {doc['engine_class']!r} is not one of {ENGINE_CLASSES}"
        )
    aliases = doc["aliases"]
    if (
        not isinstance(aliases, list)
        or not aliases
        or set(aliases) - set(ALIASES)
        or len(set(aliases)) != len(aliases)
    ):
        raise RegistryError(
            f"{path.name}: aliases must be a non-empty list drawn from {ALIASES}, no repeats"
        )
    if "champion" in aliases and "challenger" in aliases:
        raise RegistryError(f"{path.name}: an engine is the champion or a challenger, not both")
    if importlib.util.find_spec(doc["module"]) is None:
        raise RegistryError(f"{path.name}: module {doc['module']!r} does not exist")
    cls = load_entry_class(doc["entry_point"])
    if not (isinstance(cls, type) and issubclass(cls, BaseEngine)):
        raise RegistryError(f"{path.name}: {doc['entry_point']} is not a BaseEngine subclass")
    if cls.engine_id != doc["id"] or cls.engine_class != doc["engine_class"]:
        raise RegistryError(
            f"{path.name}: the class says engine_id {cls.engine_id!r} and engine_class {cls.engine_class!r}, the entry says {doc['id']!r} and {doc['engine_class']!r}"
        )
    return {**doc, "cls": cls, "path": path}


def load(directory=None):
    """Every registered engine, in id order. At least one, exactly one champion."""
    folder = pathlib.Path(directory) if directory else ENGINES_DIR
    paths = sorted(folder.glob("*.yaml"))
    if not paths:
        raise RegistryError(
            f"no engine is registered in {folder}: an empty registry is a failure, not an empty set"
        )
    entries = [_entry(p) for p in paths]
    champions = [e["id"] for e in entries if "champion" in e["aliases"]]
    if len(champions) != 1:
        raise RegistryError(f"exactly one engine must be the champion, found {champions}")
    return entries


def champion(entries=None):
    entries = load() if entries is None else entries
    return next(e for e in entries if "champion" in e["aliases"])


def challengers(entries=None):
    entries = load() if entries is None else entries
    return [e for e in entries if "challenger" in e["aliases"]]


def create(entry, **kwargs):
    """A new, unfitted engine of this entry."""
    return entry["cls"](**kwargs)
