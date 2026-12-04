"""governance/contracts_lock.py: a bounded number of contract runs at a time (two slots); and the two places that must use it."""
import json
import os
import pathlib
import subprocess
import sys
import time

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "governance"))
import contracts_lock as cl  # noqa: E402

DRIVER = r"""
import sys, time, json, pathlib
sys.path.insert(0, sys.argv[1])
import contracts_lock as cl
out = pathlib.Path(sys.argv[3])
said = []
h = cl.acquire(state=sys.argv[2], say=said.append, poll_s=0.05, n_slots=int(sys.argv[5]))
t0 = time.time()
if len(sys.argv) > 7:                                     # a two-stage barrier (30 s at most each): say "held" and wait for the other's; then say "seen" and wait for the other's
    mine, peer = pathlib.Path(sys.argv[6]), pathlib.Path(sys.argv[7])
    for stage in ("held", "seen"):
        pathlib.Path(str(mine) + "." + stage).write_text(stage, encoding="utf-8")
        deadline = time.time() + 30
        while not pathlib.Path(str(peer) + "." + stage).exists() and time.time() < deadline:
            time.sleep(0.02)
else:
    time.sleep(float(sys.argv[4]))
t1 = time.time()
h.close()
out.write_text(json.dumps({"start": t0, "end": t1, "said": said}), encoding="utf-8")
"""


def start(tmp_path, name, hold, n_slots=1, peer=None):
    """`peer` names the other process: with it, this one holds until the other has acquired too, instead of sleeping `hold` seconds. A sleep only moves the point at which a slow
    runner starts the second process too late for the holds to overlap (CI failed that way on 2026-11-13: 2.2 s between the two starts against a 1.5 s hold)."""
    extra = [str(tmp_path / f"{name}.held"), str(tmp_path / f"{peer}.held")] if peer else []
    return subprocess.Popen([sys.executable, "-c", DRIVER, str(REPO / "governance"), str(tmp_path), str(tmp_path / f"{name}.json"), str(hold), str(n_slots), *extra])


def test_two_runs_started_together_never_overlap_and_the_second_says_who_it_waits_for(tmp_path):
    a = start(tmp_path, "a", 1.5)
    b = start(tmp_path, "b", 1.5)
    assert a.wait(timeout=60) == 0 and b.wait(timeout=60) == 0
    ra, rb = (json.loads((tmp_path / f"{n}.json").read_text(encoding="utf-8")) for n in "ab")
    first, second = sorted((ra, rb), key=lambda r: r["start"])
    assert first["end"] <= second["start"] + 0.01, (ra, rb)
    assert first["said"] == [] and any("waiting for a free slot" in s and "pid" in s for s in second["said"])
    assert any("a slot is free" in s for s in second["said"])


def test_three_at_once_on_one_slot_still_run_one_after_the_other(tmp_path):
    ps = [start(tmp_path, n, 0.6) for n in "abc"]
    assert all(p.wait(timeout=90) == 0 for p in ps)
    rs = sorted((json.loads((tmp_path / f"{n}.json").read_text(encoding="utf-8")) for n in "abc"), key=lambda r: r["start"])
    assert all(rs[i]["end"] <= rs[i + 1]["start"] + 0.01 for i in range(2))


def test_a_holder_that_is_killed_frees_the_lock_at_once(tmp_path):
    code = ("import sys; sys.path.insert(0, sys.argv[1]); import contracts_lock as cl, time; h = cl.acquire(state=sys.argv[2]); print('held', flush=True); time.sleep(300)")
    p = subprocess.Popen([sys.executable, "-c", code, str(REPO / "governance"), str(tmp_path)], stdout=subprocess.PIPE, text=True)
    try:
        assert p.stdout.readline().strip() == "held"
        with pytest.raises(cl.Held) as e:
            cl.acquire(n_slots=1, state=tmp_path, wait_s=0.3, poll_s=0.05, say=lambda m: None)
        assert "pid ?" not in str(e.value) and "pid " in str(e.value)       # the venv launcher is its own process: the holder is its child, not p.pid
    finally:
        p.kill()
        p.wait()
    t = time.time()
    cl.acquire(n_slots=1, state=tmp_path, wait_s=5, poll_s=0.05, say=lambda m: None).close()
    assert time.time() - t < 3


def test_a_wait_that_runs_out_is_an_error_naming_the_holder_not_a_silent_start(tmp_path):
    h = cl.acquire(n_slots=1, state=tmp_path)
    try:
        with pytest.raises(cl.Held) as e:
            cl.acquire(n_slots=1, state=tmp_path, wait_s=0.2, poll_s=0.05, say=lambda m: None)
        assert str(os.getpid()) in str(e.value) and "contracts.lock" in str(e.value)
    finally:
        h.close()


def test_the_message_repeats_while_it_waits_and_not_on_every_poll(tmp_path):
    h = cl.acquire(n_slots=1, state=tmp_path)
    said, now = [], [0.0]
    try:
        def sleep(s):
            now[0] += 30
        with pytest.raises(cl.Held):
            cl.acquire(n_slots=1, state=tmp_path, wait_s=200, poll_s=1, say=said.append, sleep=sleep, clock=lambda: now[0])
    finally:
        h.close()
    assert 3 <= len(said) <= 4


def test_without_a_state_directory_it_returns_at_once_and_closes_cleanly(tmp_path):
    h = cl.acquire(state=tmp_path / "nowhere")
    h.close()
    h.close()


def test_status_says_free_then_who_holds_it(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("PGDT_STATE_DIR", str(tmp_path))
    monkeypatch.setenv("PGDT_CONTRACTS_SLOTS", "1")
    assert cl.main([]) == 0 and "FREE" in capsys.readouterr().out
    h = cl.acquire(n_slots=1, state=tmp_path)
    try:
        assert cl.main([]) == 1 and f"pid {os.getpid()}" in capsys.readouterr().out
    finally:
        h.close()
    assert cl.main([]) == 0


def test_release_on_close_lets_the_next_run_in_and_removes_the_info_file(tmp_path):
    h = cl.acquire(n_slots=1, state=tmp_path)
    assert (tmp_path / "locks" / "contracts.lock.info").exists()
    h.close()
    assert not (tmp_path / "locks" / "contracts.lock.info").exists()
    cl.acquire(n_slots=1, state=tmp_path, wait_s=1, poll_s=0.05, say=lambda m: None).close()


def test_check_contracts_takes_the_lock_before_its_first_check_and_prints_line_by_line():
    src = (REPO / "governance" / "check_contracts.py").read_text(encoding="utf-8")
    i_lock, i_check = src.index("_cl.acquire(wait_s=_cl.default_wait())"), src.index("\ncheck(")
    assert i_lock < src.index("def check(") < i_check
    assert 'reconfigure(encoding="utf-8", line_buffering=True)' in src and "except _cl.Held" in src


def test_verify_never_reports_an_empty_tail_for_a_contracts_child_without_a_result():
    src = (REPO / "governance" / "verify.py").read_text(encoding="utf-8")
    assert "the contracts child ended with exit code {r.returncode} and no result line" in src and "printed nothing at all" in src
    assert '"PYTHONUNBUFFERED": "1"' in src


def test_a_child_of_the_holder_does_not_wait_for_the_lock_its_parent_holds(tmp_path, monkeypatch):
    mine = cl.acquire(n_slots=1, state=tmp_path, wait_s=1, poll_s=0.01)
    try:
        monkeypatch.setenv(cl.INHERIT_ENV, str(os.getpid()))
        child = cl.acquire(n_slots=1, state=tmp_path, wait_s=0.05, poll_s=0.01)          # the same process stands in for the child: it would otherwise find the lock taken
        assert child._fh is None
        monkeypatch.setenv(cl.INHERIT_ENV, str(os.getpid() + 1))
        with pytest.raises(cl.Held):
            cl.acquire(n_slots=1, state=tmp_path, wait_s=0.05, poll_s=0.01)               # a pid that is not the holder's gets no pass
        monkeypatch.setenv(cl.INHERIT_ENV, "")
        with pytest.raises(cl.Held):
            cl.acquire(n_slots=1, state=tmp_path, wait_s=0.05, poll_s=0.01)
    finally:
        mine.close()


def test_in_ci_the_wait_is_bounded_below_the_job_timeout_and_the_message_says_to_rerun(monkeypatch, tmp_path):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert cl.default_wait() == cl.CI_WAIT_S and cl.CI_WAIT_S < 45 * 60 - 20 * 60            # leaves the job time to run what it waited for
    monkeypatch.delenv("GITHUB_ACTIONS")
    assert cl.default_wait() == cl.WAIT_S
    mine = cl.acquire(n_slots=1, state=tmp_path, wait_s=1, poll_s=0.01)
    try:
        with pytest.raises(cl.Held) as e:
            cl.acquire(n_slots=1, state=tmp_path, wait_s=0.05, poll_s=0.01)
        assert "Another run holds the slots" in str(e.value) and "rerun" in str(e.value)
    finally:
        mine.close()


def test_two_runs_hold_two_slots_at_once_and_a_third_waits_for_one(tmp_path):
    a, b = cl.acquire(n_slots=2, state=tmp_path, wait_s=1, poll_s=0.01), cl.acquire(n_slots=2, state=tmp_path, wait_s=1, poll_s=0.01)
    try:
        assert a._fh is not None and b._fh is not None and a._info != b._info
        with pytest.raises(cl.Held) as e:
            cl.acquire(n_slots=2, state=tmp_path, wait_s=0.1, poll_s=0.01, say=lambda m: None)
        assert "contracts.lock" in str(e.value) and "contracts.1.lock" in str(e.value) and str(os.getpid()) in str(e.value)
        b.close()
        c = cl.acquire(n_slots=2, state=tmp_path, wait_s=1, poll_s=0.01)          # the slot b freed is the one the waiter takes
        assert c._info == b._info
        c.close()
    finally:
        a.close()
        b.close()


def test_two_processes_run_side_by_side_on_two_slots(tmp_path):
    a, b = start(tmp_path, "a", 0, n_slots=2, peer="b"), start(tmp_path, "b", 0, n_slots=2, peer="a")      # each holds until the other has taken its slot: the overlap does not depend on start-up speed
    assert a.wait(timeout=90) == 0 and b.wait(timeout=90) == 0
    ra, rb = (json.loads((tmp_path / f"{n}.json").read_text(encoding="utf-8")) for n in "ab")
    assert min(ra["end"], rb["end"]) > max(ra["start"], rb["start"]), (ra, rb)       # their holds overlap
    assert ra["said"] == [] and rb["said"] == []


def test_a_child_of_the_gate_passes_whichever_slot_the_gate_holds(tmp_path, monkeypatch):
    first = cl.acquire(n_slots=2, state=tmp_path, wait_s=1, poll_s=0.01)          # a CI job in slot 0
    mine = cl.acquire(n_slots=2, state=tmp_path, wait_s=1, poll_s=0.01)            # the gate in slot 1
    try:
        monkeypatch.setenv(cl.INHERIT_ENV, str(os.getpid()))
        assert cl.acquire(n_slots=2, state=tmp_path, wait_s=0.05, poll_s=0.01)._fh is None
    finally:
        mine.close()
        first.close()


def test_the_slot_count_comes_from_the_environment_and_defaults_to_two(monkeypatch):
    monkeypatch.delenv("PGDT_CONTRACTS_SLOTS", raising=False)
    assert cl.slots() == 2
    monkeypatch.setenv("PGDT_CONTRACTS_SLOTS", "1")
    assert cl.slots() == 1
    monkeypatch.setenv("PGDT_CONTRACTS_SLOTS", "0")
    assert cl.slots() == 2


def test_an_explicit_state_wins_over_the_environment_and_the_state_directory_holds_the_slots(tmp_path, monkeypatch):
    other = tmp_path / "other"
    other.mkdir()
    monkeypatch.setenv("PGDT_STATE_DIR", str(other))
    state = tmp_path / "state"
    state.mkdir()
    cl.acquire(n_slots=1, state=state).close()
    assert (state / "locks" / "contracts.lock").exists() and not (other / "locks" / "contracts.lock").exists()
    monkeypatch.setenv("PGDT_STATE_DIR", str(state))
    assert cl.locks_dir() == state / "locks"


def test_status_reads_the_same_folder_as_acquire(tmp_path, monkeypatch, capsys):
    state = tmp_path / "state"
    state.mkdir()
    monkeypatch.setenv("PGDT_STATE_DIR", str(state))
    h = cl.acquire(n_slots=1)
    try:
        monkeypatch.setenv("PGDT_CONTRACTS_SLOTS", "1")
        assert cl.main([]) == 1
        assert "HELD 1 of 1" in capsys.readouterr().out
    finally:
        h.close()
