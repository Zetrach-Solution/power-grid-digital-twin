#!/usr/bin/env python3
"""Unit-test coverage per package (dt, pipelines, governance, orchestration), from coverage.py's JSON report (2026-11-24).

    python orchestration/coverage_summary.py coverage.json                            # a plain-text table, for the job log
    python orchestration/coverage_summary.py coverage.json --markdown-file <path>     # also appends it in Markdown to <path> ($GITHUB_STEP_SUMMARY)

The full unit suite (.github/workflows/full_suite.yml) runs under pytest-cov with the settings in pyproject.toml ([tool.coverage]: the packages
measured, branch coverage, the folders left out). This reads the JSON report that run writes and adds up its files by their first path component
(dt, pipelines, governance, orchestration), so the log shows four rows and a total instead of one row per file. It reports; it gates nothing and
exits 0 whatever the numbers are. A missing or unreadable report exits 1, which the workflow step tolerates.
"""
import argparse
import json
import pathlib
import sys

FIELDS = ("num_statements", "covered_lines", "num_branches", "covered_branches")


def _pct(covered, total):
    return 100.0 * covered / total if total else 100.0


def rows(report):
    """{package: {field: sum}} over the report's files, by first path component, and the total."""
    by_package = {}
    for name, entry in report["files"].items():
        package = pathlib.PurePath(name.replace("\\", "/")).parts[0]
        acc = by_package.setdefault(package, dict.fromkeys(FIELDS, 0) | {"files": 0})
        acc["files"] += 1
        for f in FIELDS:
            acc[f] += entry["summary"].get(f, 0)
    total = dict.fromkeys(FIELDS, 0) | {"files": 0}
    for acc in by_package.values():
        for k in total:
            total[k] += acc[k]
    return dict(sorted(by_package.items())), total


def table(report, markdown=False):
    by_package, total = rows(report)
    head = ("package", "files", "statements", "covered", "line %", "branches", "covered", "branch %")
    body = []
    for name, acc in [*by_package.items(), ("total", total)]:
        body.append((name, str(acc["files"]), str(acc["num_statements"]), str(acc["covered_lines"]),
                     f"{_pct(acc['covered_lines'], acc['num_statements']):.1f}", str(acc["num_branches"]),
                     str(acc["covered_branches"]), f"{_pct(acc['covered_branches'], acc['num_branches']):.1f}"))
    combined = report["totals"]["percent_covered"]
    if markdown:
        lines = ["| " + " | ".join(head) + " |", "|" + "|".join(["---"] + ["---:"] * (len(head) - 1)) + "|"]
        lines += ["| " + " | ".join(r) + " |" for r in body]
        lines += ["", f"Lines and branches together (coverage.py's total): {combined:.1f}%. Reported only; no threshold."]
        return "\n".join(lines)
    widths = [max(len(r[i]) for r in [head, *body]) for i in range(len(head))]

    def fmt(r):
        return "  ".join(c.ljust(w) if i == 0 else c.rjust(w) for i, (c, w) in enumerate(zip(r, widths, strict=False)))
    return "\n".join([fmt(head), *map(fmt, body), "", f"lines and branches together (coverage.py's total): {combined:.1f}%"])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("report", type=pathlib.Path)
    ap.add_argument("--markdown-file", type=pathlib.Path, help="append the Markdown table to this file (UTF-8, no byte-order mark)")
    a = ap.parse_args(argv)
    try:
        report = json.loads(a.report.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        print(f"no coverage report to summarise: {e}", file=sys.stderr)
        return 1
    print(table(report))
    if a.markdown_file:
        with a.markdown_file.open("a", encoding="utf-8", newline="\n") as f:
            f.write("## Unit-test coverage, whole suite\n\n" + table(report, markdown=True) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
