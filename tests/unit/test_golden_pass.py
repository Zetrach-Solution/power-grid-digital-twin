"""The golden reference's record of its last pass (governance/golden.py --check with PGDT_GOLDEN_CACHE; governance/state_cache.py, the state contracts' mechanism):
the check is skipped, saying why, only while the database fingerprint and every input are those of a recorded pass; anything else reads the stored state in full."""
import json
import pathlib
import sys
import time

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "governance"))
import golden  # noqa: E402
import state_cache as sc  # noqa: E402

FP = {"lsn": "A9/20B54A18", "started": "2026-10-31 08:28:15+09", "unlogged": 0, "writes": 7}
SNAP = {"regions": {"tepco": {"rows": 1}}}


@pytest.fixture
def world(monkeypatch, tmp_path):
    """golden.py against a stand-in database: its fingerprint and its stored state are what the test says; the record lives under tmp_path."""
    state = {"fp": dict(FP), "snap": json.loads(json.dumps(SNAP)), "collected": 0}
    ref = tmp_path / "fy2024.json"
    ref.write_text(json.dumps({"_meta": {"inputs_hash_rule": "lf"}, **SNAP}), encoding="utf-8")
    monkeypatch.setattr(golden, "GOLDEN", ref)
    monkeypatch.setattr(sc, "route", lambda env=None: ("dsn 0123456789abcdef", lambda sql: [[state["fp"]["lsn"], state["fp"]["started"], "0", str(state["fp"]["writes"])]]))

    def collect(rule="lf"):
        state["collected"] += 1
        return json.loads(json.dumps(state["snap"]))
    monkeypatch.setattr(golden, "collect", collect)
    monkeypatch.setattr(golden, "without_absent_private", lambda ref, cur: (ref, cur, []))
    monkeypatch.setattr(sys, "addaudithook", lambda hook: None)                      # the hook cannot be removed; Recorder's own tests cover it
    record = tmp_path / "golden_pass.json"
    monkeypatch.setenv(sc.GOLDEN_ENV_PATH, str(record))
    monkeypatch.setattr(sys, "argv", ["golden.py", "--check"])
    state["record"] = record
    return state


def test_a_pass_is_recorded_and_the_next_check_on_the_same_state_is_skipped_saying_why(world, capsys):
    assert golden.main() == 0 and world["collected"] == 1
    rec = json.loads(world["record"].read_text(encoding="utf-8"))
    assert rec["kind"] == sc.GOLDEN_KIND and rec["container"] == "dsn 0123456789abcdef" and rec["fingerprint"] == sc.core(FP)
    assert {"governance/golden.py", "governance/state_cache.py", "requirements_lock.txt"} <= set(rec["files"])
    assert set(golden.ENGINE_INPUTS) <= set(rec["files"])                              # the engine's input files, present or absent
    assert any(f.startswith("dt/engine/") for f in rec["files"]) and any(f.startswith("dt/db/") for f in rec["files"])
    assert "pass recorded for reuse" in capsys.readouterr().out
    assert golden.main() == 0 and world["collected"] == 1                             # not read again
    assert "SKIP: the stored state was not read again: reused the pass of" in capsys.readouterr().out


def test_the_check_prints_its_own_time_last_whichever_way_it_ends(world, capsys):
    """`golden: <n> s` closes the output of a full read, a reused pass and a drift, so the database job's log shows what golden cost beside or after the contracts."""
    import re
    last = lambda: capsys.readouterr().out.rstrip().splitlines()[-1]                  # noqa: E731
    assert golden.main() == 0 and re.fullmatch(r"golden: \d+ s", last())
    assert golden.main() == 0 and world["collected"] == 1 and re.fullmatch(r"golden: \d+ s", last())     # the recorded pass, reused
    world["snap"]["regions"]["tepco"]["rows"] = 2
    world["fp"]["lsn"] = "A9/20B54A99"
    assert golden.main() == 1 and re.fullmatch(r"golden: \d+ s", last())


def test_a_written_database_reads_the_state_again(world, capsys):
    golden.main()
    world["fp"]["lsn"] = "A9/20B54A99"
    assert golden.main() == 0 and world["collected"] == 2
    assert "read in full: the database has been written since the recorded pass" in capsys.readouterr().out


def test_a_drift_fails_and_removes_the_record(world, capsys):
    golden.main()
    world["fp"]["lsn"] = "A9/20B54A99"
    world["snap"]["regions"]["tepco"]["rows"] = 2
    assert golden.main() == 1 and not world["record"].exists()                          # a stale pass is never left behind
    assert "pass not recorded: the check failed: golden" in capsys.readouterr().out


def test_a_write_during_the_check_is_not_recorded(world, monkeypatch):
    seq = iter([dict(FP), dict(FP, writes=8)])                                          # before and after the run: the database's row counts moved
    monkeypatch.setattr(sc, "route", lambda env=None: ("dsn x", lambda sql: [[(f := next(seq))["lsn"], f["started"], "0", str(f["writes"])]]))
    assert golden.main() == 0 and not world["record"].exists()


def test_a_changed_input_reads_the_state_again(world, monkeypatch, tmp_path, capsys):
    golden.main()
    rec = json.loads(world["record"].read_text(encoding="utf-8"))
    rec["hash"] = "0" * 64                                                               # as if a watched file had changed since
    world["record"].write_text(json.dumps(rec), encoding="utf-8")
    assert golden.main() == 0 and world["collected"] == 2
    assert "a file the state contracts read has changed" in capsys.readouterr().out


def test_without_the_variable_the_check_is_the_ordinary_one(world, monkeypatch):
    monkeypatch.delenv(sc.GOLDEN_ENV_PATH)
    assert golden.main() == 0 and golden.main() == 0 and world["collected"] == 2 and not world["record"].exists()


def test_a_record_of_one_kind_is_never_reused_for_the_other(tmp_path):
    (tmp_path / "a.txt").write_bytes(b"x\n")
    rec = {"v": sc.VERSION, "container": "db", "fingerprint": sc.core(FP), "files": ["a.txt"], "dirs": [], "hash": sc.hash_inputs(tmp_path, ["a.txt"], []),
           "at_epoch": time.time()}
    assert sc.decide(rec, FP, "db", tmp_path)[0] and not sc.decide(rec, FP, "db", tmp_path, kind=sc.GOLDEN_KIND)[0]
    golden_rec = dict(rec, kind=sc.GOLDEN_KIND)
    assert sc.decide(golden_rec, FP, "db", tmp_path, kind=sc.GOLDEN_KIND)[0]
    assert sc.decide(golden_rec, FP, "db", tmp_path)[1] == "the record is of another kind"


def test_the_dsn_routes_own_psql_client_is_allowed_and_another_process_is_not(tmp_path):
    rec = sc.Recorder({sc.GOLDEN_KIND}, tmp_path)
    rec.enter(sc.GOLDEN_KIND)
    rec.hook("subprocess.Popen", ("/usr/bin/psql", ["/usr/bin/psql", "-d", "host=x user=pgdt_ci_ro", "-tA", "-c", "select 1"], None, None))
    assert not rec.uncacheable
    rec.hook("subprocess.Popen", ("/usr/bin/git", ["/usr/bin/git", "status"], None, None))
    assert rec.uncacheable and "git" in rec.uncacheable[0]


def test_the_database_job_keeps_the_record_in_githubs_cache_around_the_check():
    """Restored before the check from this branch's saves or main's, saved only after a check that wrote a new record; neither cache step can fail the job or hold it."""
    steps = yaml.safe_load((ROOT / ".github" / "workflows" / "gates.yml").read_text(encoding="utf-8"))["jobs"]["gates"]["steps"]
    names = [s.get("name", "") for s in steps]
    restore = steps[names.index("the golden reference's last recorded pass")]
    check = next(s for s in steps if s.get("id") == "golden")
    save = steps[names.index("the golden reference's pass, kept for the next run")]
    assert steps.index(restore) < steps.index(check) < steps.index(save) and check["name"] == "contracts and the golden reference"
    assert restore["uses"].startswith("actions/cache/restore@") and save["uses"].startswith("actions/cache/save@")
    assert restore["uses"].split("@")[1] == save["uses"].split("@")[1]
    for s in (restore, save):
        assert s["continue-on-error"] is True and s["timeout-minutes"] <= 2
        assert s["with"]["path"] == "${{ runner.temp }}/golden-pass"
    assert restore["with"]["restore-keys"] == "pgdt-golden-pass-" and save["with"]["key"].startswith("pgdt-golden-pass-${{ github.run_id }}")
    assert check["env"][sc.GOLDEN_ENV_PATH] == "${{ runner.temp }}/golden-pass/golden_pass.json" and check["if"] == "${{ steps.scope.outputs.needed != 'false' }}"
    assert "governance/golden.py --check" in check["run"] and 'echo "recorded=true" >> "$GITHUB_OUTPUT"' in check["run"]
    assert save["if"] == "${{ !cancelled() && steps.golden.outputs.recorded == 'true' }}" and check["id"] == "golden"


def _run_step(tmp_path, golden, contracts, scope, env_extra=None):
    """The database job's contracts-and-golden step, run by bash -e as GitHub runs it, in tmp_path, against stand-ins for .venv/bin/python and uv. `golden` and
    `contracts` are the stand-ins' shell bodies; `scope` is what the stand-in does for governance/contract_scope.py. None when no usable bash is there."""
    import os
    import subprocess

    from bash_support import usable_bash
    bash = usable_bash()
    if bash is None:
        return None
    steps = yaml.safe_load((ROOT / ".github" / "workflows" / "gates.yml").read_text(encoding="utf-8"))["jobs"]["gates"]["steps"]
    run = next(s for s in steps if s.get("id") == "golden")["run"]
    fake = tmp_path / ".venv" / "bin" / "python"
    fake.parent.mkdir(parents=True)
    body = (f'case "$1" in\n  governance/golden.py) {golden} ;;\n  governance/check_contracts.py) {contracts} ;;\n'
            f'  governance/contract_scope.py) {scope} ;;\nesac\nexit 9\n')
    fake.write_text("#!/usr/bin/env bash\n" + body, encoding="utf-8", newline="\n")
    fake.chmod(0o755)
    shim = tmp_path / "shim"
    shim.mkdir()
    (shim / "uv").write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8", newline="\n")
    (shim / "uv").chmod(0o755)
    temp = tmp_path / "runner_temp"
    temp.mkdir()
    env = {k: v for k, v in os.environ.items() if k != "PGDT_CONTRACTS_FULL"}
    env.update({"GITHUB_OUTPUT": (tmp_path / "github_output").as_posix(), "RUNNER_TEMP": temp.as_posix(), "GITHUB_EVENT_NAME": "pull_request",
                "PATH": str(shim) + os.pathsep + os.environ.get("PATH", ""), **(env_extra or {})})
    (tmp_path / "github_output").write_text("", encoding="utf-8")
    return subprocess.run([bash, "--noprofile", "--norc", "-eo", "pipefail", "-c", run], cwd=str(tmp_path), env=env, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=120)          # the step prints an em dash: the locale's codec (cp932) would lose the output


@pytest.mark.parametrize("existing, writes, rc, recorded, contracts, state", [(None, "new", 0, True, 0, "false"), ("old", "old", 0, False, 0, "false"),
                                                                              ("old", "new", 0, True, 0, "false"), (None, None, 0, False, 0, "false"),
                                                                              ("old", None, 1, False, 0, "false"), (None, "new", 0, True, 1, "false"),
                                                                              (None, "new", 0, True, 1, "true"), ("old", None, 1, False, 0, "true")])
def test_the_check_step_says_recorded_only_when_the_check_wrote_a_new_record(tmp_path, existing, writes, rc, recorded, contracts, state):
    """A skipped check (the record unchanged) saves nothing again, and the step fails when either the contracts or golden failed, golden beside the contracts or after
    them: its pass is recorded whatever the contracts say."""
    record = tmp_path / "pass" / "golden_pass.json"
    record.parent.mkdir()
    if existing:
        record.write_text(existing, encoding="utf-8")
    golden = ((f'printf %s {writes} > "$PGDT_GOLDEN_CACHE"; ' if writes else "") + f"exit {rc}")
    r = _run_step(tmp_path, "sleep 1; " + golden, f"exit {contracts}", f"echo {state}; exit 0", {"PGDT_GOLDEN_CACHE": record.as_posix()})
    if r is None:
        pytest.skip("no usable bash")
    assert (r.returncode == 0) == (rc == 0 and contracts == 0), r.stderr
    assert ("recorded=true" in (tmp_path / "github_output").read_text(encoding="utf-8")) == recorded
    assert "==== golden reference" in r.stdout and r.stdout.index("==== contracts") < r.stdout.index("==== golden reference")
    assert ("::error::golden reference" in r.stdout) == (rc != 0) and ("::error::contracts" in r.stdout) == (contracts != 0)


def _scope_repo(tmp_path, changed):
    """tmp_path as a git checkout of a pull request: the runner and the rule (governance/check_contracts.py, governance/contract_scope.py) on `origin/main`, and a
    working tree that changes `changed` against it, as the database job's checkout does."""
    import shutil
    import subprocess
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "core.autocrlf=false", "-c", "commit.gpgsign=false"]
    (tmp_path / "governance").mkdir()
    for f in ("check_contracts.py", "contract_scope.py"):
        shutil.copyfile(ROOT / "governance" / f, tmp_path / "governance" / f)
    for f in ("web/src/App.tsx", "docs/notes.md"):
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / f).write_text("x\n", encoding="utf-8")
    for args in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "base"], ["update-ref", "refs/remotes/origin/main", "HEAD"]):
        subprocess.run(git + args, cwd=str(tmp_path), check=True, capture_output=True)
    for f in changed:
        with open(tmp_path / f, "a", encoding="utf-8") as fh:
            fh.write("\n# changed\n")


@pytest.mark.parametrize("changed, after", [(["governance/check_contracts.py"], True), (["web/src/App.tsx", "docs/notes.md"], False)])
def test_golden_reads_after_the_contracts_when_the_state_contracts_run_and_beside_them_otherwise(tmp_path, changed, after):
    """On a pull request the step asks the real contract_scope.py (--runs-state-contracts --db-only, the runner's own rule over `git diff origin/main`) before it starts
    golden. A change to the runner runs the state contracts, whose full read of the estimation input and golden's scans slowed each other (#414): golden starts only after
    the contracts end. A change to web/ and docs/ cuts them: golden starts first and reads while the contracts run."""
    import sys as _sys
    _scope_repo(tmp_path, changed)
    py = pathlib.Path(_sys.executable).as_posix()
    golden = ('if [ -e "$RUNNER_TEMP/contracts.done" ]; then echo after > "$RUNNER_TEMP/order"; else echo beside > "$RUNNER_TEMP/order"; fi; exit 0')
    contracts = 'sleep 2; touch "$RUNNER_TEMP/contracts.done"; exit 0'
    r = _run_step(tmp_path, golden, contracts, f'exec "{py}" "$@"',
                  {"GITHUB_ACTIONS": "true", "GITHUB_BASE_REF": "main", "PGDT_GOLDEN_CACHE": (tmp_path / "pass" / "golden_pass.json").as_posix()})
    if r is None:
        pytest.skip("no usable bash")
    assert r.returncode == 0, r.stdout + r.stderr
    assert (tmp_path / "runner_temp" / "order").read_text(encoding="utf-8").strip() == ("after" if after else "beside")
    assert ("golden reads after the contracts" in r.stdout) == after and ("golden reads beside the contracts" in r.stdout) == (not after)


def test_no_answer_from_the_rule_runs_golden_after_the_contracts(tmp_path):
    golden = 'if [ -e "$RUNNER_TEMP/contracts.done" ]; then echo after > "$RUNNER_TEMP/order"; else echo beside > "$RUNNER_TEMP/order"; fi; exit 0'
    r = _run_step(tmp_path, golden, 'touch "$RUNNER_TEMP/contracts.done"; exit 0', "exit 3",
                  {"PGDT_GOLDEN_CACHE": (tmp_path / "pass" / "golden_pass.json").as_posix()})
    if r is None:
        pytest.skip("no usable bash")
    assert r.returncode == 0 and "(no answer)" in r.stdout
    assert (tmp_path / "runner_temp" / "order").read_text(encoding="utf-8").strip() == "after"
