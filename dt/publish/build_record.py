"""The record a build leaves in the publication database before anything else is loaded: metadata.build_info (one row per run), metadata.build_definition (named
definitions and counts the run was built with) and pub.area (the ten areas, north to south).

Nothing here touches a database. A figure is never typed here: the counts come from the Operator's output of db/pub/build_values.sql (`name|value|unit` lines), the two
hashes are of the files themselves, and the only values written in this module are the build definitions that are choices rather than measurements (NAMED).
"""

import hashlib
import pathlib
import re
import subprocess

from dt.publish import area_lines, register_page
from dt.registry import fingerprint

NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,99}")
HEX40 = re.compile(r"[0-9a-f]{40}")
CHATTER = {"BEGIN", "SET", "ROLLBACK", "COMMIT"}  # what psql prints around a read-only query
FOOTER = "--- stderr"
# The definitions that are choices, not measurements; the words of the claim are the Validator's (PGDT_state/validator/headroom_claim_text_2026-10-23.md). The claim names no estimate tag.
NAMED = {
    "opening_finding_margin_pp": (
        "2",
        "percentage points",
    ),  # Lead's ruling: areas within this many points of the leader are named in the opening finding
    "opening_finding_agreed": (
        "1",
        "flag",
    ),  # the Lead's confirmation of 2026-10-22: the opening finding's rule is agreed
    "share_below_zero_rule_agreed": ("1", "flag"),  # likewise the share-below-zero rule
    "headroom_claim_id": ("headroom-indicative", None),
    "headroom_claim": (
        "Indicative headroom is a screening value from each substation's operating capacity and this project's estimated hourly net flow; it is not an "
        "engineering study and not the available capacity a utility publishes.",
        None,
    ),
}
REPO = pathlib.Path(__file__).resolve().parents[2]
CHANGELOG = REPO / "docs" / "changelog" / "estimate.md"
UNRELEASED = "unreleased (after estimate-0.6.5)"  # what build_info.estimate_version says while the changelog names no released version (Lead, 2026-10-23)
TAG = re.compile(r"estimate-\d+\.\d+\.\d+")
RELEASED_HEADING = re.compile(r"^## \[(estimate-\d+\.\d+\.\d+)\] - (\d{4}-\d{2}-\d{2})\s*$", re.M)


class RecordStop(SystemExit):
    """A rule failed; raised before anything is sent to a database."""


def parse_values(text):
    """[(name, value, unit)] from the output of build_values.sql. Comment lines (#) and the psql chatter are skipped; any other line that is not `name|value|unit` stops
    the build (a line is never dropped quietly), and so does a repeated name or an empty value."""
    out, seen = [], set()
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.startswith(
            FOOTER
        ):  # the Operator's capture footer: stderr notices and the exit code; a failed query stops the build
            tail = [x.strip() for x in lines[i + 1 :] if x.strip()]
            if not tail or tail[-1] != "rc 0":
                raise RecordStop("stop: the query output ends with a non-zero or missing exit code")
            lines = lines[:i]
            break
    for number, line in enumerate(lines, 1):
        line = line.strip()
        if not line or line.startswith("#") or line in CHATTER:
            continue
        parts = line.split("|")
        if len(parts) != 3 or not NAME.fullmatch(parts[0]) or not parts[1].strip():
            raise RecordStop(
                f"stop: line {number} is not a build value (name|value|unit): {line[:80]!r}"
            )
        if parts[0] in seen:
            raise RecordStop(f"stop: the build value {parts[0]!r} appears twice")
        seen.add(parts[0])
        out.append((parts[0], parts[1].strip(), parts[2].strip() or None))
    if not out:
        raise RecordStop("stop: the values file holds no build value")
    return out


def released_tags(changelog_text):
    """The tags the changelog lists as released: a heading `## [estimate-X.Y.Z] - YYYY-MM-DD`. `- never released` is not a date, so that entry is not a release."""
    return {tag for tag, _ in RELEASED_HEADING.findall(changelog_text)}


def check_estimate_version(version, changelog_text):
    """The estimate version a build may record: the unreleased label, or a tag the changelog lists as released. Anything else, a tag the changelog calls unreleased included, stops."""
    if version == UNRELEASED:
        return version
    if TAG.fullmatch(version) and version in released_tags(changelog_text):
        return version
    named = (
        f"the tag {version!r} is not listed as released in docs/changelog/estimate.md"
        if TAG.fullmatch(version)
        else f"{version!r} is neither a released tag nor {UNRELEASED!r}"
    )
    raise RecordStop(f"stop: estimate version: {named}")


def refuse_tag_in_text(name, text):
    """A claim's words name no estimate tag: a tag in the text would claim a version the data may not be."""
    found = TAG.findall(text)
    if found:
        raise RecordStop(
            f"stop: the text of {name!r} names the estimate tag {found[0]!r}; a claim never names a version"
        )


def estimate_definitions(changelog_text):
    """The definitions derived from the changelog, never typed: the run ids the estimate is made of (area=run, sorted by area name) and the sha256 of the changelog."""
    from dt.publish import hourly_export

    ids = hourly_export.run_ids_from_changelog(changelog_text)
    ordered = ";".join(f"{a}={ids[a]}" for a in sorted(ids))
    return {
        "estimate_run_ids": (ordered, None),
        "estimate_changelog_sha256": (
            hashlib.sha256(changelog_text.encode("utf-8")).hexdigest(),
            None,
        ),
    }


def definitions(values, changelog_text=None):
    """The rows of metadata.build_definition (sans run id): the measured values, the named choices and (given the changelog) the estimate's run ids and changelog hash, sorted by name;
    a name in two sources stops, and so does a claim text that names an estimate tag."""
    named = dict(NAMED)
    if changelog_text is not None:
        named.update(estimate_definitions(changelog_text))
    clash = sorted({n for n, _, _ in values} & set(named))
    if clash:
        raise RecordStop(
            f"stop: {clash[0]!r} is a named definition of the build and must not come from the values file too"
        )
    for name in ("headroom_claim", "headroom_claim_id"):
        refuse_tag_in_text(name, named[name][0])
    rows = [{"name": n, "value": v, "unit": u} for n, v, u in values] + [
        {"name": n, "value": v, "unit": u} for n, (v, u) in sorted(named.items())
    ]
    return sorted(rows, key=lambda r: r["name"].encode("utf-8"))


def areas():
    """The rows of pub.area (sans run id), north to south: the order the register page and the area lines already use."""
    return [
        {
            "utility": a,
            "name_en": register_page.AREA_NAMES[a][0],
            "name_ja": register_page.AREA_NAMES[a][1],
            "north_south": i,
        }
        for i, a in enumerate(area_lines.AREAS, 1)
    ]


def file_sha256(path, rule="bytes"):
    """The digest of the file. `bytes` (the default) is the file as it sits on disk: the tier notes are not in git, and their digest is the one the export manifests carry. `lf` reads
    CRLF as LF (dt/registry/fingerprint.py), so a Windows checkout and the committed blob give one value: for a file that git stores, docs/key_numbers.json."""
    return hashlib.sha256(
        fingerprint.content_bytes(pathlib.Path(path).read_bytes(), rule)
    ).hexdigest()


def head_sha():
    """The commit the code is at, from git (never typed). Stops when it is not a full 40-character hash."""
    out = subprocess.run(
        ["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=REPO, timeout=30
    ).stdout.strip()
    if not HEX40.fullmatch(out):
        raise RecordStop("stop: git did not give a commit hash")
    return out


def info(run_id, main_sha, estimate_version, tier_notes_sha256, key_numbers_sha256):
    if not HEX40.fullmatch(main_sha):
        raise RecordStop(f"stop: main sha {main_sha!r} is not a full 40-character hash")
    for label, sha in (("tier notes", tier_notes_sha256), ("key numbers", key_numbers_sha256)):
        if not re.fullmatch(r"[0-9a-f]{64}", sha):
            raise RecordStop(f"stop: the {label} sha256 is not 64 hex characters")
    if estimate_version != UNRELEASED and not re.fullmatch(
        r"[A-Za-z0-9_.+-]{1,64}", estimate_version
    ):
        raise RecordStop(f"stop: estimate version {estimate_version!r} is not a plain version name")
    return {
        "run_id": run_id,
        "main_sha": main_sha,
        "estimate_version": estimate_version,
        "tier_notes_sha256": tier_notes_sha256,
        "key_numbers_sha256": key_numbers_sha256,
    }
