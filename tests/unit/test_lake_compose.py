"""conf/lake/compose.yaml and orchestration/lake/ (decision 0060): no services, no network, no docker."""
import importlib.util
import pathlib
import re
import sys

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
COMPOSE = ROOT / "conf" / "lake" / "compose.yaml"
DIGEST = re.compile(r"^[^\s@${}]+@sha256:[0-9a-f]{64}$")
# An image that the env file pins: required (`:?`), never defaulted to a tag, and the variable names the digest it wants.
REQUIRED_VAR = re.compile(r"^\$\{(PGDT_LAKE_[A-Z_]*IMAGE):\?[^}]+\}$")


def _compose():
    return yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))


def _load(name):
    path = ROOT / "orchestration" / "lake" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"lake_{name}", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod  # a dataclass looks its own module up
    spec.loader.exec_module(mod)
    return mod


def test_project_name_and_services():
    c = _compose()
    assert c["name"] == "pgdt-lake"
    assert {"seaweedfs", "polaris"} <= set(c["services"])


def test_every_image_is_pinned_by_digest():
    for name, svc in _compose()["services"].items():
        image = svc["image"]
        assert DIGEST.match(image) or REQUIRED_VAR.match(image), f"{name}: {image!r} is neither a digest nor a required env-file pin"
        assert ":latest" not in image and ":-" not in image, f"{name}: no default tag"


def test_ports_bind_loopback_only():
    published = 0
    for name, svc in _compose()["services"].items():
        for port in svc.get("ports", []):
            published += 1
            assert isinstance(port, str) and port.startswith("127.0.0.1:"), f"{name}: {port!r}"
    assert published >= 2


def test_nothing_secret_in_the_compose_file():
    text = COMPOSE.read_text(encoding="utf-8")
    assert not re.search(r"(?i)(secret|password|key)\s*[:=]\s*[\"']?[A-Za-z0-9/+]{12,}", text)
    for svc in _compose()["services"].values():
        assert any("PGDT_LAKE_ENV" in str(e) for e in svc["env_file"])


def test_modules_import_without_side_effects(monkeypatch):
    for var in ("LAKE_S3_ENDPOINT", "LAKE_POLARIS_URI", "LAKE_PG_ADMIN_DSN"):
        monkeypatch.delenv(var, raising=False)
    before = set(sys.modules)
    boot, smoke = _load("bootstrap"), _load("smoke")
    assert callable(boot.main) and callable(smoke.main)
    # the heavy clients are imported inside the functions, never at import time
    assert not {"boto3", "pyiceberg", "duckdb", "requests"} & (set(sys.modules) - before)


def test_smoke_checks_are_one_table():
    smoke = _load("smoke")
    ids = [cid for cid, _fn, _what in smoke.CHECKS]
    assert len(ids) == 7 and len(set(ids)) == 7
    assert [i[0] for i in ids] == list("abcdefg")
    assert all(callable(fn) and what for _cid, fn, what in smoke.CHECKS)


def test_smoke_prints_one_line_each_then_the_count(capsys):
    smoke = _load("smoke")

    class Cat:
        def __init__(self):
            self.dropped = []

        def create_namespace(self, ns):
            self.ns = ns

        def drop_table(self, ident):
            self.dropped.append(ident)

        def drop_namespace(self, ns):
            self.dropped.append(ns)

    class S3:
        def delete_object(self, **kw):
            pass

    def good(ctx):
        return "fine"

    def bad(ctx):
        raise AssertionError("broken")

    ctx = smoke.Ctx(Cat(), "smoke_x", S3(), "e", "u", "t", "k")
    n = smoke.run(ctx, (("one", good, ""), ("two", bad, "")))
    out = capsys.readouterr().out.splitlines()
    assert n == 1
    assert out[0].startswith("ok") and out[1].startswith("FAIL") and "broken" in out[1]
    assert ctx.catalog.dropped == ["smoke_x"]


def test_bootstrap_rule_matches_the_smoke_check():
    boot, smoke = _load("bootstrap"), _load("smoke")
    rule = boot.lifecycle_rule()
    assert rule["NoncurrentVersionExpiration"]["NoncurrentDays"] == smoke.NONCURRENT_DAYS == 7
    assert boot.BUCKET == smoke.BUCKET == "pgdt-lake" and boot.CATALOG == smoke.CATALOG == "pgdt"
    assert boot.NAMESPACES == ("bronze", "engine_input", "engine_output", "evaluation", "scenario")


def test_bootstrap_needs_its_settings(monkeypatch):
    boot = _load("bootstrap")
    monkeypatch.delenv("LAKE_S3_ENDPOINT", raising=False)
    with pytest.raises(SystemExit):
        boot.env("LAKE_S3_ENDPOINT")
