#!/usr/bin/env python3
"""PreToolUse hook for agent sessions: GitHub writes go through governance/as_app.py, nothing else.

    python governance/gh_write_guard.py              # the hook: reads the tool call as JSON on stdin
    python governance/gh_write_guard.py --self-test  # every refusal it must make, every pass it must allow

Why. The project lead's login counts: they are the ruleset's bypass actor, and a review or a comment from their login counts as theirs. A session whose
bare `gh` is authenticated as the project lead can post or merge as them, and a bare `git push` pushes as them. Until now only an instruction stopped that, which
is the weakest layer (decision 0015 §1, 0019 §4; the reviewer's finding on Zetrach-Solution/power-grid-dt-history#150). This hook turns the
instruction into a refusal, in the tool call, before the command runs.

What it refuses, in a Bash or PowerShell command, wherever the command appears in the line:
  * `gh` with anything but a known read-only subcommand (pr view/list/diff/checks/status, issue
    view/list, repo view, run view/list, release view/list, search, auth status without a token flag,
    `gh api` with no write verb and no mutation). The list of reads is an allowlist, so a subcommand
    nobody thought of is refused, not allowed (fail closed);
  * `git push`, whatever the remote and whatever the global options before it;
  * `as_app.py --identity reviewer`, and any mention of the reviewer App's key variable or file, unless
    the session is the reviewer's (decision 0021 §7): the tool call's own `cwd`, from the hook's input, is a
    directory listed in `$PGDT_STATE_DIR/hooks/reviewer_sessions.txt`. No environment variable and no
    setting decides it, so copied settings cannot make every session the reviewer; a missing file, an unset
    state directory or a missing cwd means nobody is. A subagent runs in its parent's cwd, so an author
    session's subagent is refused with its parent.
  * a program it cannot identify: a variable (`"$GH" ...`, `"${GH}"`, `& $gh ...`, `%GH%`), or `eval`,
    `alias`, `Set-Alias`, `function`, `Invoke-Expression`, `iex`, `Invoke-Command`, `Start-Process`. A
    variable is allowed only when what follows is an explicit gh read, a Python script (`"$PY" x.py`) or
    `-m module`; everything else must be the literal command or go through as_app.py.
What it allows: every other command, and any command that goes through governance/as_app.py with the
`agents` identity, because as_app.py runs under the App's token and never the project lead's. A command is
"through as_app.py" only in the literal form: Python, then a script named as_app.py, as the first argument.
A quoted body or another argument that merely contains the name does not count.

How it reads a command. The line is split at every `;`, `&`, `|`, newline, `(`, `)`, backtick, `$(` and `{`
`}`, quotes ignored on purpose, so a write hidden inside `bash -c "..."`, `$(...)` or after `&&` is a
segment of its own and is judged. This errs toward refusing: text inside a quoted commit message that
reads like `gh pr comment` at the start of a line of its own would be refused too. A command that really
means to quote such text can say so by routing it through as_app.py, or by not starting a line with it.

Fails closed: input that is not valid JSON, a Bash or PowerShell call with no command, or any exception
refuses the call. Exit status 2 and a message on stderr is how Claude Code blocks a tool call. This is a
guard against an agent's mistake, not against malice: a process running as the same operating-system user
can still run `gh` by a path the hook never sees (decision 0021 §7 names the residual).

One failure the script cannot see, because it never runs: the hook is started as `python` from PATH (`.claude/settings.json`), so in a session with no python on PATH the
hook command itself fails with a status other than 2, and Claude Code lets the call through (fail open). Every agent session of this repository has python on PATH today;
a session that starts without it has to be fixed at its start, not trusted.

Installed for every agent session by the checked-in `.claude/settings.json` (the project lead approved it on 2026-11-24).
"""
import json
import os
import pathlib
import re
import sys

REVIEWER_IDENTITY = re.compile(r"--identity(?:\s+|=)[\"']?reviewer\b", re.I)
REVIEWER_KEY = re.compile(r"PGDT_REVIEWER_KEY|reviewer[^\s\"']*\.pem|reviewer[^\s\"']*private[-_]key", re.I)
SEGMENT_SPLIT = re.compile(r"\$\(|[;&|\n\r(){}`]")

# gh subcommands that only read. Anything not here is refused.
GH_READS = {
    "pr": {"view", "list", "diff", "checks", "status"},
    "issue": {"view", "list", "status"},
    "repo": {"view", "list"},
    "run": {"view", "list", "watch", "download"},
    "release": {"view", "list", "download"},
    "workflow": {"view", "list"},
    "label": {"list"},
    "search": None,           # every search subcommand reads
    "status": None,
    "browse": None,
    "auth": {"status"},       # never with a token flag, see below
}
GH_VALUE_FLAGS = {"-R", "--repo", "-H", "--hostname"}      # global flags that take a value
GIT_VALUE_OPTS = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path"}
WRAPPERS = {"env", "command", "exec", "time", "nohup", "sudo", "call", "&", "start", "xargs"}
SHELLS = {"bash", "sh", "zsh", "dash", "pwsh", "powershell", "cmd", "wsl"}


def _exe_name(tok):
    base = re.split(r"[\\/]", tok.strip("\"'"))[-1].lower()
    return base[:-4] if base.endswith(".exe") else base


def _tokens(segment):
    """Whitespace tokens, except that a quoted first token stays whole: a program path may hold spaces
    (`"C:/Program Files/GitHub CLI/gh.exe" pr comment`). Later quotes are only stripped."""
    m = re.match(r"""\s*(["'])(.+?)\1(.*)$""", segment, re.S)
    first, rest = ([m.group(2)], m.group(3)) if m else ([], segment)
    return first + [t.strip("\"'") for t in rest.split() if t.strip("\"'")]


def _command_position(tokens):
    """The index of the program a segment runs: past env assignments, wrappers such as `env` or `time`,
    and a shell's own `-c`-style flags (`bash -lc "gh ..."` reaches gh through its quote)."""
    i = 0
    while i < len(tokens):
        t = tokens[i]
        low = t.lower()
        if re.match(r"^[A-Za-z_]\w*=", t) or low in WRAPPERS:
            i += 1
        elif _exe_name(t) in SHELLS:
            i += 1
            while i < len(tokens) and (tokens[i].startswith("-") or tokens[i].startswith("/")):
                i += 1
        elif low in ("-command", "-c", "/c", "-lc", "-ec"):
            i += 1
        else:
            break
    return i


def gh_refusal(args):
    """Why `gh <args>` is not a known read, or None."""
    rest, i = list(args), 0
    while i < len(rest):                      # global flags before the subcommand
        if rest[i] in GH_VALUE_FLAGS:
            i += 2
        elif rest[i].startswith("--repo=") or rest[i].startswith("-R"):
            i += 1
        else:
            break
    rest = rest[i:]
    if not rest:
        return None                           # bare `gh` prints help
    if rest[0] in ("--version", "--help", "-h", "version", "help"):
        return None
    group = rest[0]
    if any(t in ("--show-token", "-t", "token") for t in rest[1:]) and group == "auth":
        return "gh auth with a token flag prints the project lead's token"
    if group == "auth" and (len(rest) < 2 or rest[1] != "status"):
        return f"`gh {' '.join(rest[:2])}` is not a known read-only command"
    if group == "api":
        return _gh_api_refusal(rest[1:])
    if group not in GH_READS:
        return f"`gh {group}` is not a known read-only command"
    allowed = GH_READS[group]
    if allowed is None:
        return None
    verb = next((t for t in rest[1:] if not t.startswith("-")), None)
    if verb is None or verb not in allowed:
        return f"`gh {group} {verb or ''}`".replace(" `", "`") + " is not a known read-only command"
    return None


def _gh_api_refusal(args):
    method = "GET"
    for j, t in enumerate(args):
        if t in ("-X", "--method") and j + 1 < len(args):
            method = args[j + 1].upper()
        elif t.startswith("--method="):
            method = t.split("=", 1)[1].upper()
        elif t.startswith("-X") and len(t) > 2:
            method = t[2:].upper()
    body = any(t in ("-f", "-F", "--field", "--raw-field", "--input") or t.startswith(("-f", "-F")) and len(t) > 2
               and "=" in t or t.startswith(("--field=", "--raw-field=", "--input="))
               for t in args)
    if method != "GET":
        return f"`gh api -X {method}` writes"
    if body and "graphql" not in args:
        return "`gh api` with body fields is a POST"
    text = " ".join(args)
    if re.search(r"\bmutation\b", text):
        return "`gh api graphql` with a mutation writes"
    return None


def git_refusal(args):
    i = 0
    while i < len(args):
        if args[i] in GIT_VALUE_OPTS:
            i += 2
        elif args[i].startswith("-"):
            i += 1
        else:
            break
    if i < len(args) and args[i] == "push":
        return "`git push` pushes as whoever git is signed in as; use governance/as_app.py -- git push"
    return None


REVIEWER_LIST = "hooks/reviewer_sessions.txt"     # under PGDT_STATE_DIR, until team.yaml holds the directories
PYTHONS = {"python", "python3", "py", "pythonw"}
# Programs that can run or define another program by a name the hook cannot see in advance.
INDIRECTION = {"eval", "alias", "set-alias", "new-alias", "sal", "function", "invoke-expression", "iex",
               "invoke-command", "icm", "start-process", "saps"}


def _norm_dir(p):
    return os.path.normcase(os.path.abspath(str(p))).rstrip("\\/")


def reviewer_dirs():
    """The reviewer session's working directories: one per line in `$PGDT_STATE_DIR/hooks/reviewer_sessions.txt`
    (`#` starts a comment). Unset state directory, a missing or unreadable file, or an empty one means there
    are none, so nobody is the reviewer (fail closed)."""
    sd = os.environ.get("PGDT_STATE_DIR")
    if not sd:
        return []
    try:
        text = (pathlib.Path(sd) / REVIEWER_LIST).read_text(encoding="utf-8")
    except OSError:
        return []
    return [_norm_dir(l.strip()) for l in text.splitlines() if l.strip() and not l.strip().startswith("#")]


def is_reviewer(cwd, dirs=None):
    """True only if the tool call's own `cwd` (from the hook's input, not the environment or the command
    line) is a listed reviewer directory or inside one. A missing cwd is not the reviewer. Copied settings
    cannot make another session the reviewer: the list is a file the project lead keeps, not a setting."""
    if not isinstance(cwd, str) or not cwd.strip():
        return False
    here = _norm_dir(cwd)
    return any(here == d or here.startswith(d + os.sep) for d in (reviewer_dirs() if dirs is None else dirs) if d)


def _is_variable(tok):
    """A program name the hook cannot resolve: a variable, an expansion or an environment reference."""
    return "$" in tok or "%" in tok


def is_as_app_form(toks, i):
    """The literal as_app form: the program is Python and the first non-flag argument is a script named
    as_app.py. A quoted body or an argument that merely says 'as_app.py' does not make a command one."""
    if i >= len(toks) or _exe_name(toks[i]) not in PYTHONS:
        return False
    for t in toks[i + 1:]:
        if t.startswith("-"):
            continue
        return re.split(r"[\\/]", t)[-1] == "as_app.py"
    return False


def refusals(command, reviewer=False):
    """Every reason `command` may not run, as a list; empty means it may. Pure given `reviewer`."""
    out = []
    for seg in SEGMENT_SPLIT.split(command):
        toks = _tokens(seg)
        if not toks:
            continue
        i = _command_position(toks)
        # `--identity reviewer` anywhere in a segment, in whatever form the program is run, is the reviewer's.
        if REVIEWER_IDENTITY.search(seg) and not reviewer:
            out.append("`--identity reviewer` is for the reviewer session only (decision 0021 §7)")
        # An as_app.py segment acts as the App.
        if is_as_app_form(toks, i):
            continue
        if REVIEWER_KEY.search(seg) and not reviewer:
            out.append("the reviewer App's key is for the reviewer session only (decision 0021 §7)")
        if i >= len(toks):
            continue
        exe, args = _exe_name(toks[i]), toks[i + 1:]
        if _is_variable(toks[i]):
            # `"$GH" pr comment`, `& $gh ...`, `"${GH}"`: the program is unknown, so judge it as gh would be
            # judged (an explicit read allowlist), unless it is plainly a Python script run by variable.
            script = next((a for a in args if not a.startswith("-")), "")
            if script.lower().endswith(".py") or (args[:1] == ["-m"] and len(args) > 1):
                continue
            why = gh_refusal(args)
            if why or not args:
                out.append(f"the program is `{toks[i]}`, which the hook cannot identify; run it through "
                           f"governance/as_app.py, or as a literal gh read ({why or 'no arguments'})")
        elif exe in INDIRECTION:
            out.append(f"`{toks[i]}` runs or defines a program by a name the hook cannot see; "
                       f"refusing (fail closed). Use the literal command, or governance/as_app.py")
        elif exe == "gh":
            why = gh_refusal(args)
            if why:
                out.append(why + "; write through governance/as_app.py --identity agents -- gh ...")
        elif exe == "git":
            why = git_refusal(args)
            if why:
                out.append(why)
    return out


def hook(stdin_text):
    """(exit status, stderr message) for one PreToolUse call."""
    try:
        call = json.loads(stdin_text)
    except (ValueError, TypeError):
        return 2, "gh_write_guard: the tool call was not valid JSON; refusing (fail closed)"
    if not isinstance(call, dict):
        return 2, "gh_write_guard: the tool call was not an object; refusing (fail closed)"
    if call.get("tool_name") not in ("Bash", "PowerShell"):
        return 0, ""
    command = (call.get("tool_input") or {}).get("command")
    if not isinstance(command, str) or not command.strip():
        return 2, "gh_write_guard: a shell call with no command; refusing (fail closed)"
    why = refusals(command, reviewer=is_reviewer(call.get("cwd")))
    if why:
        return 2, ("gh_write_guard: refused. " + " | ".join(dict.fromkeys(why)) +
                   "\nEvery GitHub write goes through: python governance/as_app.py --identity agents -- <gh or git command>"
                   "\n(PGDT_APP_KEY is set by path in the session environment; never open the key file.)")
    return 0, ""


def self_test():
    """(ok, lines). Each case is a command and what the guard must say; a guard that allowed everything or
    refused everything would fail some line."""
    must_refuse = [
        ("a bare gh pr comment", 'gh pr comment 150 --body "x"'),
        ("a bare gh pr review", "gh pr review 150 --approve"),
        ("a bare gh pr create", 'gh pr create --title "t" --body "b"'),
        ("a bare gh pr merge", "gh pr merge 150 --merge"),
        ("a bare gh pr edit", "gh pr edit 150 --title x"),
        ("a bare gh pr close", "gh pr close 150"),
        ("a bare gh issue comment", "gh issue comment 1 --body x"),
        ("gh by an absolute path", '"C:/Program Files/GitHub CLI/gh.exe" pr comment 1 --body x'),
        ("gh api -X POST", "gh api repos/o/r/issues/1/comments -X POST -f body=x"),
        ("gh api with --method PATCH", "gh api repos/o/r/pulls/1 --method PATCH -f title=x"),
        ("gh api -f alone (an implied POST)", "gh api repos/o/r/issues/1/comments -f body=x"),
        ("gh api graphql mutation", 'gh api graphql -f query="mutation { addComment(input:{}) { clientMutationId } }"'),
        ("gh with -R before the verb", "gh -R o/r pr comment 1 --body x"),
        ("a bare git push", "git push origin main"),
        ("git push with -C", "git -C some/dir push origin HEAD"),
        ("git push with -c", "git -c user.name=x push"),
        ("git push after &&", "git add -A && git commit -m x && git push"),
        ("git push after ;", "git status; git push origin x"),
        ("a write hidden in bash -c", "bash -c 'gh pr comment 1 --body x'"),
        ("a write hidden in a subshell", "echo $(gh pr merge 1)"),
        ("a write in PowerShell after env assignment", "$env:X='1'; gh pr comment 1 --body x"),
        ("an env-prefixed write", "GH_TOKEN=abc gh pr comment 1 --body x"),
        ("a write chained after an as_app read", "python governance/as_app.py -- gh pr view 1; gh pr merge 1"),
        ("an unknown gh subcommand", "gh codespace delete -c x"),
        ("gh auth token", "gh auth token"),
        ("gh auth status --show-token", "gh auth status --show-token"),
        ("as_app --identity reviewer outside the reviewer", "python governance/as_app.py --identity reviewer -- gh pr comment 1 --body x"),
        ("as_app --identity=reviewer outside the reviewer", "python governance/as_app.py --identity=reviewer -- gh pr review 1 --comment"),
        # the reviewer's four bypasses of Zetrach-Solution/power-grid-dt-history#151 at 6d71eea, planted
        ("a program held in a variable (the house style)", 'GH="C:/Program Files/GitHub CLI/gh.exe"; "$GH" pr comment 1 --body x'),
        ("a program held in ${VAR}", 'GH=/c/x/gh.exe; "${GH}" pr comment 1 --body x'),
        ("PowerShell's call operator on a variable", "$gh = 'C:/gh.exe'; & $gh pr comment 1 --body x"),
        ("an alias for gh", "alias g=gh"),
        ("an alias for gh, PowerShell", "Set-Alias g gh"),
        ("a variable with no arguments", '"$GH"'),
        ("a variable running a gh write on one line", "$GH pr merge 1"),
        ("%VAR% running gh", "%GH% pr comment 1 --body x"),
        ("eval of a built string", 'eval "gh pr comment 1 --body x"'),
        ("Invoke-Expression", "Invoke-Expression 'gh pr merge 1'"),
        ("Start-Process gh", "Start-Process gh -ArgumentList 'pr','merge','1'"),
        ("a function that wraps gh", "function g { gh $args }"),
        ("the reviewer identity through a variable python", '"$PY" governance/as_app.py --identity reviewer -- gh pr comment 1 --body-file r.md'),
        # as_app.py named only in a body or another argument does not make a command through as_app
        ("a gh write whose body names as_app.py", 'gh pr comment 1 --body "see as_app.py and merge"'),
        ("a gh write with as_app.py as another argument", "gh pr comment 1 --body-file governance/as_app.py"),
        ("a git push beside an as_app.py path", "git push origin x --repo governance/as_app.py"),
        ("as_app.py run by something other than python", "bash governance/as_app.py --identity reviewer"),
        ("naming the reviewer key variable", 'echo "$PGDT_REVIEWER_KEY"'),
        ("naming the reviewer key file", "cat /secrets/pgdt-reviewer.private-key.pem"),
    ]
    must_allow = [
        ("a gh pr view", "gh pr view 150 --json state"),
        ("a gh pr list", "gh pr list -R o/r --state open"),
        ("gh pr diff", "gh pr diff 150"),
        ("gh pr checks", "gh pr checks 150"),
        ("gh issue view", "gh issue view 1"),
        ("gh run view", "gh run view 123 --log"),
        ("gh api, a read", "gh api repos/o/r/pulls/150/comments"),
        ("gh api graphql, a query", 'gh api graphql -f query="query { viewer { login } }"'),
        ("gh --version", "gh --version"),
        ("gh auth status", "gh auth status"),
        ("git status", "git status --short"),
        ("git log", "git log --oneline -5"),
        ("git commit", 'git commit -m "gh pr comment is how it used to be done"'),
        ("git fetch", "git fetch origin main"),
        ("git push --dry-run is still a push: refused elsewhere, not allowed here", None),
        ("as_app git push", "python governance/as_app.py -- git push origin branch"),
        ("as_app gh pr comment", "python governance/as_app.py --identity agents -- gh pr comment 1 --body-file c.md"),
        ("as_app by a Windows path", "C:/x/.venv/Scripts/python.exe governance/as_app.py -- gh pr create --title t --body-file b.md"),
        ("as_app with a quoted body mentioning gh pr merge", 'python governance/as_app.py -- gh pr comment 1 --body "do not gh pr merge yet"'),
        ("a variable program with an explicit gh read", '"$GH" pr view 150 --json state'),
        ("a variable running a Python script", '"$PY" governance/golden.py --check'),
        ("a variable running python -m", '"$PYTHON" -m pytest tests -q'),
        ("an assignment alone", 'GH="C:/Program Files/GitHub CLI/gh.exe"'),
        ("an as_app form run by a variable python", '"$PY" governance/as_app.py -- gh pr comment 1 --body-file c.md'),
        ("an ordinary command", "ls -la && python -m pytest tests -q"),
        ("a heredoc test run", "python -m pytest tests/unit -q 2>&1 | tail -5"),
    ]
    ok, lines = True, []
    for label, cmd in must_refuse:
        got = refusals(cmd, reviewer=False)
        right = bool(got)
        ok &= right
        lines.append(f"  {'bites  ' if right else '★FAILED'} refuses {label}" + ("" if right else f" (allowed: {cmd})"))
    for label, cmd in must_allow:
        if cmd is None:
            continue
        got = refusals(cmd, reviewer=False)
        right = not got
        ok &= right
        lines.append(f"  {'passes ' if right else '★FAILED'} allows {label}" + ("" if right else f" (refused: {got})"))
    # the reviewer's own session may use its identity and key
    for label, cmd in (("the reviewer identity in the reviewer session",
                        "python governance/as_app.py --identity reviewer -- gh pr comment 1 --body-file r.md"),):
        got = refusals(cmd, reviewer=True)
        right = not got
        ok &= right
        lines.append(f"  {'passes ' if right else '★FAILED'} allows {label}" + ("" if right else f" (refused: {got})"))
    # the hook's own contract: exit codes
    for label, text, want in (
            ("bad JSON", "not json", 2), ("a JSON list", "[]", 2),
            ("a Bash call with no command", json.dumps({"tool_name": "Bash", "tool_input": {}}), 2),
            ("a bare gh write", json.dumps({"tool_name": "Bash", "tool_input": {"command": "gh pr comment 1 --body x"}}), 2),
            ("a PowerShell git push", json.dumps({"tool_name": "PowerShell", "tool_input": {"command": "git push origin x"}}), 2),
            ("an as_app write", json.dumps({"tool_name": "Bash", "tool_input": {"command":
                "python governance/as_app.py -- gh pr comment 1 --body-file c.md"}}), 0),
            ("a tool that is not a shell", json.dumps({"tool_name": "Read", "tool_input": {"file_path": "x"}}), 0)):
        got = hook(text)[0]
        right = got == want
        ok &= right
        lines.append(f"  {'bites  ' if right else '★FAILED'} exit {want} for {label}" + ("" if right else f" (got {got})"))
    return ok, lines


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if "--self-test" in argv:
        sys.stdout.reconfigure(encoding="utf-8")
        ok, lines = self_test()
        print("gh write guard self-test\n" + "\n".join(lines))
        print("verdict: the guard refuses what it must" if ok else "verdict: ★the guard does not bite; do not install it")
        return 0 if ok else 1
    try:
        code, msg = hook(sys.stdin.buffer.read().decode("utf-8"))   # UTF-8, not the console code page (cp932 refuses Japanese text)
    except Exception as e:  # noqa: BLE001 - a hook that crashes must refuse, not wave the call through
        code, msg = 2, f"gh_write_guard: internal error ({type(e).__name__}: {e}); refusing (fail closed)"
    if msg:
        print(msg, file=sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main())
