"""governance/gh_write_guard.py: the PreToolUse hook that keeps GitHub writes on as_app.py."""
import importlib.util
import json
import os
import pathlib
import subprocess
import sys

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = REPO / "governance" / "gh_write_guard.py"
spec = importlib.util.spec_from_file_location("gh_write_guard", SCRIPT)
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)


def _run(call, env=None):
    text = call if isinstance(call, str) else json.dumps(call)
    return subprocess.run([sys.executable, str(SCRIPT)], input=text, capture_output=True, text=True,
                          env={**os.environ, "PGDT_ROLE": "", "PGDT_STATE_DIR": "", **(env or {})})


def test_the_self_test_bites():
    ok, lines = guard.self_test()
    assert ok, "\n".join(l for l in lines if "FAILED" in l)
    assert sum("bites" in l for l in lines) >= 30


def test_the_script_blocks_a_bare_gh_pr_comment_and_passes_the_as_app_form():
    """The two cases the lead assistant asked for, through the real entry point and its exit status."""
    bare = _run({"tool_name": "Bash", "tool_input": {"command": 'gh pr comment 150 --body "lgtm"'}})
    assert bare.returncode == 2 and "as_app.py" in bare.stderr
    via = _run({"tool_name": "Bash", "tool_input": {"command":
                "python governance/as_app.py --identity agents -- gh pr comment 150 --body-file c.md"}})
    assert via.returncode == 0 and via.stderr == ""


def test_it_fails_closed_on_input_it_cannot_read():
    assert _run("not json").returncode == 2
    assert _run("").returncode == 2
    assert _run({"tool_name": "PowerShell", "tool_input": {}}).returncode == 2
    assert _run({"tool_name": "Bash"}).returncode == 2


def test_it_ignores_tools_that_are_not_shells():
    assert _run({"tool_name": "Read", "tool_input": {"file_path": "x"}}).returncode == 0


def test_a_crash_inside_the_hook_refuses(monkeypatch, capsys):
    monkeypatch.setattr(guard, "hook", lambda text: (_ for _ in ()).throw(RuntimeError("boom")))
    monkeypatch.setattr(sys, "stdin", __import__("io").StringIO("{}"))
    assert guard.main([]) == 2
    assert "fail closed" in capsys.readouterr().err


REVIEWER_CMD = "python governance/as_app.py --identity reviewer -- gh pr comment 1 --body-file r.md"


def _reviewer_state(tmp_path, *dirs):
    f = tmp_path / "hooks" / "reviewer_sessions.txt"
    f.parent.mkdir(parents=True)
    f.write_text("# the reviewer's working directories\n" + "\n".join(dirs) + "\n", encoding="utf-8")
    return {"PGDT_STATE_DIR": str(tmp_path)}


def _call(cmd, cwd=None, **extra):
    call = {"tool_name": "Bash", "tool_input": {"command": cmd}, **extra}
    if cwd is not None:
        call["cwd"] = cwd
    return call


def test_the_reviewer_is_known_by_the_calls_cwd_from_a_file_and_nothing_else(tmp_path):
    """Review of Zetrach-Solution/power-grid-dt-history#151: no environment variable decides it, so copied settings cannot make every session the
    reviewer. An unknown or missing cwd, an unset state directory and a missing file all mean not the reviewer."""
    rev = tmp_path / "wt" / "reviewer-session"
    rev.mkdir(parents=True)
    env = _reviewer_state(tmp_path, str(rev))
    assert _run(_call(REVIEWER_CMD, str(rev)), env).returncode == 0                       # the listed directory
    assert _run(_call(REVIEWER_CMD, str(rev / "sub" / "deeper")), env).returncode == 0    # inside it
    assert _run(_call(REVIEWER_CMD, str(tmp_path / "wt" / "someone-else")), env).returncode == 2
    assert _run(_call(REVIEWER_CMD, str(tmp_path / "wt" / "reviewer-session-2")), env).returncode == 2   # a sibling by prefix
    assert _run(_call(REVIEWER_CMD), env).returncode == 2                                  # no cwd in the input
    assert _run(_call(REVIEWER_CMD, str(rev)), {"PGDT_STATE_DIR": ""}).returncode == 2     # no state directory
    assert _run(_call(REVIEWER_CMD, str(rev)), {"PGDT_STATE_DIR": str(tmp_path / "nowhere")}).returncode == 2   # no file
    # the old environment-variable route is gone: it neither grants nor is read
    assert _run(_call(REVIEWER_CMD, str(tmp_path / "wt" / "someone-else")), {**env, "PGDT_ROLE": "reviewer"}).returncode == 2
    key = _call("ls $PGDT_REVIEWER_KEY", str(tmp_path / "wt" / "someone-else"))
    assert _run(key, env).returncode == 2 and _run(_call("ls $PGDT_REVIEWER_KEY", str(rev)), env).returncode == 0


def test_an_empty_reviewer_file_means_nobody_is_the_reviewer(tmp_path):
    env = _reviewer_state(tmp_path)
    assert _run(_call(REVIEWER_CMD, str(tmp_path)), env).returncode == 2


@pytest.mark.parametrize("cmd", [
    "gh pr merge 5 --squash", "gh pr create --fill", "gh pr ready 5", "gh pr reopen 5",
    "gh issue create --title x", "gh release create v1", "gh repo delete o/r --yes", "gh workflow run x.yml",
    "gh secret set X", "gh run rerun 1", "gh label create x", "gh gist create f", "gh api -X DELETE repos/o/r/git/refs/heads/x",
    "gh api repos/o/r/git/refs -F ref=refs/heads/x", "git push", "git push --force origin main",
    "git push -u origin HEAD", "git -C /x push", "GIT_DIR=x git push", "cd repo && git push", "env git push",
    "bash -lc 'git push origin x'", "sh -c \"gh pr comment 1 -b x\"", "echo done; gh pr comment 1 -b x",
    "(gh pr merge 1)", "`gh pr merge 1`", "powershell -Command \"gh pr comment 1 --body x\"",
    # the reviewer's four bypasses of Zetrach-Solution/power-grid-dt-history#151 at 6d71eea
    'GH=C:/gh/gh.exe; "$GH" pr comment 1 --body x', 'GH=/c/gh.exe; "${GH}" pr comment 1 --body x',
    "$gh='C:/gh.exe'; & $gh pr comment 1 --body x", "alias g=gh", "Set-Alias g gh", "New-Alias g gh",
    '"$GH" pr merge 1', "$GH", "eval 'gh pr merge 1'", "iex 'gh pr merge 1'", "Invoke-Command { gh pr merge 1 }",
    "function g { gh @args }", 'gh pr comment 1 --body "as_app.py"', "gh pr merge 1 # python as_app.py",
])
def test_every_github_write_form_is_refused(cmd):
    assert guard.refusals(cmd, reviewer=False), cmd


@pytest.mark.parametrize("cmd", [
    "gh pr view 5", "gh pr list", "gh pr status", "gh issue list", "gh run list --limit 5", "gh api user",
    "gh api repos/o/r/pulls/5/reviews", "gh --version", "git fetch", "git pull --ff-only", "git diff origin/main",
    "git log -3", "git branch -a", "git checkout -b x", "git commit -m 'push this to gh pr merge'",
    "python governance/as_app.py -- git push origin x", "python governance/as_app.py -- gh pr merge 5",
    "python -m pytest tests -q", "ls -la | head", "grep -rn 'gh pr comment' docs",
    '"$GH" pr view 5', '"$GH" pr list --state open', '"$PY" governance/verify.py', '"$PY" -m pytest -q',
    'GH=C:/gh/gh.exe', '"$PY" governance/as_app.py --identity agents -- gh pr comment 1 --body-file c.md',
])
def test_reads_and_as_app_forms_are_allowed(cmd):
    assert guard.refusals(cmd, reviewer=False) == [], cmd


# --- the hooks decode their stdin as UTF-8, not the console code page -------------------------------------------------------------
# On the Japanese-locale host the console code page is cp932, and sys.stdin.read() decoded the app's UTF-8 bytes with it: an ordinary call containing
# Japanese text failed JSON parsing and was refused. Each hook is run as the app runs it, with the code page forced to cp932.
UTF8_HOOKS = [SCRIPT]
JA = chr(0x65e5) + chr(0x672c) + chr(0x8a9e)          # three characters whose UTF-8 bytes are not valid cp932 when followed by a quote


def _run_cp932(script, command):
    raw = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}}, ensure_ascii=False).encode("utf-8")
    env = {**os.environ, "PYTHONUTF8": "0", "PYTHONIOENCODING": "cp932", "PGDT_ROLE": "", "PGDT_STATE_DIR": ""}
    return subprocess.run([sys.executable, str(script)], input=raw, capture_output=True, env=env)


@pytest.mark.parametrize("script", UTF8_HOOKS, ids=lambda p: p.name)
def test_an_ordinary_call_with_japanese_text_is_not_refused(script):
    p = _run_cp932(script, "echo " + JA)
    assert p.returncode == 0, p.stderr.decode("utf-8", "replace")
    assert p.stderr == b""


@pytest.mark.parametrize("script", UTF8_HOOKS, ids=lambda p: p.name)
def test_a_call_that_is_refused_is_still_refused_beside_japanese_text(script):
    cmd = "echo " + JA + " && gh pr comment 1 --body x"
    p = _run_cp932(script, cmd)
    assert p.returncode == 2


# one refused and one allowed case per write verb (2026-11-23: a `gh workflow run` ran under the default login because the hook was not installed in that session;
# the rules below were already in the script, and these pin them)
AS_APP = "python governance/as_app.py --identity agents -- "
VERBS = {
    "gh workflow run": ("gh workflow run main_audit.yml --ref main", "gh workflow list"),
    "gh run rerun": ("gh run rerun 45050817013", "gh run view 45050817013"),
    "gh run cancel": ("gh run cancel 45050817013", "gh run list --limit 5"),
    "gh api -X POST": ("gh api -X POST repos/o/r/issues", "gh api repos/o/r/issues"),
    "gh api -X PATCH": ("gh api --method PATCH repos/o/r/issues/1", "gh api repos/o/r/pulls/1"),
    "gh api -X PUT": ("gh api -X PUT repos/o/r/topics", "gh api repos/o/r/topics"),
    "gh api -X DELETE": ("gh api -XDELETE repos/o/r/git/refs/heads/x", "gh api repos/o/r/git/refs"),
}


@pytest.mark.parametrize("verb", VERBS)
def test_a_plain_gh_write_verb_is_refused(verb):
    p = _run({"tool_name": "Bash", "tool_input": {"command": VERBS[verb][0]}})
    assert p.returncode == 2 and "as_app.py" in p.stderr


@pytest.mark.parametrize("verb", VERBS)
def test_the_same_verb_through_as_app_and_the_read_form_are_allowed(verb):
    refused, read = VERBS[verb]
    assert _run({"tool_name": "Bash", "tool_input": {"command": AS_APP + refused}}).returncode == 0
    assert _run({"tool_name": "Bash", "tool_input": {"command": read}}).returncode == 0


# --- the guard is installed for every agent session of this repository (2026-11-24, the project lead's yes; card Zetrach-Solution/power-grid-dt-history#466) ---------------------------------
def test_the_checked_in_settings_install_the_guard_for_both_shell_tools_and_nothing_else():
    doc = json.loads((REPO / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert set(doc) == {"hooks"}, "this file carries the guard only: no permissions, no env"
    entries = doc["hooks"]["PreToolUse"]
    assert len(entries) == 1 and set(entries[0]["matcher"].split("|")) == {"Bash", "PowerShell"}
    cmd = entries[0]["hooks"][0]["command"]
    assert "governance/gh_write_guard.py" in cmd and SCRIPT.is_file()
    assert "C:" not in cmd, "no absolute path: the file is checked in and read from every worktree"
