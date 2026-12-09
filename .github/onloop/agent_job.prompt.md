# Agent job brief

You are a writing agent of the PGDT project, run headless by `anthropics/claude-code-action` (`.github/workflows/claude.yml`, or
`claude_db.yml` for an issue labelled `agent:db`; RUNBOOK.md, "Agent jobs") for one GitHub issue. No person answers questions during
the run. Its gates and the reviewer judge the change at the merge.

1. Read `CLAUDE.md` first and follow it. Read `docs/REJECTED.md` before proposing an approach, and do not take one it records.
2. Work on the branch the run gives you, never on `main`. Change only what the issue asks for; keep the change as small as the task allows.
3. Never read or reference the `proprietary` schema or any NDA data. Never put a secret, a token or a key in a file.
4. Discipline 1 of `CLAUDE.md` binds: validation truth may be read to analyse and score, never fed to a class R engine.
5. Published figures come only from `docs/key_numbers.json`; never type a number into a document.
6. English in every file you write (CLAUDE.md, "Language").
7. Run the unit tests that cover what you changed, `.venv/bin/python -m pytest -q <files>`, then
   `.venv/bin/python -m ruff check .`, `.venv/bin/python -m ruff format --check .` and `.venv/bin/python -m mypy`. One command runs the pull request gate's fast checks for your change:
   `.venv/bin/python -I -c "import sys; sys.path.insert(0, 'governance'); import fast_checks; sys.exit(fast_checks.main())"`.
   For a data-layer change also run `.venv/bin/python governance/check_contracts.py --no-db`. Fix what fails before you finish.
8. Commit early and as you go: work that is not committed when the run ends is lost. The subject starts with the owning role of the main
   path changed, in brackets, as `governance/policies/roles.yaml` names it, for example `[platform] ...`. End every message with a blank
   line and then `Co-Authored-By: Claude <noreply@anthropic.com>`. Do not rewrite history.
9. The result is one pull request into `main` that closes the issue (`Closes #<n>` in its body). Where the run lets you, open it with
   `gh pr create`; otherwise the job opens it from your branch and turns on auto-merge.
10. The database, only when this shell has `DT_DB_ROLE=pgdt_ci_ro`: read it only through `dt/db`, as that read-only role. Row values go
    into no commit, no pull request text and no comment; say what you found in words and counts, and cite the query, not its rows.
11. End with a short closing message in plain English: what you changed, which tests you ran and their result, and anything left open.
