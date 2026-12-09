"""The post-merge alert for the files that get no required review (decision 0048, A-narrow): read as text and YAML, and the job's own step run in bash against a
stand-in for curl (the real jq; skipped where there is no jq or no usable bash, and run on the runner pool's image, which has both)."""
import json
import os
import pathlib
import re
import shutil
import subprocess

import pytest
import yaml
from bash_support import usable_bash

ROOT = pathlib.Path(__file__).resolve().parents[2]
TEXT = (ROOT / ".github" / "workflows" / "authority_alert.yml").read_text(encoding="utf-8")
DOC = yaml.safe_load(TEXT)
ON = DOC.get("on", DOC.get(True))
CODEOWNERS = (ROOT / ".github" / "CODEOWNERS").read_text(encoding="utf-8")
STEP = DOC["jobs"]["alert"]["steps"][0]["run"]
BASH = usable_bash()


def test_it_runs_when_a_pull_request_is_merged_and_a_skip_ci_cannot_skip_it_and_it_says_it_is_a_notice_not_a_protection():
    assert set(ON) == {"pull_request_target"} and ON["pull_request_target"]["types"] == ["closed"] and ON["pull_request_target"]["branches"] == ["main"]
    assert DOC["jobs"]["alert"]["if"] == "${{ github.event.pull_request.merged == true }}"                  # a fork's merged pull request alerts too
    assert "actions/checkout" not in TEXT and "uses:" not in TEXT                         # nothing of the pull request is fetched or run
    assert "[skip ci]" in TEXT and "a notice, not a protection" in TEXT and "runs its own edited copy" in TEXT   # the header is true about whose copy runs


def test_it_runs_on_a_github_hosted_runner_in_bash():
    assert DOC["jobs"]["alert"]["runs-on"] == "ubuntu-latest"
    assert DOC["defaults"]["run"]["shell"] == "bash" and "$env:" not in STEP and "$LASTEXITCODE" not in STEP


def test_it_opens_the_issue_with_the_jobs_own_token_not_the_agents_app_key():
    assert DOC["permissions"] == {} and DOC["jobs"]["alert"]["permissions"] == {"contents": "read", "pull-requests": "read", "issues": "write"}
    assert "PGDT_AGENTS_KEY_PEM" not in TEXT and "as_app.py" not in TEXT and "PGDT_APP_KEY" not in TEXT
    assert DOC["jobs"]["alert"]["env"]["GH_TOKEN"] == "${{ github.token }}"
    assert 'labels: ["state/waiting-human", "kind/review"]' in STEP and '"$api/issues"' in STEP
    assert "$GH_TOKEN" not in STEP.replace("\"$GH_TOKEN\" > \"$hdr\"", "")               # the token is written to the header file once, and on no command line
    assert STEP.index("trap 'rm -f \"$hdr\"' EXIT") < STEP.index('> "$hdr"')                  # and that file is removed however the step ends


def test_a_renamed_authority_file_raises_the_alert_by_its_old_name_and_a_cut_file_list_says_so():
    assert "previous_filename" in STEP and "3,000" in STEP and "$cut" in STEP
    assert 'nfiles="$(wc -l < "$raw")"' in STEP and 'if [ "$nfiles" -ge 3000 ]' in STEP     # a rename is one line for the cap, not two
    assert "tr '\\t' '\\n' < \"$raw\"" in STEP                                              # the old name sits behind a tab, and is judged too


def _jq():
    m = re.search(r"jq -r '([^']*)'", STEP)
    assert m, "the file listing has a jq expression"
    return m.group(1)


def test_the_jq_expression_has_no_quote_and_no_backslash():
    """#358: a tab written as a double-quoted literal reached jq as a bare backslash-t, jq refused to parse it, and no alert was ever opened."""
    expr = _jq()
    assert '"' not in expr and chr(92) not in expr, expr
    assert expr == ".[] | [.filename, .previous_filename] | @tsv"


def _authority():
    m = re.search(r"grep -iE '([^']*)'", STEP)
    assert m, "the authority files are one grep pattern"
    return re.compile(m.group(1), re.I)


@pytest.mark.parametrize("name,hit", [
    ("CLAUDE.md", True), ("claude.md", True), ("docs/charter/standing_orders.md", True), ("docs/charter/roles/x.md", True),
    ("governance/policies/merge_gate.yaml", True), (".github/onloop/reviewer.md", True), (".github/workflows/authority_alert.yml", True),
    ("docs/CLAUDE.md", False), ("docs/charterx.md", False), ("governance/policies/merge_gate.yaml.bak", False), (".github/workflows/gates.yml", True), (".github/actions/setup-pgdt/action.yml", True),
])
def test_the_files_it_reports(name, hit):
    assert bool(_authority().match(name)) is hit


def test_the_files_it_reports_are_the_ones_the_ruleset_does_not_ask_the_project_lead_to_review_and_it_is_itself_owned():
    for p in ("CLAUDE.md", "docs/charter", "merge_gate.yaml", ".github/onloop"):
        assert p not in CODEOWNERS, p
    assert "/.github/workflows/authority_alert.yml @" in CODEOWNERS   # a change to the alert itself waits for the project lead's review
    assert "/.github/workflows/ @" not in CODEOWNERS                  # other workflows: the AI review approves, this alert reports (2026-12-09)


def test_when_the_files_cannot_be_listed_the_alert_is_opened_with_the_list_unknown_and_the_run_still_fails():
    assert "known=no" in STEP and "file list unknown" in STEP
    assert STEP.index('"$api/issues"') < STEP.index('if [ "$known" != yes ]')           # the issue first, then the red run
    assert "could not list the files of pull request" in STEP.split('"$api/issues"')[1]


def test_the_title_is_short_and_carries_no_text_of_the_pull_request_and_the_files_are_in_the_body():
    assert '--arg title "Authority files changed on main by #$PR"' in STEP
    assert "pull_request.title" not in TEXT and "$list" in STEP


# ---- the step itself, in bash, against a stand-in for curl

FAKE_CURL = r"""#!/usr/bin/env bash
# A stand-in for curl: a GET answers $FAKE_DIR/page<N>.json (no such file: exit 22, as curl -f on an HTTP error); a POST keeps its body and headers.
post=no; data=""; url=""
while [ $# -gt 0 ]; do
  case "$1" in
    -X) [ "$2" = POST ] && post=yes; shift 2 ;;
    --data-binary) data="${2#@}"; shift 2 ;;
    -H) cp "${2#@}" "$FAKE_DIR/headers"; shift 2 ;;
    --retry) shift 2 ;;
    -*) shift ;;
    *) url="$1"; shift ;;
  esac
done
echo "$url" >> "$FAKE_DIR/urls"
if [ "$post" = yes ]; then cp "$data" "$FAKE_DIR/posted.json"; exit 0; fi
page="${url##*page=}"
[ -f "$FAKE_DIR/page$page.json" ] || exit 22
cat "$FAKE_DIR/page$page.json"
"""


def _files(*names):
    return [{"filename": n} if isinstance(n, str) else {"filename": n[0], "previous_filename": n[1]} for n in names]


def _in_bash(path):
    """A path as bash's PATH can hold it: Git Bash on Windows needs /c/... (a drive colon would split the entry)."""
    p = pathlib.Path(path).as_posix()
    return f"/{p[0].lower()}{p[2:]}" if os.name == "nt" and len(p) > 1 and p[1] == ":" else p


def _run(tmp_path, pages):
    if BASH is None or shutil.which("jq") is None:
        pytest.skip("needs a usable bash and jq (the runner pool's image has both)")
    fake = tmp_path / "fake"
    (fake / "bin").mkdir(parents=True)
    (fake / "bin" / "curl").write_text(FAKE_CURL, encoding="utf-8", newline="\n")
    (fake / "bin" / "curl").chmod(0o755)
    for i, files in enumerate(pages, start=1):
        (fake / f"page{i}.json").write_text(json.dumps(files), encoding="utf-8")
    temp = tmp_path / "runner_temp"
    temp.mkdir()
    (tmp_path / "step.sh").write_text(STEP, encoding="utf-8", newline="\n")
    env = {**os.environ, "FAKE_DIR": fake.as_posix(), "RUNNER_TEMP": temp.as_posix(), "GITHUB_API_URL": "https://api.github.invalid",
           "GITHUB_REPOSITORY": "o/r", "GITHUB_SERVER_URL": "https://github.invalid", "PR": "7", "MERGE": "a" * 40, "MERGED_BY": "someone", "GH_TOKEN": "tok-123"}
    script = f'export PATH="{_in_bash(fake / "bin")}:$PATH"; . "{_in_bash(tmp_path / "step.sh")}"'
    r = subprocess.run([BASH, "-eo", "pipefail", "-c", script], env=env, capture_output=True, text=True, encoding="utf-8", timeout=60)
    posted = fake / "posted.json"
    return r, (json.loads(posted.read_text(encoding="utf-8")) if posted.exists() else None), fake


def test_a_merge_that_touches_an_authority_file_opens_one_issue_naming_it_by_its_old_name_too(tmp_path):
    r, issue, fake = _run(tmp_path, [_files("dt/a.py", ("docs/moved.md", "docs/charter/old.md"), "CLAUDE.md")])
    assert r.returncode == 0, r.stdout + r.stderr
    assert issue["title"] == "Authority files changed on main by #7" and issue["labels"] == ["state/waiting-human", "kind/review"]
    assert "- `docs/charter/old.md`\n- `CLAUDE.md`\n" in issue["body"] and "dt/a.py" not in issue["body"] and "docs/moved.md" not in issue["body"]
    assert "Pull request: #7" in issue["body"] and "git revert -m 1 " + "a" * 40 in issue["body"] and "3,000" not in issue["body"]
    assert "Authorization: Bearer tok-123" in (fake / "headers").read_text(encoding="utf-8")
    assert not (tmp_path / "runner_temp" / "authority_alert.headers").exists()                     # the token's file is gone when the step ends
    assert (fake / "urls").read_text(encoding="utf-8").splitlines()[-1] == "https://api.github.invalid/repos/o/r/issues"


def test_a_merge_with_no_authority_file_opens_nothing(tmp_path):
    r, issue, _ = _run(tmp_path, [_files("dt/a.py", "docs/CLAUDE.md")])
    assert r.returncode == 0 and issue is None and "no authority file in pull request #7" in r.stdout, r.stdout + r.stderr


def test_the_listing_follows_the_pages_and_says_when_the_list_is_cut(tmp_path):
    full = [_files(*[f"x/{p}_{i}.py" for i in range(100)]) for p in range(29)]
    r, issue, fake = _run(tmp_path, full + [_files(*[f"y/{i}.py" for i in range(99)] + [".github/onloop/x.md"])])
    assert r.returncode == 0, r.stdout + r.stderr
    assert "- `.github/onloop/x.md`" in issue["body"] and "3,000 or more files" in issue["body"]
    assert sum("/pulls/7/files" in u for u in (fake / "urls").read_text(encoding="utf-8").splitlines()) == 30


def test_an_unreadable_file_list_opens_the_issue_with_the_list_unknown_and_fails_the_run(tmp_path):
    r, issue, _ = _run(tmp_path, [])
    assert r.returncode != 0 and "could not list the files of pull request #7" in r.stdout, r.stdout + r.stderr
    assert "file list unknown" in issue["body"] and "(exit 22)" in issue["body"]
