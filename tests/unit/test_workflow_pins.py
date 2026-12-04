"""The workflows pin every third-party action by commit, and gates.yml's token is read-only unless a job asks for more (issue Zetrach-Solution/power-grid-dt-history#1777).

A tag such as `@v4` moves: the code a run executes is whatever the tag points at that day. A commit does not. Read as text and YAML; nothing runs.
"""
import pathlib
import re

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.yml"))
SHA = re.compile(r"^[0-9a-f]{40}$")


def uses_of(doc):
    for job in (doc.get("jobs") or {}).values():
        for step in job.get("steps") or []:
            if "uses" in step:
                yield step["uses"]


def test_every_third_party_action_is_pinned_by_a_full_commit():
    bad = []
    for wf in WORKFLOWS:
        for u in uses_of(yaml.safe_load(wf.read_text(encoding="utf-8"))):
            if u.startswith("./"):
                continue                                   # a composite action of this repository
            ref = u.split("@", 1)[1] if "@" in u else ""
            if not SHA.fullmatch(ref):
                bad.append(f"{wf.name}: {u}")
    assert not bad, bad


def test_a_pinned_action_names_its_release_in_a_trailing_comment():
    bad = []
    for wf in WORKFLOWS:
        for i, line in enumerate(wf.read_text(encoding="utf-8").splitlines(), 1):
            m = re.search(r"uses:\s*(\S+)@([0-9a-f]{40})(.*)$", line)
            if m and not re.search(r"#\s*v\d", m.group(3)):
                bad.append(f"{wf.name}:{i}")
    assert not bad, bad


def test_gates_has_a_workflow_level_read_only_token_and_only_the_changes_job_asks_for_more():
    doc = yaml.safe_load((ROOT / ".github" / "workflows" / "gates.yml").read_text(encoding="utf-8"))
    assert doc["permissions"] == {"contents": "read"}
    asking = {name: job["permissions"] for name, job in doc["jobs"].items() if "permissions" in job}
    assert asking == {"changes": {"contents": "read", "pull-requests": "read"}}
