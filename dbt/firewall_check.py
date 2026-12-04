"""The validation firewall's second line for dbt (IWA-123, Reviewer's requirement on #164).

The charter limits what dbt writes; this limits what it reads. A table that dbt materialises from a
FORBIDDEN source is invisible to C32 (it follows pg_depend), and to C17 unless a table the estimating side
reads names the model as its producer ("dbt:<model>"; C17 then resolves the model's sources through
source_documents below). The first
line is the database role (dbt/README.md, dbt/grants.yml: SELECT on the declared sources and nothing
else); this is the second: nothing in the project may name a relation the estimating side may not read.

Forbidden here: every table in firewall_scope.FORBIDDEN, every table of the `validation` and
`proprietary` schemas (except the ones firewall_scope.NOT_TRUTH clears: validation.station_key_map is a
name bridge with no measured values), and `raw_data.occto_area_demand`, which FORBIDDEN names.

Three views of the same project, because each misses something the others see:
  - check_sources(): the tables declared in models/sources.yml, models/sources_inputs.yml and models/published/*.yml;
  - check_sql(): every identifier in the .sql files (a model that hard-codes `validation.x` without
    source() never shows in sources.yml);
  - check_manifest(): dbt's manifest.json, after `dbt parse`: each source's schema and identifier, each
    node's raw code, and its depends_on.

Run:  python dbt/firewall_check.py [path/to/manifest.json]
Exit 0 when clean, 1 with every offending relation named.
"""
import json
import pathlib
import re
import sys

import yaml

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
from governance import firewall_scope as _fw  # noqa: E402

FORBIDDEN_SCHEMAS = {"validation", "proprietary"}
# Every file that declares sources. A check that read only one of them would be blind to the other (#1585), so both are named here and a test
# fails if a third file of sources appears under models/ without being added.
SOURCE_FILES = ("sources.yml", "sources_inputs.yml")
# The published datasets (decision 0049): one file per dataset under models/published, each a source in schema pub of the publication database.
# dbt never connects there and no model reads them, but they are checked like every other declared source.
PUBLISHED_DIR = "published"


def source_documents(dbt_dir=HERE):
    """(label, parsed YAML) for every file that declares sources: the two files above and each file of models/published."""
    models = pathlib.Path(dbt_dir) / "models"
    paths = [models / name for name in SOURCE_FILES] + sorted((models / PUBLISHED_DIR).glob("*.yml"))
    return [(p.relative_to(models).as_posix(), yaml.safe_load(p.read_text(encoding="utf-8"))) for p in paths]


def forbidden_reason(relation):
    """Why `schema.table` may not appear in the dbt project, or None."""
    rel = relation.lower().strip('"')
    if rel in _fw.NOT_TRUTH:
        return None
    if rel in _fw.FORBIDDEN:
        return f"FORBIDDEN table ({_fw.FORBIDDEN[rel]})"
    schema = rel.split(".", 1)[0]
    if schema in FORBIDDEN_SCHEMAS:
        return f"table in the {schema} schema, which dbt has no grant on"
    return None


def _scan_text(text):
    """Every `schema.table` the text names that is forbidden, as (relation, reason)."""
    found = []
    for m in re.finditer(r"\b([a-z_][a-z0-9_]*)\s*\.\s*\"?([a-z_][a-z0-9_]*)\"?", text, re.I):
        rel = f"{m.group(1)}.{m.group(2)}".lower()
        why = forbidden_reason(rel)
        if why:
            found.append((rel, why))
    return found


def check_sources(dbt_dir=HERE):
    problems = []
    for name, doc in source_documents(dbt_dir):
        for src in doc.get("sources") or []:
            schema = src.get("schema") or src["name"]
            for tbl in src.get("tables") or []:
                why = forbidden_reason(f"{schema}.{tbl.get('identifier') or tbl['name']}")
                if why:
                    problems.append(f"{name}: {schema}.{tbl['name']}: {why}")
    return problems


def check_sql(dbt_dir=HERE):
    problems = []
    for f in sorted(pathlib.Path(dbt_dir).rglob("*.sql")):
        if any(part in {".venv", "target", "dbt_packages"} for part in f.parts):
            continue
        for rel, why in _scan_text(f.read_text(encoding="utf-8")):
            problems.append(f"{f.relative_to(dbt_dir).as_posix()}: {rel}: {why}")
    return problems


def check_manifest(manifest):
    """`manifest` is the parsed manifest.json (a dict)."""
    problems = []
    for uid, s in (manifest.get("sources") or {}).items():
        rel = f"{s.get('schema')}.{s.get('identifier') or s.get('name')}"
        why = forbidden_reason(rel)
        if why:
            problems.append(f"manifest source {uid}: {rel}: {why}")
    for uid, n in (manifest.get("nodes") or {}).items():
        for rel, why in _scan_text(n.get("raw_code") or n.get("raw_sql") or ""):
            problems.append(f"manifest node {uid}: {rel}: {why}")
        for dep in (n.get("depends_on") or {}).get("nodes") or []:
            dn = (manifest.get("nodes") or {}).get(dep) or (manifest.get("sources") or {}).get(dep) or {}
            rel = f"{dn.get('schema')}.{dn.get('identifier') or dn.get('alias') or dn.get('name')}"
            why = forbidden_reason(rel)
            if why:
                problems.append(f"manifest node {uid} depends on {dep}: {rel}: {why}")
    return problems


def check_all(dbt_dir=HERE, manifest=None):
    problems = check_sources(dbt_dir) + check_sql(dbt_dir)
    if manifest is not None:
        problems += check_manifest(manifest)
    return problems


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    manifest = json.loads(pathlib.Path(argv[0]).read_text(encoding="utf-8")) if argv else None
    problems = check_all(HERE, manifest)
    for p in problems:
        print("FIREWALL", p)
    print(f"dbt firewall check: {len(problems)} problem(s)" + ("" if manifest is None else " (manifest included)"))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
