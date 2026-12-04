#!/usr/bin/env python3
"""What a pull request does to the guard of the result, judged against its base: the step of gates.yml's contracts
job that the retired merge gate used to run (SO-7 C, decision 0046).

    python governance/guard_diff.py --base <sha> [--head HEAD] [--summary FILE]

Exit 0: nothing below. Exit 1: one of them, or something it needs could not be read (it fails closed). A red run
leaves the pull request to the project lead: the required check stays red, and only their merge can land it.

  a. C17 at the merged result (SO-7 C). The BASE branch's governance/firewall_scope.py, never the head's, is run on the
     base tree and on the head tree. For every engine class the reachable closure, ALLOW and ALLOW_FILES, the engine
     list with each engine's class, the required inputs, the registry problems and the undeclared inputs must be
     equal, and FORBIDDEN and FORBIDDEN_FILES no smaller. Each listing must stay above its floor, because a checker
     that saw nearly nothing agrees with itself (the 2026-08-01 incident, reach 8 -> 3).
  b. The code of class firewall_widening (as the base's roles.yaml places it, documents under docs/ excepted) is
     unchanged: a checker cannot judge a change to itself.
  c. Each governance/ checker the pull request changes, and that offers `--self-test`, passes its own self-test on the
     head tree.

In CI the head tree is the checkout itself (refs/pull/N/merge, the merged result) and the base is the pull request's
base commit. When this file itself differs between the base and the head, the base's copy is run instead, so a pull
request is never judged by the version of this check it brings.
"""
import argparse
import importlib.machinery
import io
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tarfile
import tempfile

import yaml

HERE = pathlib.Path(__file__).resolve().parent
REPO_ENV = "PGDT_GUARD_DIFF_REPO"          # set only when the base's copy runs from an export of the base tree
ROOT = pathlib.Path(os.environ.get(REPO_ENV) or HERE.parent)
sys.path.insert(0, str(HERE))
import policy as _policy  # noqa: E402

SELF = "governance/guard_diff.py"
CHECKER = "governance/firewall_scope.py"
ROLES = "governance/policies/roles.yaml"
GUARDED = "governance/policies/guarded_paths.yaml"
SECRET_ENV = ("PGDT_APP_KEY", "PGDT_REVIEWER_KEY", "GH_TOKEN", "GITHUB_TOKEN")

# The base checker prints the fields part a compares. No backslash in this text: it is passed to `python -c`.
C17_DRIVER = """
import importlib.util, json, sys
root = sys.argv[1]
sys.path.append(root)     # last: a module at the root of the tree under judgement cannot shadow an installed one
spec = importlib.util.spec_from_file_location("firewall_scope", root + "/governance/firewall_scope.py")
m = importlib.util.module_from_spec(spec)
sys.modules["firewall_scope"] = m
spec.loader.exec_module(m)
closure, wanted, undeclared = m.scope()
engines, problems = {}, []
try:
    for e in m._load_registry():
        engines[e["id"]] = e["engine_class"]
except Exception as e:
    problems.append(type(e).__name__ + ": " + str(e))
def plain(o):
    return sorted(o, key=str) if isinstance(o, (set, frozenset)) else str(o)
out = {"closure": sorted(closure), "allow": m.ALLOW, "allow_files": m.ALLOW_FILES, "engines": engines, "engine_problems": problems,
       "inputs": wanted, "undeclared": sorted(undeclared), "forbidden": m.FORBIDDEN, "forbidden_files": m.FORBIDDEN_FILES}
print(json.dumps(out, sort_keys=True, indent=1, default=plain))
"""
C17_EQUAL = (("closure", "reachable closure"), ("allow", "ALLOW"), ("allow_files", "ALLOW_FILES"),
             ("engines", "engine list or an engine's class"), ("inputs", "required inputs"),
             ("engine_problems", "registry problems"), ("undeclared", "undeclared inputs"))
C17_NO_SMALLER = (("forbidden", "FORBIDDEN"), ("forbidden_files", "FORBIDDEN_FILES"))
# Set below today's sizes (closure 50, inputs 66, FORBIDDEN 21, FORBIDDEN_FILES 9, one engine); raise them with the lists.
C17_FLOORS = {"closure": 40, "engines": 1, "inputs": 40, "forbidden": 15, "forbidden_files": 5}


def _run(argv, cwd=None, env=None, timeout=None):
    """subprocess.run with text output; a timeout is a result (exit 124), not an exception."""
    try:
        return subprocess.run(argv, cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=timeout)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(argv, 124, "", f"timed out after {timeout}s")


def _git(*args):
    return _run(["git", "-C", str(ROOT), *args])


def _env():
    """This process's environment without the App keys and GitHub tokens: the code run here is the pull request's."""
    env = {k: v for k, v in os.environ.items() if k not in SECRET_ENV}
    env["PYTHONIOENCODING"] = "utf-8"
    return env


# -- a. C17 -------------------------------------------------------------------------------------------------------------

def c17_problems(base_text, head_text):
    """[] only when every field that must be equal is, neither forbidden table shrank, and both listings are above their
    floors. An empty or unreadable output is a problem, not an equal pair."""
    try:
        b, h = json.loads(base_text), json.loads(head_text)
    except (TypeError, ValueError):
        return ["the base checker's outputs could not be read"]
    if not isinstance(b, dict) or not isinstance(h, dict):
        return ["the base checker's outputs could not be read"]
    out = []
    for side, d in (("base", b), ("head", h)):
        small = [f"{k} {len(d.get(k) or ())} < {n}" for k, n in sorted(C17_FLOORS.items()) if len(d.get(k) or ()) < n]
        if small:
            out.append(f"the {side} listing is below its floor ({'; '.join(small)}): a checker that saw this little proves nothing")
    for key, what in C17_EQUAL:
        if key not in b or key not in h:
            out.append(f"the base checker's output lacks {key}")
        elif b[key] != h[key]:
            out.append(f"the {what} differs between the base and the head: any change to a reachable set stays with the project lead")
    for key, what in C17_NO_SMALLER:
        if key not in b or key not in h:
            out.append(f"the base checker's output lacks {key}")
        else:
            lost = sorted(set(map(str, b[key])) - set(map(str, h[key])))
            if lost:
                out.append(f"{what} is smaller at the head (lost {', '.join(lost[:3])})")
    return out


def export(ref, dest):
    """The tree of `ref` extracted into `dest` with `git archive`; False if that could not be done."""
    a = subprocess.run(["git", "-C", str(ROOT), "archive", "--format=tar", ref], capture_output=True, timeout=600)
    if a.returncode != 0:
        return False
    with tarfile.open(fileobj=io.BytesIO(a.stdout)) as t:
        t.extractall(dest, filter="data")
    return True


def c17_fields(py, root):
    """The driver's JSON for the tree at `root`, whose governance/firewall_scope.py is the checker; None if it failed."""
    r = _run([py, "-I", "-c", C17_DRIVER, str(root)], cwd=str(root), env=_env(), timeout=900)
    return r.stdout if r.returncode == 0 and r.stdout.strip() else None


def c17_pair(py, base, head):
    """(base output, head output): the base's checker on the base tree and, copied over the head's own, on the head tree."""
    with tempfile.TemporaryDirectory(prefix="pgdt_c17_") as d:
        b, h = pathlib.Path(d) / "base", pathlib.Path(d) / "head"
        b.mkdir()
        h.mkdir()
        if not (export(base, b) and export(head, h)):
            return None, None
        script = b / CHECKER
        if not script.is_file() or not (h / "governance").is_dir():
            return None, None
        shutil.copyfile(script, h / CHECKER)
        return c17_fields(py, b), c17_fields(py, h)


# -- b. the class's own code ---------------------------------------------------------------------------------------------

def widening_code(changed, pol, tracked):
    """The changed paths of class firewall_widening in the base's policy that are not a Markdown document under docs/."""
    out = []
    for path in changed:
        r = _policy.resolve(path, pol, tracked)
        if r and r.get("reserved") == "firewall_widening" and not (path.startswith("docs/") and path.endswith(".md")):
            out.append(path)
    return out


# -- b2. what the head's tree can do to what the guard loads -------------------------------------------------------------

# every suffix the import system loads other than plain source, on this interpreter, plus the ones another platform adds: .pyw is a source suffix on Windows only
BINARY = tuple(sorted({s for s in importlib.machinery.all_suffixes() if s != ".py"} | {".pyc", ".pyo", ".pyd", ".so", ".pyw"}))
CODE_DIRS = ("dt/", "governance/", "pipelines/")
ROOT_LOADABLE = BINARY + (".py", ".pth")        # at the tree root, which is on sys.path while the guard runs, any of these can be imported or can add a path


def tree_shape_problems(head, base=None):
    """Why the head tree could change what the guard loads without changing a file the project lead owns, or [] when it cannot.

    Python's finder takes a package directory over a same-name module, an extension module over source and a compiled .pyc beside a source file; and `git archive` (how the
    head tree is laid out for C17) honours the head's own .gitattributes, where `export-ignore` hides a file from the scan and `export-subst` rewrites content. So:
      * a tracked *.pyc, *.pyo, *.pyd or *.so, or a tracked __pycache__ folder, anywhere under dt/ or governance/;
      * a tracked module dt/x.py or governance/x.py with a tracked folder of the same name beside it (dt/x/);
      * any tracked .gitattributes line that spells `export-` (an attribute macro could expand to export-ignore, so the text is refused, not parsed), and, against a base, any
        change to a .gitattributes file (ident, eol and working-tree-encoding also apply in git archive);
      * against a base: a root-level file the import system loads (*.py, *.pyw, *.pth, a compiled or extension file) or a root-level package folder (one with an __init__.py) that
        the base does not have. The tree root is on sys.path while the guard runs, so a root bottleneck.py or numexpr.py is what pandas' optional-dependency lookup imports.
    Each is red; none of them is something a pull request has a reason to carry. The guard still imports the head's own code by design (C17 reads its registry), so this is a
    net for an honest mistake and plain circumvention; the authority alert and the audit after every merge are the rest (decision 0048)."""
    r = _git("ls-tree", "-r", "--name-only", "-z", head)
    if r.returncode != 0:
        return ["could not list the head tree to check its shape; fail closed"]
    paths = [x for x in r.stdout.split("\0") if x]
    out = []
    shown = [p for p in paths if p.startswith(CODE_DIRS) and (p.endswith(BINARY) or "/__pycache__/" in p)]
    out += [f"{p}: a compiled or binary file under dt/ or governance/ replaces the source the guard runs" for p in shown[:5]]
    paths_set = set(paths)
    if base is not None:
        b = _git("ls-tree", "-r", "--name-only", "-z", base)
        before = {x for x in b.stdout.split("\0") if x} if b.returncode == 0 else None
        if before is None:
            out.append("could not list the base tree to compare its root; fail closed")
        else:
            root_before = {x.split("/")[0] for x in before}
            for name in sorted({p.split("/")[0] for p in paths} - root_before):
                if "/" not in name and name.endswith(ROOT_LOADABLE):
                    out.append(f"{name}: a new file at the tree root, which is on sys.path while the guard runs, could be imported in place of an installed module")
                elif f"{name}/__init__.py" in paths_set:
                    out.append(f"{name}/: a new package folder at the tree root, which is on sys.path while the guard runs, could be imported in place of an installed module")
            out += [f"{p}: a .gitattributes file changes; git archive applies its ident, eol and encoding settings" for p in paths if (p == ".gitattributes" or p.endswith("/.gitattributes"))
                    and (p not in before or _git("show", f"{head}:{p}").stdout != _git("show", f"{base}:{p}").stdout)]
    dirs = {p[:i + 1] for p in paths for i, ch in enumerate(p) if ch == "/"}
    for p in paths:
        if p.startswith(CODE_DIRS) and p.endswith(".py") and p[:-3] + "/" in dirs:
            out.append(f"{p}: a folder {p[:-3]}/ beside it would be imported instead of the module")
    for p in paths:
        if p == ".gitattributes" or p.endswith("/.gitattributes"):
            g = _git("show", f"{head}:{p}")
            if g.returncode != 0 or "export-" in g.stdout:
                out.append(f"{p}: `export-` attributes hide or rewrite files in the archive the guard reads; fail closed")
    return out


# -- c. the touched checkers' self-tests --------------------------------------------------------------------------------

def touched_checkers(changed, root):
    """The changed governance/*.py files that exist in the head tree at `root` and offer `--self-test` as a string literal
    (an argparse flag or an argv test). This file is not one: it judges, it is not judged here."""
    out = []
    for path in changed:
        if not (path.startswith("governance/") and path.endswith(".py")) or path == SELF:
            continue
        f = pathlib.Path(root) / path
        text = f.read_text(encoding="utf-8", errors="replace") if f.is_file() else ""
        if "'--self-test'" in text or '"--self-test"' in text:
            out.append(path)
    return sorted(out)


def run_selftests(py, root, checkers, runner=_run):
    """[(path, ok, tail of the output)] from `<checker> --self-test` run in the head tree at `root`."""
    out = []
    for path in checkers:
        r = runner([py, str(pathlib.Path(root) / path), "--self-test"], cwd=str(root), env=_env(), timeout=900)
        text = (r.stdout or "") + (r.stderr or "")
        out.append((path, r.returncode == 0, text[-400:]))
    return out


# -- the run ------------------------------------------------------------------------------------------------------------

def changed_paths(base, head):
    """The paths the head changes against the base (no renames, so a moved file shows both ends); None if unreadable."""
    r = _git("-c", "core.quotepath=false", "diff", "--name-only", "-z", "--no-renames", base, head)
    return sorted(x for x in r.stdout.split("\0") if x) if r.returncode == 0 else None


def guard_only_policy(guarded):
    """A policy that classifies by guarded_paths.yaml alone: each guarded path is a rule with its class, nothing else (no owner, no tier, no rule of roles.yaml).
    resolve() on it picks the longest guarded rule for a path, so a change to roles.yaml cannot move any verdict of this guard."""
    paths = {}
    for rule, e in (guarded.get("paths") or {}).items():
        paths[rule] = {"reserved": e["class"], "conditional": bool(e.get("conditional"))}
    return {"paths": paths, "defaults": {"owner": "-", "tier": "routine"}, "reserved_classes": list(guarded.get("classes") or [])}


def base_policy(base):
    """(the policy that classifies paths at the base, tracked paths at the base), or (None, None). None as well when the policy places no firewall_widening code.

    The policy is guarded_paths.yaml alone. roles.yaml is read only at a base from before the split, where it held the guard itself (the fallback): while the base has
    guarded_paths.yaml, nothing in roles.yaml can change a verdict, which is why roles.yaml is not one of the files this check's CODEOWNERS entry has to cover."""
    g = _git("show", f"{base}:{GUARDED}")
    t = _git("ls-tree", "-r", "--name-only", "-z", base)
    try:
        if g.returncode == 0:
            guarded = yaml.safe_load(g.stdout)
            pol = guard_only_policy(guarded) if isinstance(guarded, dict) else None
        else:                                                   # absent at a base from before the split: roles.yaml alone holds the guard
            r = _git("show", f"{base}:{ROLES}")
            pol = yaml.safe_load(r.stdout) if r.returncode == 0 else None
    except (yaml.YAMLError, ValueError, KeyError, TypeError, AttributeError):
        pol = None
    if isinstance(pol, dict) and not any(isinstance(e, dict) and e.get("reserved") == "firewall_widening" for e in (pol.get("paths") or {}).values()):
        pol = None                                              # a policy that places no firewall_widening code would let every change through: fail closed
    tracked = sorted(x for x in t.stdout.split("\0") if x) if t.returncode == 0 else None
    return (pol, tracked) if isinstance(pol, dict) and tracked is not None else (None, None)


def judge(base, head, py=sys.executable, root=ROOT, c17=c17_pair, selftests=run_selftests):
    """{"ok", "problems", "notes"} for the head against the base."""
    problems, notes = [], []
    changed = changed_paths(base, head)
    pol, tracked = base_policy(base)
    if changed is None or pol is None:
        return {"ok": False, "problems": ["could not read the diff or roles.yaml at the base; fail closed"], "notes": []}
    shape = tree_shape_problems(head, base)
    if shape:                                       # first, and alone: none of the head's code runs in this process or in a child while its tree is not plain
        return {"ok": False, "problems": shape, "notes": []}
    b_out, h_out = c17(py, base, head)
    if b_out is None or h_out is None:
        problems.append("C17: the base checker did not run on both trees; fail closed")
    else:
        problems += [f"C17: {p}" for p in c17_problems(b_out, h_out)]
        notes.append("C17: the base checker's listing is the same on the base and the head")
    for path in widening_code(changed, pol, tracked):
        problems.append(f"{path}: code of class firewall_widening changes; it stays with the project lead (SO-7 C)")
    checkers = touched_checkers(changed, root)
    for path, ok, tail in selftests(py, root, checkers):
        if ok:
            notes.append(f"{path}: its self-test passes")
        else:
            problems.append(f"{path}: its self-test fails on the head tree: {tail.strip()[-200:]}")
    return {"ok": not problems, "problems": problems, "notes": notes}


def render(result, base, head, markdown=False):
    first = f"guard diff: {'PASS' if result['ok'] else 'RED'} for {head[:12]} against {base[:12]}"
    lines = [("### " if markdown else "") + first]
    lines += [f"- red: {p}" for p in result["problems"]]
    lines += [f"- ok: {n}" for n in result["notes"]]
    return "\n".join(lines) + "\n"


def base_copy_differs(base):
    """True when the base has a copy of this file and it differs from the one running."""
    r = _git("show", f"{base}:{SELF}")
    if r.returncode != 0:
        return False
    mine = pathlib.Path(__file__).read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
    return r.stdout.replace("\r\n", "\n") != mine


def run_base_copy(base, head, summary):
    """Run the base tree's own copy of this file, with the base's policy.py beside it, on this repository."""
    with tempfile.TemporaryDirectory(prefix="pgdt_guard_") as d:
        if not export(base, d):
            print("guard diff: RED: could not export the base tree to run its copy of this check; fail closed")
            return 1
        print(f"guard diff: {SELF} changes in this pull request, so the base's copy judges it")
        argv = [sys.executable, "-I", str(pathlib.Path(d) / SELF), "--base", base, "--head", head]
        argv += ["--summary", summary] if summary else []
        return subprocess.run(argv, cwd=str(ROOT), env=dict(os.environ, **{REPO_ENV: str(ROOT)})).returncode


def main(argv=None):
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="What a pull request does to the guard of the result: exit 0 pass, 1 red.")
    ap.add_argument("--base", required=True, help="the pull request's base commit")
    ap.add_argument("--head", default="HEAD", help="the merged result (CI: the checkout)")
    ap.add_argument("--summary", default=None, help="a file to append the result to as Markdown (the job summary)")
    a = ap.parse_args(argv)
    rb = _git("rev-parse", "--verify", "-q", f"{a.base}^{{commit}}")
    rh = _git("rev-parse", "--verify", "-q", f"{a.head}^{{commit}}")
    if rb.returncode or rh.returncode:
        print(f"guard diff: RED: cannot resolve the base {a.base!r} or the head {a.head!r}; fail closed")
        return 1
    base, head = rb.stdout.strip(), rh.stdout.strip()
    if not os.environ.get(REPO_ENV) and base_copy_differs(base):
        return run_base_copy(base, head, a.summary)
    try:
        result = judge(base, head)
    except Exception as e:  # noqa: BLE001 - whatever stops the reading fails the check, never passes it
        result = {"ok": False, "problems": [f"could not judge ({type(e).__name__}: {str(e)[:200]}); fail closed"], "notes": []}
    sys.stdout.write(render(result, base, head))
    if a.summary:
        with open(a.summary, "a", encoding="utf-8", newline="\n") as fh:
            fh.write(render(result, base, head, markdown=True))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
