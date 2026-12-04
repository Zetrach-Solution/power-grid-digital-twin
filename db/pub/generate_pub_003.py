#!/usr/bin/env python3
"""Generate db/pub/migrate_pub_003_grants.sql from db/pub/grants.yml (what each role of the publication database may touch).

    python db/pub/generate_pub_003.py --write    # write the migration (the only mode that writes)
    python db/pub/generate_pub_003.py            # read-only: exit 1 if the committed file is not what grants.yml gives
    python db/pub/generate_pub_003.py --check    # the same, spelled out

It refuses, at generation, a relation outside the three schemas of this database, a relation of the development database's schemas, and any
privilege other than SELECT or INSERT (a pub role never updates, deletes or truncates).
"""
import argparse
import pathlib
import re
import sys

import yaml

HERE = pathlib.Path(__file__).resolve().parent
GRANTS = HERE / "grants.yml"
OUT = HERE / "migrate_pub_003_grants.sql"
VERSION = "pub_003"
SCHEMAS = ("pub", "pub_internal", "metadata", "tenancy")
FORBIDDEN_SCHEMAS = ("proprietary", "validation", "lab_data", "grid", "canonical")
NAME = re.compile(r"^[a-z][a-z0-9_]*$")


def load(era="end"):
    """era "end": the state after the latest migration (what the tests and the later migrations check). era "003": the state migrate_pub_003 was written for,
    before the tables listed under `moved` went from pub_internal to pub; the generator uses it so that migrate_pub_003 stays byte-identical."""
    g = yaml.safe_load(GRANTS.read_text(encoding="utf-8"))
    tables = g["pub_tables"]
    internal = g["pub_internal_tables"]
    moved = g["moved"]["tables"]
    added = g["added"]["tables"]
    added_metadata = g["added_metadata"]["tables"]
    assert era in ("end", "003") and moved and set(moved) <= set(tables) and not set(moved) & set(internal) and set(added) <= set(tables), (moved, added)
    if era == "003":
        tables = [t for t in tables if t not in moved and t not in added]
        internal = sorted(internal + moved)
    for names in (tables, internal):
        assert names and len(names) == len(set(names)) and all(NAME.match(t) for t in names), names
    roles = g["roles"]
    assert set(roles) == {"pub_owner", "pub_api_ro", "pub_api_internal", "pub_log_w", "pub_log_r"}, sorted(roles)
    assert set(g["absent_schemas"]) == set(FORBIDDEN_SCHEMAS), g["absent_schemas"]
    out = {}
    for role, spec in roles.items():
        unknown = set(spec) - {"login", "usage", "select", "insert"}
        assert not unknown, (role, unknown)          # no update, delete, truncate or any other privilege can be declared
        sel, ins = [], []
        for rel in spec.get("select", []):
            sel += ([f"pub.{t}" for t in tables] if rel == "pub.*" else [f"pub_internal.{t}" for t in internal] if rel == "pub_internal.*" else [rel])
        ins = list(spec.get("insert", []))
        for rel in sel + ins:
            schema, name = rel.split(".")
            assert schema in SCHEMAS and NAME.match(name), rel
            assert schema not in FORBIDDEN_SCHEMAS, rel
        for s in spec.get("usage", []):
            assert s in SCHEMAS, s
        if era == "003":                 # relations a later migration created in metadata are not in migrate_pub_003
            sel = [r for r in sel if not (r.split(".")[0] == "metadata" and r.split(".")[1] in added_metadata)]
        out[role] = {"usage": list(spec.get("usage", [])), "select": sel, "insert": ins}
    assert not out["pub_owner"]["select"] and not out["pub_owner"]["insert"]
    for api in ("pub_api_ro", "pub_api_internal"):
        assert not set(out[api]["insert"]) and "metadata.access_log" not in out[api]["select"], api
    # the member role cannot reach pub_internal at all: no usage, no relation (Lead ruling 2026-10-22)
    assert "pub_internal" not in out["pub_api_ro"]["usage"] and not [r for r in out["pub_api_ro"]["select"] if r.startswith("pub_internal.")]
    assert "pub_internal" in out["pub_api_internal"]["usage"] and set(f"pub_internal.{t}" for t in internal) <= set(out["pub_api_internal"]["select"])
    for other in ("pub_log_w", "pub_log_r"):
        assert "pub_internal" not in out[other]["usage"], other
    assert out["pub_log_w"]["insert"] == ["metadata.access_log"] and not out["pub_log_w"]["select"]
    return g, tables, internal, out


def _values(rels):
    return ", ".join(f"('{r.split('.')[0]}', '{r.split('.')[1]}')" for r in rels)


def render():
    g, tables, internal, roles = load("003")
    lines = []
    for role in ("pub_api_ro", "pub_api_internal", "pub_log_w", "pub_log_r"):
        r = roles[role]
        if r["usage"]:
            lines.append(f"GRANT USAGE ON SCHEMA {', '.join(r['usage'])} TO {role};")
        if r["select"]:
            lines.append(f"GRANT SELECT ON {', '.join(r['select'])} TO {role};")
        if r["insert"]:
            lines.append(f"GRANT INSERT ON {', '.join(r['insert'])} TO {role};")
    grants = "\n".join(lines)
    expect = []
    for role in ("pub_api_ro", "pub_api_internal", "pub_log_w", "pub_log_r"):
        r = roles[role]
        expect.append(
            f"  PERFORM pg_temp.pub_assert_role('{role}', ARRAY[{', '.join(repr(x) for x in r['select'])}]::text[], "
            f"ARRAY[{', '.join(repr(x) for x in r['insert'])}]::text[], ARRAY[{', '.join(repr(x) for x in r['usage'])}]::text[]);")
    expects = "\n".join(expect)
    absent = ", ".join(f"'{s}'" for s in g["absent_schemas"])
    return f"""-- migrate_pub_003: what each role of the publication database may touch (decision 0033, design note section 2)
--
-- GENERATED from db/pub/grants.yml by db/pub/generate_pub_003.py. Do not edit it by hand: edit grants.yml and run the generator
-- (a unit test fails if the two disagree).
--
-- pub_api_ro (the member view) reads the {len(tables)} member-safe read models of schema pub and three reference tables, and has no USAGE on pub_internal;
-- pub_api_internal (the internal view) reads those and the {len(internal)} tables of pub_internal; pub_log_w inserts into the access log and reads nothing; pub_log_r reads the log.
-- Nobody holds UPDATE, DELETE, TRUNCATE, REFERENCES or TRIGGER on anything, and pub_owner is used by migrations only.
-- It stops at its first statements if migrate_pub_001 or 002 has not run, and it ends with assertions that read the privileges back from the catalogue.
-- No transaction control. Reversal: REVOKE ALL ON ALL TABLES IN SCHEMA pub, pub_internal, metadata FROM pub_api_ro, pub_api_internal, pub_log_w, pub_log_r;
--   REVOKE ALL ON SCHEMA pub, pub_internal, metadata FROM pub_api_ro, pub_api_internal, pub_log_w, pub_log_r;  DELETE FROM metadata.schema_migrations WHERE version = '{VERSION}';

-- 0. the refusal and the preconditions
DO $$
DECLARE
  missing text;
BEGIN
  IF current_database() <> 'pgdt_pub' THEN
    RAISE EXCEPTION 'migrate_{VERSION} refuses to run in database %: it runs only in pgdt_pub', current_database();
  END IF;
  SELECT string_agg(d.s || '.' || d.t, ', ') INTO missing FROM (VALUES {_values([f"pub.{t}" for t in tables] + [f"pub_internal.{t}" for t in internal] + ["metadata.build_info", "metadata.metric_catalogue", "metadata.build_definition", "metadata.table_catalog", "metadata.access_log"])}) d(s, t)
   WHERE to_regclass(d.s || '.' || d.t) IS NULL;
  IF missing IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_{VERSION}: these tables do not exist yet (apply migrate_pub_001 and 002 first): %', missing;
  END IF;
END $$;

-- 1. nothing is open by default (repeated here from migrate_pub_001 on purpose: a restored copy does not carry the public schema's privileges,
--    and re-applying this file closes it), then the grants
REVOKE ALL ON SCHEMA public FROM PUBLIC;
REVOKE ALL ON DATABASE pgdt_pub FROM PUBLIC;
GRANT CONNECT ON DATABASE pgdt_pub TO pub_api_ro, pub_api_internal, pub_log_w, pub_log_r;
{grants}

-- 2. the assertions: what each role holds, read back from the catalogue
CREATE FUNCTION pg_temp.pub_assert_role(r text, sel text[], ins text[], usg text[]) RETURNS void LANGUAGE plpgsql AS $f$
DECLARE
  got text[];
  want text[];
  bad text;
BEGIN
  -- SELECT (on the table or on any column of it) on exactly the declared relations, in every schema of this database
  SELECT coalesce(array_agg(n.nspname || '.' || c.relname ORDER BY (n.nspname || '.' || c.relname) COLLATE "C"), '{{}}') INTO got
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname IN ('pub', 'pub_internal', 'metadata', 'tenancy') AND c.relkind IN ('r', 'p', 'v', 'm', 'f') AND has_any_column_privilege(r, c.oid, 'SELECT');
  SELECT coalesce(array_agg(x ORDER BY x COLLATE "C"), '{{}}') INTO want FROM unnest(sel) x;
  IF got IS DISTINCT FROM want THEN
    RAISE EXCEPTION 'migrate_{VERSION}: % can read % but grants.yml declares %', r, got, want;
  END IF;
  -- INSERT on exactly the declared relations
  SELECT coalesce(array_agg(n.nspname || '.' || c.relname ORDER BY (n.nspname || '.' || c.relname) COLLATE "C"), '{{}}') INTO got
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname IN ('pub', 'pub_internal', 'metadata', 'tenancy') AND c.relkind IN ('r', 'p') AND has_any_column_privilege(r, c.oid, 'INSERT');
  SELECT coalesce(array_agg(x ORDER BY x COLLATE "C"), '{{}}') INTO want FROM unnest(ins) x;
  IF got IS DISTINCT FROM want THEN
    RAISE EXCEPTION 'migrate_{VERSION}: % can insert into % but grants.yml declares %', r, got, want;
  END IF;
  -- nothing else is writable
  SELECT string_agg(n.nspname || '.' || c.relname, ', ') INTO bad
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname IN ('pub', 'pub_internal', 'metadata', 'tenancy') AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
     AND (has_table_privilege(r, c.oid, 'UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER') OR has_any_column_privilege(r, c.oid, 'UPDATE,REFERENCES'));
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'migrate_{VERSION}: % can update, delete or truncate: %', r, bad;
  END IF;
  -- USAGE on exactly the declared schemas, and CREATE on none
  SELECT coalesce(array_agg(nspname ORDER BY nspname COLLATE "C"), '{{}}') INTO got FROM pg_namespace
   WHERE nspname IN ('pub', 'pub_internal', 'metadata', 'tenancy', 'public') AND has_schema_privilege(r, nspname, 'USAGE');
  SELECT coalesce(array_agg(x ORDER BY x COLLATE "C"), '{{}}') INTO want FROM unnest(usg) x;
  IF got IS DISTINCT FROM want THEN
    RAISE EXCEPTION 'migrate_{VERSION}: % has USAGE on % but grants.yml declares %', r, got, want;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_namespace WHERE nspname IN ('pub', 'pub_internal', 'metadata', 'tenancy', 'public') AND has_schema_privilege(r, nspname, 'CREATE')) THEN
    RAISE EXCEPTION 'migrate_{VERSION}: % can create objects in a schema', r;
  END IF;
END $f$;

DO $$
BEGIN
{expects}
  -- the tenancy seam is closed to every service role
  IF has_table_privilege('pub_api_ro', 'tenancy.tenant', 'SELECT') OR has_schema_privilege('pub_log_w', 'tenancy', 'USAGE') THEN
    RAISE EXCEPTION 'migrate_{VERSION}: a service role can reach the tenancy schema';
  END IF;
  -- the development database's schemas are absent from this database
  IF EXISTS (SELECT 1 FROM pg_namespace WHERE nspname IN ({absent})) THEN
    RAISE EXCEPTION 'migrate_{VERSION}: this database holds a schema of the development database';
  END IF;
END $$;
"""


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Generate db/pub/migrate_pub_003_grants.sql from db/pub/grants.yml. Read-only unless --write is given.")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--write", action="store_true", help="write the migration (the only mode that writes)")
    mode.add_argument("--check", action="store_true", help="exit 1 if the committed file is not what grants.yml gives (the default)")
    args = ap.parse_args(argv)
    text = render()
    if args.write:
        OUT.write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {OUT.as_posix()}")
        return 0
    current = OUT.read_text(encoding="utf-8") if OUT.exists() else None
    if current != text:
        print(f"{OUT.name} is not what grants.yml gives: run python db/pub/generate_pub_003.py --write")
        return 1
    print(f"{OUT.name} matches grants.yml")
    return 0


if __name__ == "__main__":
    sys.exit(main())
