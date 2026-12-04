"""Post one reviewer step's verdict to its pull request, through the reviewer identity of governance/as_app.py.

The posting step of .github/workflows/reviewer.yml runs this in live mode, after `onloop step` ended ok, with the
step's result file, `<pr>_<sha8>.md.json`. The model step is read-only and never has the key; only this script writes,
and only what the reviewer charter allows:
  1. one comment: the step's final text (when that text is the structured result itself, which is what the CLI returns under --json-schema, the page
     composed from it: compose()), then the pgdt-verdict block rendered from the step's structured result (the
     form the gate reads, decision 0015). A block the model wrote in its text must agree with the structured result.
  2. the `reserved` label, when the result says reserved; and its removal, when the result for the pull request's current head says
     not reserved and the label on it is the reviewer identity's own (its last application was by this App): the reviewer's
     doubt is settled (reviewer charter §6). A label anyone else applied is left; so is any label when the verdict is for an older head.
No native pull-request review is submitted: the desktop Reviewer posts none (checked on Zetrach-Solution/power-grid-dt-history#693, Zetrach-Solution/power-grid-dt-history#900, Zetrach-Solution/power-grid-dt-history#990 and Zetrach-Solution/power-grid-dt-history#1010 on
2026-11-03), and the gate reads the block.

It reads the pull request, its comments and its labels by `gh api` GETs, with the job's own token. It refuses, and
posts nothing, when the result is not ok, when the structured result is missing or disagrees with the step's head, or
when as_app's form check (`--check-form ... --pr-body ...`) finds a problem. It posts nothing twice: a verdict comment
from the reviewer identity on the same head already there means there is nothing to do.

The key: as_app reads PGDT_REVIEWER_KEY, a path the posting step sets to a file it writes from a secret and removes in
the same step. This script never reads that variable or the file.

  python .github/onloop/post_review.py <result>.md.json --dry-run     # everything but the writes

Exit codes: 0 posted, or nothing to post; 2 usage; 3 refused (the result or the form); 4 as_app or gh failed.
"""
import argparse
import importlib.util
import json
import pathlib
import re
import shutil
import subprocess
import sys

CHECKOUT = pathlib.Path(__file__).resolve().parents[2]          # .github/onloop/ -> the repository root
AS_APP = CHECKOUT / "governance" / "as_app.py"
GH = shutil.which("gh") or "gh"
_AS_APP_SPEC = importlib.util.spec_from_file_location("pgdt_as_app", AS_APP)
_as_app = importlib.util.module_from_spec(_AS_APP_SPEC)
_AS_APP_SPEC.loader.exec_module(_as_app)
REPO = _as_app.full_name()                                      # owner/name, written once in as_app
BOT = "pgdt-reviewer[bot]"
FULL_SHA = re.compile(r"^[0-9a-f]{40}$")
BLOCK = re.compile(r"<!--\s*pgdt-verdict\s*(\{.*?\})\s*-->", re.S)
KEYS = ("pr", "reviewed_head", "tier", "verdict", "must_fix", "reserved", "reserved_class")
# The lane and envelope lines of the verdict's text (decisions 0040 and 0042).
ENVELOPE_LINE = re.compile(r"^Envelope:[ \t]*([a-z0-9][a-z0-9-]*)[ \t]*\r?$", re.M)
LANE_WORDS = "no lane path carries real data"
LANE_LINE = f"Lane check: {LANE_WORDS}."


class Refused(Exception):
    pass


def gh_get(path):
    p = subprocess.run([GH, "api", "--paginate", "--slurp", path] if "?" in path or path.endswith("comments")
                       else [GH, "api", path], capture_output=True, text=True, encoding="utf-8")
    if p.returncode != 0:
        raise RuntimeError(f"gh api {path}: exit {p.returncode}: {p.stderr.strip()[:300]}")
    data = json.loads(p.stdout)
    if isinstance(data, list) and data and isinstance(data[0], list):        # --slurp: a list of pages
        data = [x for page in data for x in page]
    return data


def _flat(x, lane_clear):
    """A model string as one line, so it cannot start a line of its own (a bare Envelope line). The lane sentence counts as a
    substring anywhere in the comment: unless lane_clear is true it is written here from the field, never by a model string, so a
    string that contains it is reworded."""
    line = " ".join(str(x).split())
    return line if lane_clear else re.sub("(?i)" + re.escape(LANE_WORDS), "the lane statement", line)


def _items(title, xs, lane_clear):
    return [f"### {title}", *([f"- {_flat(x, lane_clear)}" for x in xs or []] or ["none"]), ""]


def compose(s, head, pr_body):
    """The comment text for a structured result that came back as the whole final text (the CLI returns the --json-schema result as the final
    text, so the model has no prose of its own to write). The model's strings are the page; the lines the gate reads are written here, from the
    pull request body and from two fields of the result, never from the model's memory: the lane statement when lane_clear is true; the Envelope line when `envelope` is the one id the body names."""
    clear = s.get("lane_clear") is True
    reserved = f"yes, class {_flat(s.get('reserved_class') or 'unnamed', clear)}" if s.get("reserved") else "no"
    lines = [f"## Reviewer: {str(s.get('verdict')).upper()} at {head}", "", f"Tier: {s.get('tier')}. Reserved: {reserved}.", "",
             *_items("Must fix", s.get("must_fix"), clear), *_items("Risks", s.get("risks"), clear),
             *_items("Look at by eye", s.get("look_at_by_eye"), clear), *_items("Not checked", s.get("not_checked"), clear)]
    if clear:
        lines += ["### Lane", LANE_LINE, ""]
    named = s.get("envelope")
    if named:
        ids = ENVELOPE_LINE.findall(pr_body or "")
        if ids == [named]:
            lines += ["### Envelope", f"Envelope: {named}", ""]
        else:
            lines += ["### Envelope", f"The result named the envelope {named}, but the body does not carry exactly that one Envelope line; "
                      "no Envelope line is written.", ""]
    lines.append("Perceived: this step reads files and renders or runs nothing; what it did not check is listed above.")
    return "\n".join(lines)


def _is_bare_result(text, s):
    """True when the final text is the structured result itself (a JSON object equal to it), not a page of prose."""
    try:
        return json.loads(text) == s
    except ValueError:
        return False


def verdict_of(result, pr_body=None):
    """(pr number, head, block dict, comment body) from a step result, or Refused. `pr_body` is the body that compose() quotes from."""
    if result.get("outcome") != "ok":
        raise Refused(f"the step's outcome is {result.get('outcome')!r}, not ok")
    s = result.get("structured")
    if not isinstance(s, dict):
        raise Refused("the step returned no structured result")
    m = re.fullmatch(r"pr#(\d+)", str(result.get("item") or ""))
    if not m:
        raise Refused(f"the step's item {result.get('item')!r} is not a pull request")
    n, head = int(m.group(1)), str(result.get("head") or "")
    if not FULL_SHA.match(head):
        raise Refused(f"the step's head {head[:12]!r} is not a full sha")
    if s.get("reviewed_head") != head:
        raise Refused(f"the structured result reviewed {str(s.get('reviewed_head'))[:12]!r}, the step's head is {head[:12]}")
    rc = s.get("reserved_class")
    if rc is not None and not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", str(rc)):        # the class name is copied into the verdict block as it is: a name, never a sentence
        raise Refused(f"reserved_class {str(rc)[:40]!r} is not a class name")
    if s.get("must_fix") and s.get("verdict") != "do_not_merge":
        raise Refused("must_fix is not empty, so the verdict must be do_not_merge")
    block = {"pr": n, **{k: s.get(k) for k in KEYS if k != "pr"}}
    text = str(result.get("result") or "").strip()
    if _is_bare_result(text, s):
        text = compose(s, head, pr_body)
    for raw in BLOCK.findall(text):
        try:
            written = json.loads(raw)
        except ValueError as e:
            raise Refused("the final text has a pgdt-verdict block that is not JSON") from e
        if {k: written.get(k) for k in KEYS} != block:
            raise Refused("the pgdt-verdict block in the final text disagrees with the structured result")
    prose = BLOCK.sub("", text).rstrip()
    if not prose:
        raise Refused("the final text is empty")
    return n, head, block, f"{prose}\n\n<!-- pgdt-verdict {json.dumps(block, ensure_ascii=False)} -->\n"


def _head_of(raw):
    try:
        return json.loads(raw).get("reviewed_head")
    except (ValueError, AttributeError):
        return None


def as_app(*args):
    """Run as_app from the checkout; only its exit code and its own output come back."""
    return subprocess.run([sys.executable, str(AS_APP), *args], cwd=str(CHECKOUT), text=True, encoding="utf-8",
                          capture_output=True)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("result", type=pathlib.Path, help="the step's <pr>_<sha8>.md.json")
    ap.add_argument("--dry-run", action="store_true", help="check and show everything, post nothing")
    a = ap.parse_args(argv)
    a.result = a.result.resolve()                 # as_app runs from the checkout
    try:
        result = json.loads(a.result.read_text(encoding="utf-8"))
        n, head, block, body = verdict_of(result)
    except Refused as e:
        print(f"refused: {e}; nothing posted")
        return 3
    except (OSError, ValueError) as e:
        print(f"refused: {a.result} is not a readable step result ({type(e).__name__}); nothing posted")
        return 3
    print(f"pr #{n} at {head}: {block['verdict']} ({block['tier']}), must_fix {len(block['must_fix'] or [])}, "
          f"reserved {block['reserved']}")
    try:
        pr = gh_get(f"repos/{REPO}/pulls/{n}")
        comments = gh_get(f"repos/{REPO}/issues/{n}/comments")
    except RuntimeError as e:
        print(f"failed: {e}")
        return 4
    n, head, block, body = verdict_of(result, pr.get("body"))        # again, now the body is read: compose() quotes from it
    if pr.get("state") != "open":
        print(f"pr #{n} is {pr.get('state')}: nothing posted")
        return 0
    if pr["head"]["sha"] != head:
        print(f"note: the head moved to {pr['head']['sha'][:12]}; the verdict stays bound to {head[:12]}")
    mine = [c for c in comments if (c.get("user") or {}).get("login") == BOT
            and head in {_head_of(x) for x in BLOCK.findall(c.get("body") or "")}]
    comment_file = a.result.with_name(a.result.name.replace(".md.json", "") + ".comment.md")
    body_file = a.result.with_name(a.result.name.replace(".md.json", "") + ".prbody.md")
    comment_file.write_text(body, encoding="utf-8", newline="\n")
    body_file.write_text(pr.get("body") or "", encoding="utf-8", newline="\n")
    form = as_app("--check-form", str(comment_file), "--pr-body", str(body_file))
    print(f"as_app --check-form: {form.stdout.strip() or form.stderr.strip()}")
    if form.returncode != 0:
        print("refused by the form check; nothing posted")
        return 3
    labels = {lb["name"] for lb in pr.get("labels") or []}
    todo = []
    if mine:
        print(f"a verdict from {BOT} on this head is already there ({mine[0].get('html_url')}): no comment")
    else:
        todo.append(("comment", ["gh", "pr", "comment", str(n), "--body-file", str(comment_file)]))
    if block["reserved"] and "reserved" not in labels:
        todo.append(("label", ["gh", "pr", "edit", str(n), "--add-label", "reserved"]))
    elif not block["reserved"] and "reserved" in labels and pr["head"]["sha"] == head:
        try:
            events = gh_get(f"repos/{REPO}/issues/{n}/events?per_page=100")
        except RuntimeError as e:
            print(f"failed: {e}")
            return 4
        applied = [e for e in events if e.get("event") == "labeled" and (e.get("label") or {}).get("name") == "reserved"]
        if applied and (applied[-1].get("actor") or {}).get("login") == BOT:
            todo.append(("unlabel", ["gh", "pr", "edit", str(n), "--remove-label", "reserved"]))
        else:
            print("the reserved label is not this reviewer's own application: left in place")
    for what, cmd in todo:
        if a.dry_run:
            print(f"dry run: would run as_app --identity reviewer -- {' '.join(cmd)}")
            continue
        p = as_app("--identity", "reviewer", "--", *cmd)
        print(f"{what}: exit {p.returncode} {p.stdout.strip()[:300]} {p.stderr.strip()[:300]}".rstrip())
        if p.returncode != 0:
            return 4
    if not todo:
        print("nothing to post")
    return 0


if __name__ == "__main__":
    sys.exit(main())
