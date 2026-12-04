"""No tracked source or text file holds a control character.

A heredoc turned `\b` into a backspace in a regex literal, so a test searched for a character that never appears and could not fail; the same slip turned a
group reference into two control characters in a mutation. Both read as correct in a terminal, which draws a backspace as nothing. This scans for the cause.
"""
import pathlib
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[2]
TEXT = {".py", ".md", ".html", ".js", ".json", ".yaml", ".yml", ".sql", ".csv", ".txt", ".toml", ".sh", ".ps1"}
ALLOWED = {9, 10, 13}                                  # tab, line feed, carriage return


def found(data):
    return sorted({b for b in data if b < 32 and b not in ALLOWED})


def test_the_scan_bites_on_a_backspace_and_ignores_ordinary_whitespace():
    assert found(b"a\tb\r\nc") == []
    assert found(b'r"\x08%d\x08"') == [8]
    assert found(b"r'\x01failed'") == [1]


def test_no_tracked_text_file_holds_a_control_character():
    out = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z"], capture_output=True, check=True).stdout
    names = [n for n in out.decode("utf-8").split("\0") if n and pathlib.Path(n).suffix.lower() in TEXT]
    assert names, "the scan saw no files"                # a scan that reads nothing must not pass
    bad = {}
    for n in names:
        p = ROOT / n
        if p.is_file():
            c = found(p.read_bytes())
            if c:
                bad[n] = c
    assert not bad, f"control characters (backspace, escape and the like) in {bad}"
