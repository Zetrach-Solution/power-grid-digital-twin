"""The main audit skips, with a logged note, a pin that no ref holds any more, and checks out one that origin/main holds."""
import pathlib
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "governance"))
import audit_pin  # noqa: E402

PIN = "2dc26db592016064ae4ac99df500d95d71fcfbdb"


def fake(missing=False, off_main=False):
    calls = []

    def git(*args):
        calls.append(args)
        rc = 0
        if args[0] == "cat-file" and missing:
            rc = 128
        if args[0] == "merge-base" and off_main:
            rc = 1
        return subprocess.CompletedProcess(args, rc, stdout="", stderr="")
    return git, calls


def test_a_pin_no_ref_holds_is_skipped_with_a_note():
    git, calls = fake(missing=True)
    notes = []
    assert audit_pin.apply(PIN, git=git, log=notes.append) is False
    assert len(notes) == 1 and "NOTE" in notes[0] and PIN in notes[0]
    assert not any(c[0] == "checkout" for c in calls)


def test_a_pin_off_main_is_skipped_with_a_note():
    git, calls = fake(off_main=True)
    notes = []
    assert audit_pin.apply(PIN, git=git, log=notes.append) is False
    assert "NOTE" in notes[0] and not any(c[0] == "checkout" for c in calls)


def test_a_reachable_pin_is_checked_out():
    git, calls = fake()
    assert audit_pin.apply(PIN, git=git, log=lambda m: None) is True
    assert ("checkout", "-q", PIN) in calls
