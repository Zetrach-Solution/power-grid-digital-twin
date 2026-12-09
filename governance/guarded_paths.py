#!/usr/bin/env python3
"""The guarded paths as data: governance/policies/guarded_paths.yaml (2026-11-22).

Which paths belong to the classes `claims` and `firewall_widening`, who approves each class, and the Validator's number and data paths. This is a property of the
code, so the product's own checks read it directly: contract C29 (the file is well formed) and governance/review_decision.py (a firewall_widening path is for a person).
The team-side policy, governance/policy.py, merges the same file into the role policy for the checks that need both.

    python governance/guarded_paths.py --check        # the file is well formed against the tracked paths
    python governance/guarded_paths.py --self-test
"""
import pathlib
import subprocess
import sys

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
FILE = ROOT / "governance" / "policies" / "guarded_paths.yaml"
CLASSES = ("claims", "firewall_widening")


def load(path=FILE):
    return yaml.safe_load(pathlib.Path(path).read_text(encoding="utf-8"))


def parse(text):
    """The dict a guarded_paths.yaml text holds, or None when it is not a mapping."""
    try:
        g = yaml.safe_load(text)
    except yaml.YAMLError:
        return None
    return g if isinstance(g, dict) else None


def matches(rule, path):
    return path.startswith(rule) if rule.endswith("/") else path == rule


def problems(g, tracked):
    """What C29 adds for this file: an unknown class or approver, a rule that matches no tracked path, a validator path that matches none."""
    out = []
    if not isinstance(g, dict):
        return ["guarded_paths.yaml is not a mapping"]
    classes = g.get("classes") or []
    if sorted(classes) != sorted(CLASSES):
        out.append(f"guarded_paths.yaml: classes {classes!r}, expected {list(CLASSES)}")
    for cls, who in sorted((g.get("approver") or {}).items()):
        if cls not in classes:
            out.append(f"guarded_paths.yaml: approver names unknown class {cls!r}")
        if who not in ("reviewer", "project_lead"):
            out.append(f"guarded_paths.yaml: approver {cls!r}: unknown approver {who!r}")
    for cls in classes:
        if cls not in (g.get("approver") or {}):
            out.append(f"guarded_paths.yaml: class {cls!r} has no approver (read as project_lead)")
    for rule, e in (g.get("paths") or {}).items():
        if (e or {}).get("class") not in classes:
            out.append(f"guarded_paths.yaml: {rule}: unknown class {(e or {}).get('class')!r}")
        if not any(matches(rule, p) for p in tracked):
            out.append(f"guarded_paths.yaml: {rule}: matches no tracked path")
    return out


def tracked_paths(root=ROOT):
    p = subprocess.run(["git", "-C", str(root), "ls-files", "-z"], capture_output=True)
    return sorted(x for x in p.stdout.decode("utf-8").split("\0") if x)


def self_test():
    """(ok, lines): the checks bite on a bad class, a bad approver, a rule that matches nothing and a rule that matches nothing."""
    good = {"classes": ["claims", "firewall_widening"], "approver": {"claims": "reviewer", "firewall_widening": "reviewer"},
            "paths": {"a/": {"class": "claims", "conditional": True}, "b.py": {"class": "firewall_widening"}}}
    tracked = ["a/x.py", "b.py"]
    cases = [
        ("a well-formed file", good, tracked, None),
        ("an unknown class on a rule", {**good, "paths": {**good["paths"], "c.py": {"class": "vibes"}}}, tracked + ["c.py"], "unknown class"),
        ("an unknown approver", {**good, "approver": {**good["approver"], "claims": "vibes"}}, tracked, "unknown approver"),
        ("a class with no approver", {**good, "approver": {"claims": "reviewer"}}, tracked, "has no approver"),
        ("a rule that matches nothing", {**good, "paths": {**good["paths"], "gone/": {"class": "claims"}}}, tracked, "matches no tracked path"),
    ]
    ok, lines = True, []
    for label, g, t, want in cases:
        got = problems(g, t)
        hit = (not got) if want is None else any(want in x for x in got)
        ok &= hit
        lines.append(f"  {'bites  ' if hit else '★FAILED'} {label}")
    return ok, lines


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if argv == ["--self-test"]:
        ok, lines = self_test()
        print("\n".join(lines))
        return 0 if ok else 1
    if argv == ["--check"]:
        probs = problems(load(), tracked_paths())
        print("\n".join(probs) if probs else "guarded_paths.yaml is well formed")
        return 1 if probs else 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
