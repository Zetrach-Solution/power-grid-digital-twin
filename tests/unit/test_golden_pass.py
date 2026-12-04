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
    check = next(s for s in steps if str(s.get("name", "")).startswith("golden reference"))
    save = steps[names.index("the golden reference's pass, kept for the next run")]
    assert names.index("contracts") < steps.index(restore) < steps.index(check) < steps.index(save)
    assert restore["uses"].startswith("actions/cache/restore@") and save["uses"].startswith("actions/cache/save@")
    assert restore["uses"].split("@")[1] == save["uses"].split("@")[1]
    for s in (restore, save):
        assert s["continue-on-error"] is True and s["timeout-minutes"] <= 2
        assert s["with"]["path"] == "${{ runner.temp }}/golden-pass"
    assert restore["with"]["restore-keys"] == "pgdt-golden-pass-" and save["with"]["key"].startswith("pgdt-golden-pass-${{ github.run_id }}")
    assert check["env"] == {sc.GOLDEN_ENV_PATH: "${{ runner.temp }}/golden-pass/golden_pass.json"} and check["if"] == "${{ steps.scope.outputs.needed != 'false' }}"
    assert "governance/golden.py --check" in check["run"] and 'echo "recorded=true" >> "$GITHUB_OUTPUT"' in check["run"]
    assert save["if"] == "${{ !cancelled() && steps.golden.outputs.recorded == 'true' }}" and check["id"] == "golden"


@pytest.mark.parametrize("existing, writes, rc, recorded", [(None, "new", 0, True), ("old", "old", 0, False), ("old", "new", 0, True), (None, None, 0, False),
                                                             ("old", None, 1, False)])
def test_the_check_step_says_recorded_only_when_the_check_wrote_a_new_record(tmp_path, existing, writes, rc, recorded):
    """The step, run by bash -e as GitHub runs it, against a stand-in for .venv/bin/python: a skipped check (the record unchanged) saves nothing again."""
    import os
    import subprocess

    from bash_support import usable_bash
    bash = usable_bash()
    if bash is None:
        pytest.skip("no usable bash")
    steps = yaml.safe_load((ROOT / ".github" / "workflows" / "gates.yml").read_text(encoding="utf-8"))["jobs"]["gates"]["steps"]
    run = next(s for s in steps if s.get("id") == "golden")["run"]
    record, out = tmp_path / "pass" / "golden_pass.json", tmp_path / "github_output"
    record.parent.mkdir()
    out.write_text("", encoding="utf-8")
    if existing:
        record.write_text(existing, encoding="utf-8")
    fake = tmp_path / ".venv" / "bin" / "python"
    fake.parent.mkdir(parents=True)
    body = (f'printf %s {writes} > "$PGDT_GOLDEN_CACHE"\n' if writes else "") + f"exit {rc}\n"
    fake.write_text("#!/usr/bin/env bash\n" + body, encoding="utf-8", newline="\n")
    fake.chmod(0o755)
    env = {**os.environ, "PGDT_GOLDEN_CACHE": record.as_posix(), "GITHUB_OUTPUT": out.as_posix()}
    r = subprocess.run([bash, "--noprofile", "--norc", "-eo", "pipefail", "-c", run], cwd=str(tmp_path), env=env, capture_output=True, text=True, timeout=60)
    assert (r.returncode == 0) == (rc == 0), r.stderr
    assert ("recorded=true" in out.read_text(encoding="utf-8")) == recorded
