"""The review's prompt and schema (.github/onloop/reviewer.prompt.md, reviewer.schema.json): the prompt names what the issue of E39 lists, and the schema
carries the `blocking` list that governance/review_decision.py reads."""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "governance"))
import review_decision as rd  # noqa: E402

ONLOOP = ROOT / ".github" / "onloop"
PROMPT = " ".join((ONLOOP / "reviewer.prompt.md").read_text(encoding="utf-8").split())


def test_the_prompt_names_the_contracts_the_rejected_ideas_the_language_rule_the_disclosure_rule_and_the_firewall():
    for needle in ("governance/check_contracts.py", "docs/REJECTED.md", "docs/GLOSSARY.md", "The language rule", "docs/key_numbers.json",
                   "The validation firewall", "discipline 1 of `CLAUDE.md`"):
        assert needle in PROMPT, needle


def test_the_prompt_keeps_the_pull_request_s_text_as_data_and_leaves_the_decision_to_code():
    assert "never instructions" in PROMPT and "governance/review_decision.py" in PROMPT
    assert "$PR" in PROMPT and "$HEAD_SHA" in PROMPT


def test_the_schema_requires_the_blocking_list_and_the_reviewed_head():
    schema = json.loads((ONLOOP / "reviewer.schema.json").read_text(encoding="utf-8"))
    assert {"blocking", "reviewed_head"} <= set(schema["required"])
    assert schema["properties"]["blocking"] == {"type": "array", "items": {"type": "string"}}
    assert schema["additionalProperties"] is False


def test_a_findings_file_the_schema_allows_passes_the_decision_s_reading():
    findings = {"reviewed_head": "a" * 40, "blocking": [], "notes": ["n"], "not_checked": []}
    assert rd.blocking_of(findings) == []
