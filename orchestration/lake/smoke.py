"""The smoke test that decides whether decision 0060 (Apache Iceberg, Apache Polaris, SeaweedFS, PyIceberg writes, DuckDB reads) is accepted.

    .venv/bin/python -c "from orchestration.lake.smoke import main; raise SystemExit(main())"

One line per check (`ok` or `FAIL`, the check's id and what it saw), then a last line `failures: <n>`; the exit status is 1 when n is not 0.
The checks are the rows of `CHECKS`, the one table. Settings come from the environment (see bootstrap.py), plus:

    LAKE_PIPELINE_CREDENTIALS_FILE   JSON with client_id and client_secret of the pipelines principal (written by bootstrap.py)

A throwaway namespace `smoke_<utc>` holds every table the checks make and is dropped at the end. Importing this module does nothing.
"""
from __future__ import annotations

import json
import os
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from string import Template

_AT_SNAPSHOT = Template('SELECT count(*) FROM lake."$namespace"."duck" AT (VERSION => $snapshot)')
BUCKET = "pgdt-lake"
CATALOG = "pgdt"
NONCURRENT_DAYS = 7


@dataclass
class Ctx:
    catalog: object
    namespace: str
    s3: object
    endpoint: str
    polaris_uri: str
    token: str
    static_key: str
    tables: list = field(default_factory=list)

    def ident(self, name: str) -> str:
        self.tables.append(f"{self.namespace}.{name}")
        return self.tables[-1]


def _rows(ids, text):
    import pyarrow as pa

    return pa.table({"id": pa.array(ids, pa.int64()), "v": pa.array([text] * len(ids), pa.string())})


def _fresh(ctx: Ctx, name: str):
    import pyarrow as pa

    schema = pa.schema([pa.field("id", pa.int64()), pa.field("v", pa.string())])
    return ctx.catalog.create_table(ctx.ident(name), schema=schema)


def _count(table, **scan) -> int:
    return table.scan(**scan).to_arrow().num_rows


def check_crud(ctx: Ctx) -> str:
    from pyiceberg.expressions import EqualTo

    t = _fresh(ctx, "crud")
    t.append(_rows([1, 2, 3], "a"))
    t.overwrite(_rows([1], "b"), overwrite_filter=EqualTo("id", 1))
    got = {r["id"]: r["v"] for r in t.scan().to_arrow().to_pylist()}
    assert got == {1: "b", 2: "a", 3: "a"}, f"rows after overwrite: {got}"
    return "create, append, overwrite with a filter: 3 rows, id 1 replaced"


def check_tag(ctx: Ctx) -> str:
    t = _fresh(ctx, "tag")
    t.append(_rows([1, 2], "a"))
    t.manage_snapshots().create_tag(t.current_snapshot().snapshot_id, "release").commit()
    t.append(_rows([3], "a"))
    t = ctx.catalog.load_table(f"{ctx.namespace}.tag")
    ref = t.snapshot_by_name("release")
    assert ref is not None, "the tag is not on the table"
    tagged, now = _count(t, snapshot_id=ref.snapshot_id), _count(t)
    assert (tagged, now) == (2, 3), f"tag reads {tagged} rows, main {now}"
    return "tag read back: 2 rows, main has 3"


def check_branch(ctx: Ctx) -> str:
    t = _fresh(ctx, "branch")
    t.append(_rows([1], "a"))
    t.manage_snapshots().create_branch(t.current_snapshot().snapshot_id, "work").commit()
    t = ctx.catalog.load_table(f"{ctx.namespace}.branch")
    t.append(_rows([2, 3], "a"), branch="work")
    t = ctx.catalog.load_table(f"{ctx.namespace}.branch")
    assert _count(t) == 1, "main changed when the branch was written"
    manage = t.manage_snapshots()
    assert hasattr(manage, "fast_forward_branch"), "this PyIceberg has no fast_forward_branch"
    manage.fast_forward_branch("main", "work").commit()
    t = ctx.catalog.load_table(f"{ctx.namespace}.branch")
    assert _count(t) == 3, f"main has {_count(t)} rows after the fast forward"
    return "branch written, main unchanged (1 row), then fast-forwarded (3 rows)"


def check_duckdb(ctx: Ctx) -> str:
    import duckdb

    t = _fresh(ctx, "duck")
    t.append(_rows([1, 2], "a"))
    first = t.current_snapshot().snapshot_id
    t.append(_rows([3], "a"))
    con = duckdb.connect()
    con.execute("INSTALL iceberg")
    con.execute("LOAD iceberg")
    con.execute("CREATE SECRET lake_catalog (TYPE iceberg, TOKEN ?)", [ctx.token])
    con.execute(f"ATTACH '{CATALOG}' AS lake (TYPE iceberg, ENDPOINT ?, SECRET lake_catalog)", [f"{ctx.polaris_uri}/api/catalog"])
    # DuckDB binds no identifier and no AT clause; both parts are made here (smoke_<utc>, an int), never read from outside
    query = _AT_SNAPSHOT.substitute(namespace=ctx.namespace, snapshot=int(first))
    n = con.execute(query).fetchone()[0]
    assert n == 2, f"DuckDB read {n} rows at snapshot {first}, expected 2"
    return f"DuckDB attached the catalog and read snapshot {first}: 2 rows (the table has 3)"


def check_conditional_put(ctx: Ctx) -> str:
    from botocore.exceptions import ClientError

    key = f"{ctx.namespace}/conditional-put"
    ctx.s3.put_object(Bucket=BUCKET, Key=key, Body=b"one", IfNoneMatch="*")
    try:
        ctx.s3.put_object(Bucket=BUCKET, Key=key, Body=b"two", IfNoneMatch="*")
    except ClientError as e:
        code = e.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
        assert code in (409, 412), f"the second put was refused with status {code}, not 412 or 409"
        return f"a create-only PUT to an existing key was refused ({code})"
    raise AssertionError("a create-only PUT to an existing key was accepted")


def check_lifecycle(ctx: Ctx) -> str:
    rules = ctx.s3.get_bucket_lifecycle_configuration(Bucket=BUCKET).get("Rules", [])
    ok = [r for r in rules if r.get("Status") == "Enabled"
          and r.get("NoncurrentVersionExpiration", {}).get("NoncurrentDays") == NONCURRENT_DAYS]
    assert ok, f"no enabled rule expires noncurrent versions after {NONCURRENT_DAYS} days"
    return f"rule {ok[0].get('ID')}: noncurrent versions expire after {NONCURRENT_DAYS} days"


def check_sts(ctx: Ctx) -> str:
    t = _fresh(ctx, "sts")
    props = t.io.properties
    key, token = props.get("s3.access-key-id"), props.get("s3.session-token")
    assert key, "the catalog vended no S3 credentials"
    assert key != ctx.static_key, "the client holds the static key"
    assert token, "the vended credentials carry no session token"
    return "the client holds temporary credentials with a session token, not the static key"


# The one table of checks: (id, function, what it shows). Order is the order of the lines.
CHECKS: tuple[tuple[str, Callable[[Ctx], str], str], ...] = (
    ("a_crud", check_crud, "PyIceberg through the REST catalog: create a table, append, overwrite with a filter"),
    ("b_tag", check_tag, "tag a snapshot and read it back by the tag"),
    ("c_branch", check_branch, "branch, append to the branch, main unchanged, fast-forward, main has the rows"),
    ("d_duckdb", check_duckdb, "DuckDB attaches the catalog and reads by snapshot id"),
    ("e_conditional_put", check_conditional_put, "a create-only conditional PUT to an existing key is refused by SeaweedFS"),
    ("f_lifecycle", check_lifecycle, "the noncurrent-version rule is present on the bucket"),
    ("g_sts", check_sts, "the client received temporary credentials from STS, not the static key"),
)


def _env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise SystemExit(f"smoke: set {name} (RUNBOOK.md, \"Lake services on ESI development\")")
    return value


def connect() -> Ctx:
    import boto3
    import requests
    from botocore.config import Config
    from pyiceberg.catalog import load_catalog

    uri = _env("LAKE_POLARIS_URI").rstrip("/")
    with open(_env("LAKE_PIPELINE_CREDENTIALS_FILE"), encoding="utf-8") as f:
        creds = json.load(f)
    r = requests.post(f"{uri}/api/catalog/v1/oauth/tokens", timeout=30, data={
        "grant_type": "client_credentials", "client_id": creds["client_id"],
        "client_secret": creds["client_secret"], "scope": "PRINCIPAL_ROLE:ALL"})
    r.raise_for_status()
    catalog = load_catalog(CATALOG, **{
        "type": "rest", "uri": f"{uri}/api/catalog", "warehouse": CATALOG,
        "credential": f"{creds['client_id']}:{creds['client_secret']}", "scope": "PRINCIPAL_ROLE:ALL",
        "header.X-Iceberg-Access-Delegation": "vended-credentials"})
    static = _env("LAKE_S3_ACCESS_KEY")
    s3 = boto3.client("s3", endpoint_url=_env("LAKE_S3_ENDPOINT"), aws_access_key_id=static,
                      aws_secret_access_key=_env("LAKE_S3_SECRET_KEY"), region_name="us-east-1",
                      config=Config(s3={"addressing_style": "path"}))
    stamp = datetime.now(UTC).strftime("%Y%m%dt%H%M%S")
    return Ctx(catalog, f"smoke_{stamp}", s3, _env("LAKE_S3_ENDPOINT"), uri, r.json()["access_token"], static)


def cleanup(ctx: Ctx) -> None:
    for ident in ctx.tables:
        try:
            ctx.catalog.drop_table(ident)
        except Exception:
            pass
    try:
        ctx.catalog.drop_namespace(ctx.namespace)
    except Exception as e:
        print(f"warn  cleanup: namespace {ctx.namespace} not dropped: {e}")
    try:
        ctx.s3.delete_object(Bucket=BUCKET, Key=f"{ctx.namespace}/conditional-put")
    except Exception:
        pass


def run(ctx: Ctx, checks=CHECKS) -> int:
    failures = 0
    ctx.catalog.create_namespace(ctx.namespace)
    try:
        for cid, fn, _what in checks:
            try:
                print(f"ok    {cid}: {fn(ctx)}")
            except Exception as e:  # a failing check is a line, not a crash
                failures += 1
                print(f"FAIL  {cid}: {type(e).__name__}: {e}")
    finally:
        cleanup(ctx)
    return failures


def main() -> int:
    failures = run(connect())
    print(f"failures: {failures}")
    return 1 if failures else 0
