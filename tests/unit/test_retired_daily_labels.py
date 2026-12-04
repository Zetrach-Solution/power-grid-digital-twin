"""The retired names for the daily statistics do not come back in the code (docs/GLOSSARY.md rows for the highest net flow, the lowest net flow and the daily mean).

"Peak forward flow" claimed forward flow even on a day when net flow is below zero in every hour; "reverse-flow peak" named the daily minimum as reverse flow, which a page may
not say for net flow below zero. The glossary keeps the old terms as history; the code under dt/ and tests/ does not use them. The strings below are the Japanese UI terms themselves.
"""
import pathlib
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[2]
THIS = "tests/unit/test_retired_daily_labels.py"    # this file lists the retired names, so it cannot be scanned for them
RETIRED = ("順潮流ピーク", "逆潮流ピーク", "順ピーク", "逆ピーク")  # cjk-ok: source-term


def hits(text):
    return [w for w in RETIRED if w in text]


def test_the_scan_finds_each_retired_name():
    for w in RETIRED:
        assert hits(f"x {w} y") == [w]
    assert hits("日最大ネット潮流 日最小ネット潮流 日平均 青=ネット潮流が負") == []  # cjk-ok: ja-ui


def test_no_source_under_dt_or_tests_uses_a_retired_daily_statistic_name():
    out = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z", "dt", "tests"], capture_output=True, check=True).stdout
    names = [n for n in out.decode("utf-8").split("\0") if n.endswith((".py", ".html", ".js")) and n != THIS]
    assert names, "the scan saw no files"
    found = {n: hits((ROOT / n).read_text(encoding="utf-8", errors="replace")) for n in names if (ROOT / n).is_file()}
    assert not {n: h for n, h in found.items() if h}, "retired daily-statistic names in " + str({n: h for n, h in found.items() if h})
