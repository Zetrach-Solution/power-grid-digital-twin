"""Bootstrap the lake services of decision 0060 on ESI development. Idempotent: every step looks first and leaves what it finds.

    .venv/bin/python -c "from orchestration.lake.bootstrap import main; raise SystemExit(main())"

Settings come from the environment, which RUNBOOK.md ("Lake services on ESI development") fills from the env file outside the repository; nothing
secret is read from, or written to, the tree:

    LAKE_S3_ENDPOINT          SeaweedFS S3 API, e.g. http://127.0.0.1:8333
    LAKE_S3_ACCESS_KEY, LAKE_S3_SECRET_KEY   the static admin key
    LAKE_POLARIS_URI          e.g. http://127.0.0.1:8181
    POLARIS_ROOT_CLIENT_ID, POLARIS_ROOT_CLIENT_SECRET   the realm's root credentials
    LAKE_PG_ADMIN_DSN         optional: a libpq DSN of the development Postgres; makes the database `polaris` when it is absent
    LAKE_PIPELINE_CREDENTIALS_FILE   where a newly made principal's client id and secret are written (0600); never printed

Importing this module does nothing: the work is in `main()`.
"""
from __future__ import annotations

import json
import os

BUCKET = "pgdt-lake"
CATALOG = "pgdt"
NAMESPACES = ("bronze", "engine_input", "engine_output", "evaluation", "scenario")
PRINCIPAL = "pipelines"
PRINCIPAL_ROLE = "pipelines"
CATALOG_ROLE = "pipelines_rw"
NONCURRENT_DAYS = 7
LIFECYCLE_RULE_ID = "expire-noncurrent-versions"
POLARIS_DATABASE = "polaris"


def env(name: str, default: str | None = None) -> str:
    value = os.environ.get(name, default)
    if value is None or value == "":
        raise SystemExit(f"bootstrap: set {name} (RUNBOOK.md, \"Lake services on ESI development\")")
    return value


def s3_client():
    import boto3  # imported here: the module itself must import without side effects
    from botocore.config import Config

    return boto3.client(
        "s3",
        endpoint_url=env("LAKE_S3_ENDPOINT"),
        aws_access_key_id=env("LAKE_S3_ACCESS_KEY"),
        aws_secret_access_key=env("LAKE_S3_SECRET_KEY"),
        region_name="us-east-1",
        config=Config(s3={"addressing_style": "path"}),
    )


def lifecycle_rule() -> dict:
    return {
        "ID": LIFECYCLE_RULE_ID,
        "Status": "Enabled",
        "Filter": {"Prefix": ""},
        "NoncurrentVersionExpiration": {"NoncurrentDays": NONCURRENT_DAYS},
    }


def ensure_bucket(s3) -> list[str]:
    from botocore.exceptions import ClientError

    done = []
    try:
        s3.head_bucket(Bucket=BUCKET)
    except ClientError:
        s3.create_bucket(Bucket=BUCKET)
        done.append(f"bucket {BUCKET} created")
    if s3.get_bucket_versioning(Bucket=BUCKET).get("Status") != "Enabled":
        s3.put_bucket_versioning(Bucket=BUCKET, VersioningConfiguration={"Status": "Enabled"})
        done.append("versioning enabled")
    try:
        rules = s3.get_bucket_lifecycle_configuration(Bucket=BUCKET).get("Rules", [])
    except ClientError:
        rules = []
    if not any(r.get("ID") == LIFECYCLE_RULE_ID and r.get("NoncurrentVersionExpiration", {}).get("NoncurrentDays") == NONCURRENT_DAYS
               for r in rules):
        rules = [r for r in rules if r.get("ID") != LIFECYCLE_RULE_ID] + [lifecycle_rule()]
        s3.put_bucket_lifecycle_configuration(Bucket=BUCKET, LifecycleConfiguration={"Rules": rules})
        done.append(f"noncurrent versions expire after {NONCURRENT_DAYS} days")
    return done


def ensure_database() -> list[str]:
    dsn = os.environ.get("LAKE_PG_ADMIN_DSN")
    if not dsn:
        return []
    import psycopg
    from psycopg import sql

    with psycopg.connect(dsn, autocommit=True) as conn:
        if conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (POLARIS_DATABASE,)).fetchone():
            return []
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(POLARIS_DATABASE)))
    return [f"database {POLARIS_DATABASE} created"]


class Polaris:
    def __init__(self, base: str, client_id: str, client_secret: str):
        import requests

        self.base = base.rstrip("/")
        self.http = requests.Session()
        r = self.http.post(
            f"{self.base}/api/catalog/v1/oauth/tokens",
            data={"grant_type": "client_credentials", "client_id": client_id, "client_secret": client_secret,
                  "scope": "PRINCIPAL_ROLE:ALL"},
            timeout=30,
        )
        r.raise_for_status()
        self.http.headers["Authorization"] = "Bearer " + r.json()["access_token"]

    def call(self, method: str, path: str, body: dict | None = None, ok=(200, 201, 204)):
        """One request; returns the response, a 409 (already there) included, anything else not in `ok` raises."""
        r = self.http.request(method, self.base + path, json=body, timeout=30)
        if r.status_code not in ok and r.status_code != 409:
            raise RuntimeError(f"{method} {path}: {r.status_code} {r.text[:300]}")
        return r


def catalog_body() -> dict:
    endpoint = env("LAKE_S3_ENDPOINT")
    internal = env("LAKE_S3_ENDPOINT_INTERNAL", "http://seaweedfs:8333")
    return {"catalog": {
        "name": CATALOG,
        "type": "INTERNAL",
        "properties": {"default-base-location": f"s3://{BUCKET}/{CATALOG}"},
        "storageConfigInfo": {
            "storageType": "S3",
            "allowedLocations": [f"s3://{BUCKET}/{CATALOG}"],
            "endpoint": endpoint,
            "endpointInternal": internal,
            "stsEndpoint": internal,
            "pathStyleAccess": True,
            "roleArn": env("LAKE_S3_ROLE_ARN", "arn:aws:iam::000000000000:role/pgdt-lake"),
        },
    }}


def ensure_polaris(p: Polaris) -> list[str]:
    done = []
    if p.call("POST", "/api/management/v1/catalogs", catalog_body()).status_code != 409:
        done.append(f"catalog {CATALOG} created")
    for ns in NAMESPACES:
        if p.call("POST", f"/api/catalog/v1/{CATALOG}/namespaces", {"namespace": [ns], "properties": {}}).status_code != 409:
            done.append(f"namespace {ns} created")
    p.call("POST", f"/api/management/v1/catalogs/{CATALOG}/catalog-roles", {"catalogRole": {"name": CATALOG_ROLE}})
    p.call("PUT", f"/api/management/v1/catalogs/{CATALOG}/catalog-roles/{CATALOG_ROLE}/grants",
           {"grant": {"type": "catalog", "privilege": "CATALOG_MANAGE_CONTENT"}})
    p.call("POST", "/api/management/v1/principal-roles", {"principalRole": {"name": PRINCIPAL_ROLE}})
    p.call("PUT", f"/api/management/v1/principal-roles/{PRINCIPAL_ROLE}/catalog-roles/{CATALOG}",
           {"catalogRole": {"name": CATALOG_ROLE}})
    r = p.call("POST", "/api/management/v1/principals", {"principal": {"name": PRINCIPAL}})
    if r.status_code != 409:
        creds = r.json()["credentials"]
        path = env("LAKE_PIPELINE_CREDENTIALS_FILE")
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"client_id": creds["clientId"], "client_secret": creds["clientSecret"]}, f)
        done.append(f"principal {PRINCIPAL} created; its credentials are in {path}")
    p.call("PUT", f"/api/management/v1/principals/{PRINCIPAL}/principal-roles", {"principalRole": {"name": PRINCIPAL_ROLE}})
    return done


def main() -> int:
    done = ensure_database()
    done += ensure_bucket(s3_client())
    done += ensure_polaris(Polaris(env("LAKE_POLARIS_URI"), env("POLARIS_ROOT_CLIENT_ID"), env("POLARIS_ROOT_CLIENT_SECRET")))
    for line in done or ["nothing to do: the lake is bootstrapped"]:
        print("bootstrap:", line)
    return 0
