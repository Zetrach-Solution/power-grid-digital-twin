"""grid-0.2.0, slice 1: the card's area-level validation lines, filled from docs/key_numbers.json.

The product manager writes one line per area in English and Japanese, each figure a {kn:<dotted path>} placeholder (COPY_FILE below, in the
one copy shape: a `| Key | EN |` table and a JA fence of `| Key | JA |` rows, the key being the area code). This module reads them through
dt/publish/product_text.py and fills each placeholder
from key_numbers.json. No number is typed here. The build stops, rather than shows a wrong line, when:
  - a placeholder names a key that is not in the file, or whose value is not a number;
  - a filled value is zero (the lines carry a clause only for a non-zero count, so a zero means a tier changed and the copy is stale);
  - a placeholder is left unfilled, an area has no line in one language, or there is a line for an area that is not one of the ten.
"""

import json
import pathlib
import re

from dt.publish import product_text  # noqa: E402

COPY_FILE = (
    "docs/product/copy/area-lines.md"  # in the repository; the card reads no copy from outside it
)

AREAS = (
    "HOKKAIDO",
    "TOHOKU",
    "TEPCO",
    "CHUBU",
    "HOKURIKU",
    "KANSAI",
    "CHUGOKU",
    "SHIKOKU",
    "KYUSHU",
    "OKINAWA",
)
KEYS = ("area_lines_en", "area_lines_ja")
PLACEHOLDER = re.compile(r"\{kn:([^}]*)\}")


class AreaLinesStop(SystemExit):
    pass


def stop(msg):
    raise AreaLinesStop(f"stop: {msg}")


def load_blocks(text):
    """The copy file -> {"area_lines_en": {AREA: text}, "area_lines_ja": {...}}, read through product_text. Both languages must have rows."""
    c = product_text.parse(text, "area-lines.md")
    for lang, d in (("area_lines_en", c.en), ("area_lines_ja", c.ja)):
        if not d:
            stop(
                f"the copy file has no {lang} rows (a `| Key | EN |` table and a JA fence of `| Key | JA |` rows, keyed by area code)"
            )
    return {"area_lines_en": dict(c.en), "area_lines_ja": dict(c.ja)}


def _resolve(kn, path):
    cur = kn
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            stop(f"key_numbers.json has no {path!r} (missing {part!r})")
        cur = cur[part]
    return cur


def _format(path, v):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        stop(f"{path!r} is not a number in key_numbers.json: {v!r}")
    if v == 0:
        stop(
            f"{path!r} is zero in key_numbers.json; a line quotes only a non-zero count, so the copy needs the clause removed"
        )
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return f"{v:,}" if isinstance(v, int) else f"{v:g}"


def fill(text, kn, where=""):
    """Replaces every {kn:path} in `text`. A leftover or malformed placeholder stops."""

    def one(m):
        path = m.group(1).strip()
        if not path:
            stop(f"an empty placeholder {m.group(0)!r} in {where}")
        return _format(path, _resolve(kn, path))

    out = PLACEHOLDER.sub(one, text)
    if "{kn" in out or "}" in out and "{" in out:
        stop(f"an unfilled or malformed placeholder is left in {where}: {out[:80]!r}")
    return out


def check_tolerance(raw, kn, where):
    """The tolerance-band clause belongs to exactly the areas listed in capture_fy2024.outside_10pct (today Okinawa alone), not to a fixed area.
    raw: {AREA: copy text before filling}. A line has the clause when it holds both band placeholders. A mismatch stops, so that an area entering
    or leaving the list cannot ship with the wrong copy."""
    outside = set(_resolve(kn, "capture_fy2024.outside_10pct"))
    has = {
        a
        for a, t in raw.items()
        if "capture.tolerance_lower_pct" in t and "capture.tolerance_upper_pct" in t
    }
    if has != outside:
        stop(
            f"{where}: the tolerance-band clause is on {sorted(has)} but key_numbers lists {sorted(outside)} outside the band; the copy must match"
        )


def build(copy_text, kn):
    """{AREA: {"en": line, "ja": line}} for all ten areas, filled from the key numbers dict `kn`."""
    blocks = load_blocks(copy_text)
    en, ja = blocks["area_lines_en"], blocks["area_lines_ja"]
    for name, d in (("area_lines_en", en), ("area_lines_ja", ja)):
        extra = sorted(set(d) - set(AREAS))
        missing = [a for a in AREAS if a not in d]
        if extra or missing:
            stop(f"{name} must have exactly the ten areas; missing {missing}, not an area {extra}")
        for a, t in d.items():
            if not isinstance(t, str) or not t.strip():
                stop(f"{name} {a} is empty")
    check_tolerance(en, kn, "area_lines_en")
    check_tolerance(ja, kn, "area_lines_ja")
    return {
        a: {
            "en": fill(en[a], kn, f"area_lines_en {a}"),
            "ja": fill(ja[a], kn, f"area_lines_ja {a}"),
        }
        for a in AREAS
    }


def build_from_files(copy_path, key_numbers_path):
    kn = json.loads(pathlib.Path(key_numbers_path).read_text(encoding="utf-8"))
    return build(pathlib.Path(copy_path).read_text(encoding="utf-8"), kn)
