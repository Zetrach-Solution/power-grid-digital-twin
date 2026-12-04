"""`reproduce.json` — everything a third party needs to obtain the same numbers.

The strongest thing this project can hand someone is not a document arguing that
the figures are right, but a file that lets them check. Four things determine a
result here, and all four go in:

    which code        git commit, and it must exist in this repository
    which parameters  the scientific config, by version and digest
    which inputs      required files by sha256, raw data by manifest, tables by state
    what was derived  LF_REAL, PLOAD_SCALE and friends, with their formulas

The fourth is the one usually missing, and it is the one that cost eleven days.

    python -m dt reproduce --run stage2_pvaware_fy2024_tepco   # write the file
    python -m dt reproduce --check <file>                      # compare with now
"""

import hashlib
import json
import pathlib
import subprocess
import sys
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[2]


def git_commit() -> str | None:
    r = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True
    )
    return r.stdout.strip() or None


def commit_exists(sha: str | None) -> bool:
    if not sha:
        return False
    return (
        subprocess.run(["git", "cat-file", "-t", sha], cwd=ROOT, capture_output=True).returncode
        == 0
    )


def build(
    run_id: str, model_version: str = "v6_5", with_tables: bool = True, rule: str | None = None
) -> dict[str, Any]:
    from dt.registry import derived, fingerprint

    sha = git_commit()
    return {
        "_what": "Everything needed to reproduce this run. See docs/RERUN.md.",
        "run_id": run_id,
        "code": {"git_commit": sha, "in_this_repository": commit_exists(sha)},
        "parameters": {"model_version": model_version},
        "inputs": fingerprint.collect(
            model_version, with_tables=with_tables, rule=rule or fingerprint.DEFAULT_RULE
        ),
        "derived": derived.load(model_version),
    }


def rule_of(doc: dict[str, Any]) -> str:
    """The file hash rule a record was written with. One that names none predates IWA-136."""
    return doc.get("inputs", {}).get("file_hash_rule", "bytes")


def rehashed(
    doc: dict[str, Any], bytes_now: dict[str, str | None], lf_now: dict[str, str | None], today: str
) -> dict[str, Any]:
    """`doc` moved from the "bytes" rule to "lf", with nothing else changed (IWA-136).

    `bytes_now` and `lf_now` are {file: digest} of the files as they are now, under each rule.
    Refused unless every recorded digest is the file's bytes now: re-describing is only
    honest for the same bytes. The digest is recomputed over the record's own content, and
    the old one is kept beside it.
    """
    if rule_of(doc) != "bytes":
        raise ValueError(f"already under the {rule_of(doc)!r} rule")
    ins = dict(doc["inputs"])
    moved = sorted(rel for rel, h in ins["files"].items() if bytes_now.get(rel) != h)
    if moved:
        raise ValueError("the files are not the bytes this record describes: " + ", ".join(moved))
    old_digest = ins.pop("digest", None)
    ins["files"] = {rel: lf_now[rel] for rel in ins["files"]}
    ins["file_hash_rule"] = "lf"
    blob = json.dumps(ins, sort_keys=True, ensure_ascii=False)
    ins["digest"] = hashlib.sha256(blob.encode()).hexdigest()[:16]
    out = dict(doc, inputs=ins)
    out["_rehashed"] = {
        "on": today,
        "ticket": "IWA-136",
        "from_rule": "bytes",
        "old_digest": old_digest,
        "note": "files re-described in their committed form; every other value as recorded",
    }
    return out


def write(
    run_id: str, path: str | pathlib.Path | None = None, model_version: str = "v6_5"
) -> pathlib.Path:
    doc = build(run_id, model_version)
    p = pathlib.Path(path) if path else ROOT / "artifacts" / "runs" / f"{run_id}.reproduce.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return p


def compare(path: str | pathlib.Path, model_version: str = "v6_5") -> list[str]:
    """Diff a stored reproduce.json against the current state.

    Reports differences rather than a verdict. Whether a changed input is a problem
    depends on what changed, and that judgement belongs to a person — but they can
    only make it if the difference is put in front of them.
    """
    ref = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    cur = build(ref.get("run_id", "?"), model_version, rule=rule_of(ref))  # the record's own rule
    out: list[str] = []

    def walk(a: Any, b: Any, prefix: str = "") -> None:
        if isinstance(a, dict) and isinstance(b, dict):
            for k in sorted(set(a) | set(b)):
                walk(a.get(k, "<absent>"), b.get(k, "<absent>"), f"{prefix}.{k}" if prefix else k)
        elif a != b:
            out.append(f"  {prefix}: {a} -> {b}")

    for section in ("code", "parameters", "inputs", "derived"):
        walk(ref.get(section, {}), cur.get(section, {}), section)
    return out


def main(argv: list[str]) -> int:
    import argparse

    ap = argparse.ArgumentParser(prog="dt reproduce")
    ap.add_argument("--run", help="run id to describe")
    ap.add_argument("--check", help="compare an existing reproduce.json with now")
    ap.add_argument(
        "--rehash",
        help="move an existing reproduce.json to the committed-form "
        "file hash (IWA-136), changing nothing else",
    )
    ap.add_argument(
        "--approval", help="with --rehash: where the project lead approved it (recorded)"
    )
    ap.add_argument("--no-tables", action="store_true", help="skip database state (offline)")
    a = ap.parse_args(argv)
    if a.rehash:
        if not (a.approval or "").strip():
            print(
                "not rehashed: --rehash changes a frozen record, which needs the project lead's "
                "approval (decision 0008 §2); give --approval '<where it was given>'",
                file=sys.stderr,
            )
            return 2
        import datetime

        from dt.registry import fingerprint

        p = pathlib.Path(a.rehash)
        doc = json.loads(p.read_text(encoding="utf-8"))
        try:
            new = rehashed(
                doc,
                fingerprint.files("bytes"),
                fingerprint.files("lf"),
                datetime.date.today().isoformat(),
            )
        except ValueError as e:
            print(f"not rehashed: {e}", file=sys.stderr)
            return 1
        new["_rehashed"]["approval"] = a.approval.strip()
        p.write_text(json.dumps(new, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(
            f"[rehashed] {p}: files now in their committed form; digest "
            f"{new['_rehashed']['old_digest']} -> {new['inputs']['digest']}"
        )
        return 0
    if a.check:
        ref = json.loads(pathlib.Path(a.check).read_text(encoding="utf-8"))
        if rule_of(ref) == "bytes":
            print(
                f"note: {a.check} hashes files as they sit on disk (written before IWA-136), so it "
                f"matches only a checkout with the same line endings",
                file=sys.stderr,
            )
        d = compare(a.check)
        if d:
            print(f"differs from {a.check}:")
            print("\n".join(d[:40]))
            return 1
        print(f"identical to {a.check}")
        return 0
    if not a.run:
        ap.error("give --run or --check")
    p = write(a.run)
    doc = json.loads(p.read_text(encoding="utf-8"))
    print(f"[written] {p.relative_to(ROOT).as_posix()}")
    print(
        f"  code {doc['code']['git_commit']} "
        f"({'in repo' if doc['code']['in_this_repository'] else '★NOT in repo'})"
    )
    print(f"  inputs digest {doc['inputs']['digest']}")
    print(
        f"  derived: {', '.join(k for k in doc['derived'] if not k.startswith('_')) or 'none recorded'}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
