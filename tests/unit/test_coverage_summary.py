"""orchestration/coverage_summary.py and the coverage run of the full suite: measured and reported, never a gate."""
import importlib.util
import json
import pathlib
import tomllib

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("coverage_summary", ROOT / "orchestration" / "coverage_summary.py")
cs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cs)


def _file(statements, covered, branches=0, covered_branches=0):
    return {"summary": {"num_statements": statements, "covered_lines": covered, "num_branches": branches, "covered_branches": covered_branches}}


REPORT = {
    "files": {
        "dt/core/a.py": _file(10, 5, 4, 2),
        "dt\\db\\b.py": _file(10, 10),                    # a Windows separator counts under the same package
        "governance/c.py": _file(20, 5, 2, 1),
        "orchestration/empty.py": _file(0, 0),
    },
    "totals": {"percent_covered": 41.66},
}


def test_files_add_up_by_their_first_path_component():
    by_package, total = cs.rows(REPORT)
    assert list(by_package) == ["dt", "governance", "orchestration"]
    assert by_package["dt"] == {"files": 2, "num_statements": 20, "covered_lines": 15, "num_branches": 4, "covered_branches": 2}
    assert total == {"files": 4, "num_statements": 40, "covered_lines": 20, "num_branches": 6, "covered_branches": 3}


def test_the_tables_carry_every_package_and_the_total():
    text = cs.table(REPORT)
    assert "75.0" in text.splitlines()[1] and text.splitlines()[4].startswith("total") and "41.7%" in text
    md = cs.table(REPORT, markdown=True).splitlines()
    assert md[0].startswith("| package |") and md[1].startswith("|---|") and md[5].startswith("| total | 4 | 40 | 20 | 50.0 |")
    assert "100.0" in md[4]                                # nothing to cover is not a gap


def test_a_missing_report_says_so_and_low_coverage_still_exits_zero(tmp_path, capsys):
    assert cs.main([str(tmp_path / "absent.json")]) == 1
    low = tmp_path / "coverage.json"
    low.write_text(json.dumps({"files": {"dt/a.py": _file(100, 0)}, "totals": {"percent_covered": 0.0}}), encoding="utf-8")
    summary = tmp_path / "step_summary.md"
    summary.write_bytes(b"earlier step\n")
    assert cs.main([str(low), "--markdown-file", str(summary)]) == 0
    assert capsys.readouterr().out.splitlines()[2].startswith("total")
    text = summary.read_bytes().decode("utf-8")
    assert text.startswith("earlier step\n## Unit-test coverage") and "| total | 1 | 100 | 0 | 0.0 |" in text and "\r" not in text


def test_the_settings_measure_the_four_packages_with_branches():
    run = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["coverage"]["run"]
    assert run["source"] == ["dt", "pipelines", "governance", "orchestration"] and run["branch"] is True
    assert {"tests/*", "*/archive/*"} <= set(run["omit"])


def test_the_full_suite_reports_coverage_and_sets_no_threshold():
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "full_suite.yml").read_text(encoding="utf-8"))
    steps = wf["jobs"]["full"]["steps"]
    run = next(s["run"] for s in steps if "pytest" in s.get("run", ""))
    assert "--cov" in run and "--cov-fail-under" not in run
    settings = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["coverage"]
    assert "fail_under" not in settings.get("report", {}) and "fail-under" not in json.dumps(steps)
    upload = next(s for s in steps if str(s.get("uses", "")).startswith("actions/upload-artifact@"))
    assert upload["with"]["path"] == "coverage.xml" and upload["if"] == "${{ !cancelled() }}"
    summary = next(s for s in steps if "coverage_summary.py" in s.get("run", ""))
    assert summary["continue-on-error"] is True and "GITHUB_STEP_SUMMARY" in summary["run"]
