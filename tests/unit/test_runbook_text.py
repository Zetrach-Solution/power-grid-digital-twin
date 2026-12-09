"""The runbooks are text that passed through shells and string literals on its way to the file, and a
backslash escape there turns a Windows path into a control character: a drive letter, then "backslash b"
written through a shell or an f-string, arrives as the drive letter followed by a BACKSPACE byte. It
prints like the path and names a folder that does not exist, so a check "that finds nothing" passes by
looking at nothing (Zetrach-Solution/power-grid-dt-history#160, 2026-10-06).

So every runbook is scanned for C0 control characters other than newline, carriage return and tab, and
for a tab glued to a drive letter, which is what a path with "backslash t" in it becomes.
"""
import pathlib
import re

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
RUNBOOKS = sorted((REPO / "docs" / "runbook").glob("*.md"))
BS = chr(92)


def _control_bytes(data):
    return sorted({(i, data[i]) for i in range(len(data)) if data[i] < 32 and data[i] not in (9, 10, 13)})


def _drive_tab(text):
    return re.findall(r"[A-Za-z]:\t\S*", text)


def test_there_are_runbooks_to_scan():
    assert len(RUNBOOKS) >= 5     # a scan over nothing would pass for the wrong reason


@pytest.mark.parametrize("path", RUNBOOKS, ids=lambda p: p.name)
def test_no_runbook_holds_a_control_character(path):
    bad = _control_bytes(path.read_bytes())
    assert not bad, f"{path.name}: control characters at byte offsets {[(i, hex(c)) for i, c in bad[:5]]}: a backslash escape was eaten on the way in"


@pytest.mark.parametrize("path", RUNBOOKS, ids=lambda p: p.name)
def test_no_runbook_has_a_tab_where_a_windows_path_has_a_backslash(path):
    hits = _drive_tab(path.read_text(encoding="utf-8"))
    assert not hits, f"{path.name}: {hits[:3]}: a drive letter followed by a TAB is a path whose backslash-t was expanded"


def test_the_scan_bites_on_a_planted_backspace_and_a_planted_tab_and_passes_a_real_path():
    assert _control_bytes(("D:" + chr(8) + "ackup").encode("utf-8"))
    assert _drive_tab("C:" + chr(9) + "mp")
    real = "D:" + BS + "backup" + BS + "lab_database"
    assert not _control_bytes(real.encode("utf-8")) and not _drive_tab(real)


def _writes_without_the_opt_in(text):
    """Command lines that set ALLOW_DB_WRITE=1 but not DT_DB_SUPERUSER=1: a window step that would fail on
    its first write, because a docker-exec session is the least-privilege role without the opt-in."""
    return [ln.strip()[:100] for ln in text.splitlines()
            if "ALLOW_DB_WRITE=1 " in ln and "DT_DB_SUPERUSER=1" not in ln]


def test_every_window_write_step_sets_the_superuser_opt_in_beside_allow_db_write():
    sheet = (REPO / "docs" / "runbook" / "db_write_window.md").read_text(encoding="utf-8")
    assert sheet.count("ALLOW_DB_WRITE=1 DT_DB_SUPERUSER=1 ") >= 1          # the standing rule's example
    assert _writes_without_the_opt_in(sheet) == []


def test_the_opt_in_check_bites_on_a_planted_write_step_without_it():
    planted = "| 5 | x | `ALLOW_DB_WRITE=1 python db/apply_migrations.py --apply` | 1 s |"
    assert _writes_without_the_opt_in(planted) == [planted[:100]]
    assert _writes_without_the_opt_in(planted.replace("ALLOW_DB_WRITE=1 ", "ALLOW_DB_WRITE=1 DT_DB_SUPERUSER=1 ")) == []
