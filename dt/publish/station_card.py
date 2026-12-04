"""grid-0.2.0, slice 1: what a substation card says, decided from the Validator's tier_notes.json and nothing else.

The card's words are the Validator's. This module only checks the file's shape, looks one station up, and turns it into the lines a card
shows. It never invents a tier, never sums series, and never draws a series the notes say is not available.

The file (written by the Validator, output/tier_notes.json; the check below stops on anything it does not understand):

    {"version": 1,
     "areas":    {"KANSAI": {"as_of_note": {"en": "...", "ja": "..."}}, ...},      # only the areas that have a note
     "stations": {"KANSAI/<register station id>": {                                 # the register basis (5,968), not the engine id
         "tier": {"en": "...", "ja": "..."},
         "series": "own" | "shared" | "not_available",
         "shared_with": ["<register name>", ...],          # "shared": the other stations that read the same series;
                                                           # "not_available": the stations sharing it, one of which shows it
         "engine_ids": ["<engine id>", ...],               # the series files this station reads; several: listed, never combined
         "flag": {"en": "...", "ja": "..."} | null,
         ... optional: tier_code, in_decision_layer, shared_with_count, register_stations_for_engine_id, station_name}}}

Top level also carries `meta` (provenance and counts) and `tier_words` (the words for each tier code); both are read for shape only.

Interim ruling (Lead, D54 pending): the SERVED card does not show a per-station validation tier, because it would reveal which stations
have an answer key. The card shows the series basis in words and the area's as-of note. The per-station tier is returned only when
`include_tier` is true, which defaults to SHOW_STATION_TIER, False; the local internal view turns it on. Turning it on for the served
page later is that one constant.

A card looks its station up by register id and reads its engine ids; the hourly files are keyed by engine id. An engine id with no
register station has no card.
"""

import json
import re

from dt.publish import product_text

SERIES = ("own", "shared", "not_available")
LANGS = ("en", "ja")
TOP_KEYS = {"version", "areas", "stations", "meta", "tier_words"}
SHOW_STATION_TIER = False  # one flag: the served card shows no per-station validation tier
STATION_KEYS = {
    "tier",
    "series",
    "shared_with",
    "engine_ids",
    "flag",
    "tier_code",
    "in_decision_layer",
    "shared_with_count",
    "register_stations_for_engine_id",
    "station_name",
}
UNCLASSIFIED = {"en": "tier not yet recorded", "ja": "区分は未記録"}  # cjk-ok: ja-ui


class NotesError(SystemExit):
    """tier_notes.json is not in the shape the card understands. Raised before a card is drawn."""


def _text(value, where, allow_null=False):
    if value is None and allow_null:
        return
    if (
        not isinstance(value, dict)
        or set(value) != set(LANGS)
        or not all(isinstance(value[k], str) and value[k].strip() for k in LANGS)
    ):
        raise NotesError(
            f"stop: {where} must be an object with non-empty 'en' and 'ja' strings (the language rule)"
        )


def check_notes(notes):
    """Returns notes unchanged, or raises NotesError naming the first problem."""
    if not isinstance(notes, dict) or set(notes) - TOP_KEYS or notes.get("version") != 1:
        raise NotesError(
            "stop: tier_notes.json must be an object with version 1 and only the keys "
            + ", ".join(sorted(TOP_KEYS))
        )
    if not isinstance(notes.get("areas", {}), dict) or not isinstance(
        notes.get("stations", {}), dict
    ):
        raise NotesError("stop: tier_notes.json 'areas' and 'stations' must be objects")
    if not isinstance(notes.get("meta", {}), dict) or not isinstance(
        notes.get("tier_words", {}), dict
    ):
        raise NotesError("stop: tier_notes.json 'meta' and 'tier_words' must be objects")
    for code, words in notes.get("tier_words", {}).items():
        _text(words, f"tier_words {code!r}")
    for area, a in notes.get("areas", {}).items():
        if not isinstance(a, dict) or set(a) - {"as_of_note"}:
            raise NotesError(f"stop: area {area!r} may carry only an as_of_note")
        if "as_of_note" in a:
            _text(a["as_of_note"], f"area {area!r} as_of_note")
    for key, s in notes.get("stations", {}).items():
        if "/" not in key or not isinstance(s, dict):
            raise NotesError(f"stop: station entry {key!r} is not 'AREA/id' with an object")
        extra = set(s) - STATION_KEYS
        if extra:
            raise NotesError(
                f"stop: station {key!r} has keys the card does not understand: {sorted(extra)}"
            )
        _text(s.get("tier"), f"station {key!r} tier (a card never defaults one)")
        _text(s.get("flag"), f"station {key!r} flag", allow_null=True)
        if s.get("series") not in SERIES:
            raise NotesError(
                f"stop: station {key!r} has series {s.get('series')!r}, expected one of {SERIES}"
            )
        if s["series"] == "shared" and not s.get("shared_with") and not s.get("shared_with_count"):
            raise NotesError(
                f"stop: station {key!r} says its series is shared but gives neither names nor a count"
            )
        if s.get("shared_with_count") is not None and (
            not isinstance(s["shared_with_count"], int) or s["shared_with_count"] < 0
        ):
            raise NotesError(
                f"stop: station {key!r} shared_with_count must be a non-negative integer"
            )
        if s["series"] == "own" and s.get("shared_with"):
            raise NotesError(f"stop: station {key!r} names shared stations but its series is 'own'")
        for field in ("shared_with", "engine_ids"):
            if not all(isinstance(x, str) and x for x in s.get(field, [])):
                raise NotesError(
                    f"stop: station {key!r} field {field} must be a list of non-empty strings"
                )
    return notes


def load_notes(path):
    with open(path, encoding="utf-8") as f:
        return check_notes(json.load(f))


def card(notes, utility, station_id, lang="en", include_tier=None):
    """The lines one card shows, in `lang`: {"tier", "series", "series_note", "as_of_note", "flag", "engine_ids"}.
    "tier" is None unless include_tier (default SHOW_STATION_TIER) is true. A station the notes do not list is shown as unclassified;
    it is never given a tier the Validator did not write."""
    include_tier = SHOW_STATION_TIER if include_tier is None else include_tier
    if lang not in LANGS:
        raise NotesError(f"stop: language {lang!r} is not one of {LANGS}")
    key = f"{utility}/{station_id}"
    area = notes.get("areas", {}).get(utility, {})
    as_of = area["as_of_note"][lang] if "as_of_note" in area else None
    s = notes.get("stations", {}).get(key)
    if s is None:
        return {
            "tier": UNCLASSIFIED[lang] if include_tier else None,
            "series": "own",
            "series_note": None,
            "as_of_note": as_of,
            "flag": None,
            "engine_ids": [],
            "series_names": [],
            "series_count": 0,
        }
    note = None
    ids = list(s.get("engine_ids", []))
    if s["series"] == "shared":
        names = s.get("shared_with") or []
        n = max(
            len(names), s.get("shared_with_count") or 0
        )  # some sharers are outside the register and have no name here
        # The labels are the glossary's key-collision row, word for word; the names or the count follow in brackets.
        if lang == "en":
            note = "Series shared with another substation" + (
                f" ({', '.join(names)})" if names else f" ({n} substations)" if n > 1 else ""
            )
        else:
            note = "他の配変と系列を共有" + (  # cjk-ok: ja-ui
                f"({'、'.join(names)})" if names else f"({n}配変)" if n > 1 else ""  # cjk-ok: ja-ui
            )
    elif s["series"] == "not_available":
        names = s.get("shared_with") or []
        if lang == "en":
            note = "Series not available" + (
                f" (shown only for the larger of: {', '.join(names)})" if names else ""
            )
        else:
            note = "系列なし" + (  # cjk-ok: ja-ui
                f"(規模の大きい配変にのみ表示:{'、'.join(names)})" if names else ""  # cjk-ok: ja-ui
            )
    elif s["series"] == "own" and s.get("flag"):
        note = s[
            "flag"
        ][
            lang
        ]  # an own series the Validator marked (no covariates): its words replace "Own series", they never sit beside it
    if len(ids) > 1:
        extra = (
            f"{len(ids)} series in the estimate; not combined"
            if lang == "en"
            else f"推計の系列が{len(ids)}本あり、合算しません"  # cjk-ok: ja-ui
        )
        note = (note + "; " if lang == "en" and note else note + "。" if note else "") + extra
    names = s.get("shared_with") or []
    return {
        "tier": s["tier"][lang] if include_tier else None,
        "series": s["series"],
        "series_note": note,
        "as_of_note": as_of,
        "flag": s["flag"][lang] if s.get("flag") else None,
        "engine_ids": ids,
        "series_names": list(names),
        "series_count": max(len(names), s.get("shared_with_count") or 0),
    }


def typical_keys(notes):
    """The register stations that carry an embedded typical-day block, in the order their blocks are stored: sorted keys of the
    stations whose series may be drawn (the same rule as draws_series). A station with no series has no block and no index."""
    return [
        k
        for k, s in sorted(notes.get("stations", {}).items())
        if s["series"] != "not_available" and len(s.get("engine_ids", [])) == 1
    ]


def typical_keys_from_payload(payload):
    """The keys of a served payload that carry an embedded block, in block order (their 'typical' index)."""
    pairs = sorted((s["typical"], k) for k, s in payload["stations"].items() if "typical" in s)
    if [i for i, _ in pairs] != list(range(len(pairs))):
        raise NotesError("stop: the typical indexes of the payload are not 0..n-1")
    return [k for _, k in pairs]


CARD_COPY_FILE = "docs/product/copy/station-card.md"
# The items of the copy file the card needs, in both languages. The card has no wording of its own for any of them.
# The validation tier on the card (grid-0.5.1, Zetrach-Solution/power-grid-dt-history#735; the Lead's ruling on Zetrach-Solution/power-grid-dt-history#480): internal-preview builds only. The notes' tier codes map to the page's own short names,
# so the page never holds a code; a station whose code is None has no tier, which is not "not yet validated" (a tier of its own).
TIER_WORDS = {
    "T1_measured": "measured",
    "T2_aggregate": "aggregate",
    "T3_proxy": "notyet",
    None: "none",
}
TIER_ITEMS = (
    "Validation tier, label",
    "Validation tier, compared with measurements",
    "Validation tier, checked against the area total",
    "Validation tier, not yet validated",
    "Validation tier, none",
    "Validation tier, caveat",
)
CARD_ITEMS = (
    "Tab title",
    "Title",
    "Subtitle",
    "Search, placeholder",
    "Series, own",
    "Series, shared",
    "Series, shared, count only",
    "Series, not available",
    "Series, not available, larger shown",
    "Several series",
    "Typical days, caption",
    "Typical weekday",
    "Typical weekend day",
    "Net flow, axis",
    "Total demand, axis",
    "Full year, caption",
    "Full year, loading",
    "Full year, needs a standard browser",
    "Full year, not read",
    "Levels note",
    *TIER_ITEMS,
)


def load_card_copy(text):
    """{"en": {item: text}, "ja": {item: text}} from the product manager's copy file, read through dt/publish/product_text.py.
    Stops if an item is missing in either language."""
    c = product_text.parse(text, "station-card.md")
    for lang in ("en", "ja"):
        missing = [k for k in CARD_ITEMS if k not in c.get(lang)]
        if missing:
            raise NotesError(f"stop: the card copy file lacks {missing} in {lang}")
    return {"en": dict(c.en), "ja": dict(c.ja)}


def series_note(c, lang, labels):
    """The series basis in words for a card `c` (the result of card()), from the copy file's items for `lang`; None for a station
    with its own single series, which the page words with the 'Series, own' item. The names or the count fill the item's placeholder;
    a shared series with neither shows the item up to its bracket."""
    L = labels[lang]
    names = c["series_names"]
    joiner = "、" if lang == "ja" else ", "
    note = None
    if c["series"] == "shared":
        if names:
            note = L["Series, shared"].replace("{names}", joiner.join(names))
        elif c["series_count"] > 1:
            note = L["Series, shared, count only"].replace("{n}", str(c["series_count"]))
        else:
            note = re.split(r"\s*[(（]\{names\}", L["Series, shared"])[0]
    elif c["series"] == "not_available":
        note = (
            L["Series, not available, larger shown"].replace("{names}", joiner.join(names))
            if names
            else L["Series, not available"]
        )
    elif c["series"] == "own" and c.get("flag"):
        note = c[
            "flag"
        ]  # the Validator's words for an own series that is not specific to the station: they replace the page's 'Series, own' line
    n_ids = len(c["engine_ids"])
    if n_ids > 1:
        extra = L["Several series"].replace("{n}", str(n_ids))
        note = (note + "; " if lang == "en" and note else note + "。" if note else "") + extra
    return note


def served_payload(notes, area_lines=None, *, labels, with_tier=False):
    """What the served page carries for the cards, built from the notes without the per-station tier (D54 interim ruling) and without the
    collision flag: for each register station its name, the series basis in both languages, and the path of the series file when a line
    may be drawn. Plus each area's as-of note. `area_lines` ({AREA: {"en", "ja"}}) is the optional area-level validation line, passed
    through after the same two-language check; the card reads the figures it quotes from docs/key_numbers.json, never from typed text.
    `with_tier` (internal-preview builds only) adds each station's validation tier as a short name ("vt": measured, aggregate, notyet or none), read from the notes'
    tier_code on the register basis; a code the card does not know, or a station without the field, stops the build."""
    from dt.publish import hourly_export as he

    out = {"version": 1, "areas": {}, "stations": {}}
    typical_index = {k: i for i, k in enumerate(typical_keys(notes))}
    for area, line in (area_lines or {}).items():
        _text(line, f"area line {area!r}")
        out["areas"].setdefault(area, {})["line"] = line
    for key, s in sorted(notes.get("stations", {}).items()):
        area, sid = key.split("/", 1)
        en, ja = card(notes, area, sid, "en"), card(notes, area, sid, "ja")
        entry = {
            "name": s.get("station_name") or sid,
            "series": s["series"],
            "note": {"en": series_note(en, "en", labels), "ja": series_note(ja, "ja", labels)},
            "file": he.station_path(area, en["engine_ids"][0])
            if draws_series(en) and en["engine_ids"]
            else None,
        }
        if with_tier:
            if "tier_code" not in s:
                raise NotesError(
                    f"stop: station {key!r} has no tier_code field; the tier is not guessed"
                )
            if s["tier_code"] not in TIER_WORDS:
                raise NotesError(
                    f"stop: station {key!r} has tier_code {s['tier_code']!r}, which the card does not know"
                )
            entry["vt"] = TIER_WORDS[s["tier_code"]]
        if key in typical_index:
            entry["typical"] = typical_index[key]
        out["stations"][key] = entry
    return out


def draws_series(c):
    """Whether the card may draw a line: never for a series the notes mark not available, and never one drawn as a sum of several."""
    return c["series"] != "not_available" and len(c["engine_ids"]) <= 1
