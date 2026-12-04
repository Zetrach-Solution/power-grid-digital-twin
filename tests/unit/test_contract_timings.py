"""governance/check_contracts.py records how long each contract took. The runner is a script that needs the database, so this keeps the source from losing the
properties that make the record trustworthy; the live proof is a run's `timings:` line and the JSON written to $PGDT_CONTRACT_TIMINGS."""
import pathlib

REPO = pathlib.Path(__file__).resolve().parents[2]
SRC = (REPO / "governance" / "check_contracts.py").read_text(encoding="utf-8")
PASS_WORD = "passed"                                                 # the verdict line "passed N / failed M" starts with this (governance/verify.py reads it)
ALL_OK = "every contract holds"                                      # and the last line is this


def _check_body():
    return SRC.split("def check(name, ok", 1)[1].split("\nprint(\"=== ", 1)[0]


def test_every_check_call_records_the_time_since_the_previous_one_before_it_answers():
    body = _check_body()
    assert "TIMES.append((name, round(_now - _T_LAST, 2)))" in body and "_T_LAST = _now" in body
    assert body.index("TIMES.append") < body.index("PASSES if ok else FAILS")
    assert "_time.monotonic()" in body                                           # a clock that cannot go backwards


def test_the_summary_is_printed_before_the_verdict_and_leaves_the_verdict_lines_alone():
    tail = SRC.split("_total = sum(s for _, s in TIMES)", 1)[1]
    verdict = PASS_WORD + " {len(PASSES)} / "
    assert verdict in tail and ALL_OK in tail
    assert tail.index("timings:") < tail.index(verdict) < tail.index(ALL_OK)      # the summary first, the lines the gates read unchanged and last


def test_the_timings_file_is_written_only_when_asked_and_carries_every_contract():
    tail = SRC.split("_total = sum(s for _, s in TIMES)", 1)[1].split(ALL_OK, 1)[0]
    assert 'environ.get("PGDT_CONTRACT_TIMINGS")' in tail and "if _tp:" in tail
    assert '"contracts": [{"name": n, "seconds": s} for n, s in TIMES]' in tail and '"total_s"' in tail


def test_c19_runs_pytest_in_parallel_when_xdist_is_installed_and_serially_when_it_is_not():
    block = SRC.split("if _src is None:", 1)[1].split("_ok, _detail = _ur.verdict", 1)[0]
    assert '_par = ["-n", "8"] if __import__("importlib.util").util.find_spec("xdist") else []' in block and "*_par" in block
