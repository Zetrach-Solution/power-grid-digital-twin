"""Every schema parses, and every example validates against its schema.

The point is not that the examples are correct — it is that the schema and the
example cannot drift apart silently. An example that no longer validates is the
first sign a field changed without anyone deciding to change it.
"""
import json
import pathlib

import jsonschema
import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCHEMAS = sorted((ROOT / "contracts" / "schemas").glob("*.yaml"))


@pytest.mark.parametrize("path", SCHEMAS, ids=lambda p: p.name)
def test_schema_is_valid(path):
    jsonschema.Draft202012Validator.check_schema(
        yaml.safe_load(path.read_text(encoding="utf-8")))


@pytest.mark.parametrize("path", SCHEMAS, ids=lambda p: p.name)
def test_example_matches_schema(path):
    example = ROOT / "contracts" / "examples" / f"{path.stem}.example.json"
    assert example.exists(), f"every schema needs a worked example: {example.name}"
    jsonschema.validate(json.loads(example.read_text(encoding="utf-8")),
                        yaml.safe_load(path.read_text(encoding="utf-8")))


def test_evidence_class_is_required_and_has_no_default():
    # The reason the contract exists. A consumer must not be able to receive a
    # simulated value that looks like a measured one.
    s = yaml.safe_load((ROOT / "contracts" / "schemas" / "publish.yaml")
                       .read_text(encoding="utf-8"))
    assert "evidence_class" in s["required"]
    assert "default" not in s["properties"]["evidence_class"]
    assert set(s["properties"]["evidence_class"]["enum"]) == {
        "measured", "estimated", "simulated"}


def test_a_value_without_evidence_class_is_rejected():
    s = yaml.safe_load((ROOT / "contracts" / "schemas" / "publish.yaml")
                       .read_text(encoding="utf-8"))
    doc = json.loads((ROOT / "contracts" / "examples" / "publish.example.json")
                     .read_text(encoding="utf-8"))
    doc.pop("evidence_class")
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(doc, s)
