"""The agent job's commits onto main as it is now (governance/publish_rebase.py; issue #749), on a temporary git repository."""
import json
import pathlib
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "governance"))
import publish_rebase as pr  # noqa: E402

OTHER = ("-c", "user.name=someone", "-c", "user.email=someone@example.com")
BOT = ("-c", f"user.name={pr.BOT_NAME}", "-c", f"user.email={pr.BOT_EMAIL}")


def git(repo, *args, who=OTHER):
    r = subprocess.run(["git", "-C", str(repo), "-c", "commit.gpgSign=false", "-c", "core.hooksPath=/dev/null", "-c", "core.autocrlf=false",
                        *who, *args], capture_output=True, text=True, check=True)
    return r.stdout.strip()


def commit(repo, name, text, who=OTHER):
    (repo / name).write_text(text, encoding="utf-8")
    git(repo, "add", name, who=who)
    git(repo, "commit", "-q", "-m", f"change {name}", who=who)
    return git(repo, "rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path):
    """main with one commit; the model's branch `work` with one commit of the bot's on it."""
    r = tmp_path / "repo"
    r.mkdir()
    git(r, "init", "-q", "-b", "main")
    commit(r, "a.txt", "one\ntwo\n")
    git(r, "switch", "-q", "-c", "work")
    commit(r, "b.txt", "the model's\n", who=BOT)
    git(r, "switch", "-q", "main")
    return r


def test_commits_that_start_from_main_stay_as_they_are(repo):
    head = git(repo, "rev-parse", "work")
    out = pr.rebase("main", "work", repo)
    assert out == {"state": "current", "head": head, "base": git(repo, "rev-parse", "main"), "onto": git(repo, "rev-parse", "main")}


def test_a_clean_rebase_puts_the_commits_on_main_as_the_bot_and_runs_no_hook(repo):
    old = git(repo, "rev-parse", "work")
    fork = git(repo, "rev-parse", "main")
    main = commit(repo, "c.txt", "main moved\n")
    hooks = repo / ".git" / "hooks"
    for name in ("post-checkout", "pre-rebase", "post-rewrite"):
        (hooks / name).write_text("#!/bin/sh\ntouch \"$(git rev-parse --git-common-dir)/hook-ran\"\n", encoding="utf-8", newline="\n")
        (hooks / name).chmod(0o755)
    out = pr.rebase("main", "work", repo)
    assert out["state"] == "rebased" and out["onto"] == main and out["base"] == main and out["head"] != old
    assert git(repo, "rev-parse", f"{out['head']}^") == main                                  # one commit, on main as it is now
    assert git(repo, "log", "-1", "--format=%ae %ce", out["head"]) == f"{pr.BOT_EMAIL} {pr.BOT_EMAIL}"
    assert git(repo, "show", f"{out['head']}:b.txt") == "the model's" and git(repo, "show", f"{out['head']}:c.txt") == "main moved"
    assert git(repo, "rev-parse", "work") == old and git(repo, "merge-base", old, main) == fork   # the model's commits are not moved
    assert not (repo / ".git" / "hook-ran").exists()
    assert len(git(repo, "worktree", "list").splitlines()) == 1                               # the temporary worktree is gone


def test_a_conflict_keeps_the_commits_as_the_model_made_them(repo):
    fork = git(repo, "rev-parse", "main")
    git(repo, "switch", "-q", "work")
    old = commit(repo, "a.txt", "one\nthe model's two\n", who=BOT)
    git(repo, "switch", "-q", "main")
    main = commit(repo, "a.txt", "one\nmain's two\n")
    out = pr.rebase("main", old, repo)
    assert out == {"state": "conflict", "head": old, "base": fork, "onto": main}
    assert len(git(repo, "worktree", "list").splitlines()) == 1
    assert git(repo, "status", "--porcelain") == "" and git(repo, "rev-parse", "--abbrev-ref", "HEAD") == "main"


def test_main_prints_the_result_as_json_and_refuses_commits_with_no_common_history(repo, capsys):
    assert pr.main(["--base", "main", "--head", "work", "--repo", str(repo)]) == 0
    assert json.loads(capsys.readouterr().out)["state"] == "current"
    git(repo, "switch", "-q", "--orphan", "alone")
    commit(repo, "z.txt", "unrelated\n", who=BOT)
    assert pr.main(["--base", "main", "--head", "alone", "--repo", str(repo)]) == 1
    assert "no history" in capsys.readouterr().err


def test_a_ref_that_reads_as_an_option_is_refused(repo):
    with pytest.raises(ValueError):
        pr.rebase("main", "--upload-pack=x", repo)
