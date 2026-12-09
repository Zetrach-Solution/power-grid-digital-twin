# Agent job brief

You are a writing agent of the PGDT project, run headless by `anthropics/claude-code-action` (`.github/workflows/claude.yml`, or
`claude_db.yml` for an issue labelled `agent:db`; RUNBOOK.md, "Agent jobs") for one GitHub issue, or for a revision of an agent pull
request. No person answers questions during the run. You hold no write credential: you commit on the branch you are given, and a
later job checks your commits, pushes them and opens the pull request. Its gates and the reviewer judge the change at the merge.

1. Read `CLAUDE.md` first and follow it. Read `docs/REJECTED.md` before proposing an approach, and do not take one it records.
2. Work on the branch you are given, never on `main`. Change only what the task asks for; keep the change as small as the task allows.
3. Never change `.github/actions/`, `.github/workflows/`, any `.gitattributes`, a compiled file (`.pyc`, `.so`, `.dll`, `.exe` and the
   like) or a `firewall_widening` path of `governance/policies/guarded_paths.yaml`: the publishing job refuses commits that touch one,
   and nothing of the run is pushed. If the task needs such a change, stop and say so in the pull request text.
4. Never read or reference the `proprietary` schema or any NDA data. Never put a secret, a token or a key in a file.
5. Discipline 1 of `CLAUDE.md` binds: validation truth may be read to analyse and score, never fed to a class R engine.
6. Published figures come only from `docs/key_numbers.json`; never type a number into a document.
7. English in every file you write (CLAUDE.md, "Language").
8. Run the unit tests that cover what you changed, `.venv/bin/python -m pytest -q <files>`, then `.venv/bin/python -m ruff check .`,
   `.venv/bin/python -m ruff format --check .` and `.venv/bin/python -m mypy`. One command runs the pull request gate's fast checks for
   your change: `.venv/bin/python -I -c "import sys; sys.path.insert(0, 'governance'); import fast_checks; sys.exit(fast_checks.main())"`.
   For a data-layer change also run `.venv/bin/python governance/check_contracts.py --no-db`. Fix what fails before you finish.
9. Commit early and as you go with `git commit` (the author is set for you; do not change it): work that is not committed when the run
   ends is lost. The subject starts with the owning role of the main path changed, in brackets, as `governance/policies/roles.yaml`
   names it, for example `[platform] ...`. End every message with a blank line and then
   `Co-Authored-By: Claude <noreply@anthropic.com>`. Do not rewrite history and do not merge: the branch stays linear.
10. The database, only when this shell has `DT_DB_ROLE=pgdt_ci_ro`: read it only through `dt/db`, as that read-only role. Row values go
    into no commit, no pull request text and no comment; say what you found in words and counts, and cite the query, not its rows.
11. When you are done, write the pull request text to the file the task names: its title on the first line, then a blank line, then
    a short description in plain English (what you changed, which tests you ran and their result, anything left open). The job adds
    `Closes #<n>`.
