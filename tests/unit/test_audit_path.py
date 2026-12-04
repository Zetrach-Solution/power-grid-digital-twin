"""The audit location release() writes to, and the check a served route needs before it is switched on."""
import json

from dt import disclosure


def test_default_when_unset():
    assert disclosure.audit_path({}) == disclosure.AUDIT


def test_setting_is_read_on_every_release(tmp_path, monkeypatch):
    target = tmp_path / "kept" / "audit.jsonl"
    monkeypatch.setenv(disclosure.AUDIT_ENV, str(target))
    d = disclosure.release("authenticated", "station_hourly", what="test")
    assert d.allowed
    line = json.loads(target.read_text(encoding="utf-8").splitlines()[0])
    assert line["audience"] == "authenticated" and line["grain"] == "station_hourly" and line["allowed"] is True


def test_a_refusal_is_recorded_too(tmp_path, monkeypatch):
    target = tmp_path / "audit.jsonl"
    monkeypatch.setenv(disclosure.AUDIT_ENV, str(target))
    d = disclosure.release("public", "station_hourly", what="test")
    assert not d.allowed
    assert json.loads(target.read_text(encoding="utf-8").splitlines()[0])["allowed"] is False


def test_problem_when_unset_relative_or_inside_the_tree(tmp_path):
    assert "not set" in disclosure.audit_problem({})
    assert "not set" in disclosure.audit_problem({disclosure.AUDIT_ENV: "  "})
    assert "absolute" in disclosure.audit_problem({disclosure.AUDIT_ENV: "audit.jsonl"})
    assert "working tree" in disclosure.audit_problem({disclosure.AUDIT_ENV: str(disclosure.ROOT / "artifacts" / "a.jsonl")})


def test_problem_when_not_writable(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x", encoding="utf-8")
    assert "not writable" in disclosure.audit_problem({disclosure.AUDIT_ENV: str(blocker / "audit.jsonl")})


def test_fit_location_gives_no_problem_and_the_check_writes_no_line(tmp_path):
    target = tmp_path / "kept" / "audit.jsonl"
    assert disclosure.audit_problem({disclosure.AUDIT_ENV: str(target)}) is None
    assert target.read_text(encoding="utf-8") == ""
