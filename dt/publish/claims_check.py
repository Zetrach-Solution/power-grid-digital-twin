"""The validation account is a view of docs/key_numbers.json: every figure in it is rendered from the template, never typed.

The product manager writes `docs/product/claims/<name>.tpl.md` with {kn:<dotted path>} placeholders and commits the rendered account beside it,
`<name>.md`. This check renders each template from key_numbers.json with the one resolver the area lines use (area_lines.fill) and fails when:
  - the committed account differs from the rendering (a figure changed, or someone typed over one);
  - a placeholder cannot be filled (area_lines.fill stops: missing key, not a number, zero, left unfilled);
  - a template has no committed account.
One token is not a figure: {kn_generated}, the key-numbers generation stamp (key_numbers _provenance.generated). It is resolved here, before fill(), and fails
when the stamp is missing. fill() stays numeric-only. Any other {kn_...} token stops.

The template renders only through this module; it is not a served page.

--render writes each account from its template with the same render(), and only the pipeline runs it: the DAG pgdt_pipeline's task claims_accounts,
right after gen_key_numbers.py regenerates key_numbers.json, or the same line of RUNBOOK.md's fallback. verify and the contracts only check, so the check
still bites on an account typed over, or left behind by a key_numbers.json regenerated without the pipeline. --render writes nothing when any template
stops.

    python dt/publish/claims_check.py --check [--key-numbers docs/key_numbers.json] [--claims docs/product/claims]
    python dt/publish/claims_check.py --render [--key-numbers docs/key_numbers.json] [--claims docs/product/claims]
"""

import argparse
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
from dt.publish import area_lines as al  # noqa: E402

CLAIMS_DIR = "docs/product/claims"
KEY_NUMBERS = "docs/key_numbers.json"
GENERATED = "{kn_generated}"
OTHER_KN_TOKEN = re.compile(r"\{kn_[^}]*\}")


def render(template, kn, where="the template"):
    """The template with {kn_generated} and every {kn:path} filled. Stops on anything it cannot fill."""
    if GENERATED in template:
        stamp = (kn.get("_provenance") or {}).get("generated") if isinstance(kn, dict) else None
        if not isinstance(stamp, str) or not stamp.strip():
            al.stop(
                f"key_numbers.json has no _provenance.generated, which {where} needs for {GENERATED}"
            )
        template = template.replace(GENERATED, stamp.strip())
    left = OTHER_KN_TOKEN.search(template)
    if left:
        al.stop(
            f"{where} holds the token {left.group(0)!r}; the only non-figure token is {GENERATED}"
        )
    return al.fill(template, kn, where)


def _lf(text):
    return text.replace("\r\n", "\n")


def _account(tpl):
    return tpl.with_name(tpl.name.replace(".tpl.md", ".md"))


def write_accounts(claims_dir, kn):
    """Each template's account rewritten as render() gives it, LF; [account path, ...]. Stops before writing anything when a template cannot be filled."""
    claims = pathlib.Path(claims_dir)
    templates = sorted(claims.glob("*.tpl.md"))
    if not templates:
        al.stop(f"no *.tpl.md in {claims}: nothing to render")
    rendered = [
        (_account(tpl), render(_lf(tpl.read_text(encoding="utf-8")), kn, tpl.name))
        for tpl in templates
    ]
    for account, text in rendered:
        account.write_text(text, encoding="utf-8", newline="\n")
    return [account for account, _ in rendered]


def check(claims_dir, kn):
    """[problem, ...] for every template in the folder; an empty list means every committed account is the rendering of its template."""
    claims = pathlib.Path(claims_dir)
    templates = sorted(claims.glob("*.tpl.md"))
    problems = []
    if not templates:
        return [f"no *.tpl.md in {claims}: the check would examine nothing"]
    for tpl in templates:
        account = _account(tpl)
        if not account.is_file():
            problems.append(f"{tpl.name}: no committed account {account.name}")
            continue
        try:
            rendered = render(_lf(tpl.read_text(encoding="utf-8")), kn, tpl.name)
        except al.AreaLinesStop as e:
            problems.append(f"{tpl.name}: {e}")
            continue
        committed = _lf(account.read_text(encoding="utf-8"))
        if rendered != committed:
            a, b = rendered.split("\n"), committed.split("\n")
            n = next((i for i in range(min(len(a), len(b))) if a[i] != b[i]), min(len(a), len(b)))
            problems.append(
                f"{account.name} differs from {tpl.name} rendered from key_numbers.json at line {n + 1}: "
                f"rendered {a[n][:90] if n < len(a) else '(ends)'!r}, committed {b[n][:90] if n < len(b) else '(ends)'!r}"
            )
    return problems


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--check",
        action="store_true",
        help="fail when a committed account differs from its template rendered from key_numbers.json",
    )
    mode.add_argument(
        "--render",
        action="store_true",
        help="rewrite each account from its template and key_numbers.json (the pipeline's task claims_accounts)",
    )
    ap.add_argument("--key-numbers", default=str(ROOT / KEY_NUMBERS))
    ap.add_argument("--claims", default=str(ROOT / CLAIMS_DIR))
    a = ap.parse_args(argv)
    kn = json.loads(pathlib.Path(a.key_numbers).read_text(encoding="utf-8"))
    if a.render:
        for account in write_accounts(a.claims, kn):
            print(f"rendered {account} from {a.key_numbers}")
        return 0
    problems = check(a.claims, kn)
    for p in problems:
        print("FAIL", p)
    if not problems:
        print(
            f"ok: every committed account in {a.claims} is its template rendered from {a.key_numbers}"
        )
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
