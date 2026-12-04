"""JMA MSM surface forecasts as issued: which bytes of a file to ask for, how to check what comes back,
and the table one forecast becomes. No network and no database here.

Why. `etl_msm_gpv.py` keeps forecast hours 0 to 2 of every run and only two variables, so it holds
something close to an analysis, not the forecast a forecaster had in hand. A backtest with as-of
features needs every lead time of a run, stamped with the time it could have been read (Zetrach-Solution/power-grid-dt-history#860). The
data scout's dossier (PGDT_state/data_scout/weather_forecasts_as_issued_2026-10-24.md, source A)
recommends the original GRIB2 files on the Kyoto University RISH archive.

Those files are one GRIB2 message holding about 190 fields and no index, so `grib2_sections` walks the
sections. A whole file is about 69 MB, of which a backtest needs 6 variables. The fetcher therefore
asks only for the fields it needs, by HTTP byte range:

  1. `plan(layout, wanted)`: the byte spans of the header (sections 0 and 1) and of each wanted
     field, with the grid section each one relies on, merged where they touch.
  2. `range_header(spans)` for the request; `parse_byteranges(...)` for the 206 reply, a single part
     or multipart/byteranges, with every part's offsets and length checked.
  3. `field_message(...)`: one wanted field rebuilt as a complete one-field message, refused unless
     its section 4 names the variable and lead time it was planned for. A planned offset is a
     hypothesis, and the bytes must confirm it.

The layout comes from a file's own sections, never from a configured table of offsets. The dossier
measured every field of the sample at exactly 364,537 bytes, but that is a property of one file, and
a field order can change between files.

Times. Four times are kept apart:
  - initial time: the time the run starts from, as JMA names it; the GRIB2 reference time;
  - lead hours: hours from the initial time to the valid time. For an instantaneous field
    (template 4.0) that is the GRIB2 forecastTime. For a field processed over an interval
    (template 4.8: MSM's radiation, a mean over the hour before) forecastTime is the START of the
    interval, so lead hours are forecastTime plus the interval length, and `interval_hours` says
    how long the interval was (the Reviewer and the Validator on Zetrach-Solution/power-grid-dt-history#873). The interval end in
    section 4 must agree with the reference time plus those hours, or the field is refused;
  - valid time: initial time plus lead hours, the hour the value describes (for an interval, its
    end);
  - available at: the earliest time the run could have been read. This is the time a backtest
    filters on: the later of the initial time plus the delivery delay the distributor publishes
    for the file's segment (`DELIVERY`) and the file's modification time on the archive, when
    recorded. Each row
    says which one it is (`available_basis`): `archive_mtime` when the file time was later,
    `publisher_stated_delivery` otherwise.
  A backtest counts a row as a forecast at as-of time T only if available at <= T < valid time; that
  rule is the backtest's, not this module's (the Validator, Zetrach-Solution/power-grid-dt-history#873).

Layout template. A file's layout, with its date taken out (`template_of`), is recorded once per segment
from a real file, next to this module (`TEMPLATES`). It was derived from the RISH sample of 2024-08-15
00 UTC and is identical to the layout of every FH00-15 file pinned in data/MANIFEST.yaml. A fetcher plans
from it, and `template_mismatches` compares it with each file's own sections, so a change of order or size
stops the run instead of being assumed away.

Collection is held. RISH's robots.txt disallows /arch (re-read 2026-10-29), and its pages address
education and research use without a licence text. Standing order SO-1
(docs/charter/standing_orders.md) does not cover a path robots.txt disallows. `SOURCE["collection"]`
says so, and `require_collection_allowed` refuses before any request is built.
"""

import datetime as dt
import json
import pathlib
import re

import pyarrow as pa

from dt.ingest import grib2_sections as g2

SOURCE = {
    "source_id": "jma_msm_gpv_rish",
    "publisher": "Japan Meteorological Agency, via Kyoto University RISH",
    "official_url": "http://database.rish.kyoto-u.ac.jp/arch/jmadata/gpv-original.html",
    "file_pattern": "Z__C_RJTD_{initial:%Y%m%d%H%M%S}_MSM_GPV_Rjp_Lsurf_FH{first:02d}-{last:02d}_grib2.bin",
    "collection": {
        "status": "held: robots.txt disallows /arch (re-read 2026-10-29); SO-1 does not cover a disallowed path",
        "basis": "lead assistant, 2026-10-24 and 2026-10-29: no scripted download from /arch; "
        "docs/charter/standing_orders.md SO-1 obeys robots.txt",
    },
    # How the held files came to be, stated as it was (the lead assistant's ruling, 2026-10-29). Kept for
    # internal research; nothing further is fetched from that path.
    "held_files": "data/msm/frames_grib/ and data/msm/grib/: fetched by script (build_weather_timelapse.py, now in git history only, "
    "dt/ingest/etl_msm_gpv.py) from RISH /arch, which robots.txt disallows, before SO-1; pinned in "
    "data/MANIFEST.yaml. The 2024-08-15 00 UTC sample was downloaded once by the lead assistant on "
    "the project lead's direct instruction (2026-10-29 13:14 JST) and is kept outside data/.",
}

# GRIB2 code table 4.2, discipline 0 (meteorological products): (parameterCategory, parameterNumber).
# The six surface variables of the dossier's minimum design. DSWRF and precipitation are means or totals
# over the hour before (template 4.8), so their first value has lead hour 1.
WANTED = {
    (0, 0): "TMP",  # temperature, K
    (1, 1): "RH",  # relative humidity, %
    (2, 2): "UGRD",  # u-component of wind, m/s
    (2, 3): "VGRD",  # v-component of wind, m/s
    (6, 1): "TCDC",  # total cloud cover, %
    (4, 7): "DSWRF",  # downward short-wave radiation flux, W/m2
}

# The delivery delay the distributor publishes, per file segment. JMBSC's MSM page (dated 2022-06-16,
# https://www.jmbsc.or.jp/jp/online/file/f-online10200.html, read 2026-10-24) gives one delivery time for
# the product, "initial time + 2 h 30 min" (for a 00 UTC run, delivered by about 11:30 JST), for the
# 39-hour and the 78-hour runs alike, and names no segment. Every segment the archive holds is therefore
# given that time. A segment not listed here is refused rather than given a guess. A publisher's
# statement, quoted, not a value fitted here; a row that uses it says so in `available_basis`. The
# archive's own file time can only push availability later (`available_at`).
STATED_DELIVERY = dt.timedelta(hours=2, minutes=30)
DELIVERY = {seg: STATED_DELIVERY for seg in ("FH00-15", "FH16-33", "FH34-39", "FH40-51", "FH52-78")}
HOURS = 1  # GRIB2 code table 4.4: unit of the forecast time

AS_ISSUED = pa.schema(
    [
        pa.field("initial_time_utc", pa.timestamp("s", tz="UTC"), nullable=False),
        pa.field("lead_hours", pa.int16(), nullable=False),  # to the valid time (an interval's end)
        pa.field("interval_hours", pa.int16(), nullable=False),  # 0 for an instantaneous value
        pa.field("valid_time_utc", pa.timestamp("s", tz="UTC"), nullable=False),
        pa.field("available_at_utc", pa.timestamp("s", tz="UTC"), nullable=False),
        pa.field("available_basis", pa.string(), nullable=False),
        pa.field("variable", pa.string(), nullable=False),
        pa.field("cell_id", pa.int32(), nullable=False),  # row-major index on the file's own grid
        pa.field("value", pa.float32(), nullable=True),
        pa.field("source_file", pa.string(), nullable=False),
        pa.field("field_sha256", pa.string(), nullable=False),  # of the rebuilt one-field message
        pa.field("retrieved_at_utc", pa.timestamp("s", tz="UTC"), nullable=False),
    ]
)
AVAILABLE_BASES = ("archive_mtime", "publisher_stated_delivery")


class Refused(RuntimeError):
    pass


def require_collection_allowed(source=SOURCE):
    status = (source.get("collection") or {}).get("status")
    if status != "allowed":
        raise Refused(f"{source.get('source_id')}: collection is {status!r}; no request is built")
    return source["collection"]


# ---- times -----------------------------------------------------------------------------------
def available_at(initial_time, segment, archive_mtime=None):
    """(available at, basis): the later of the distributor's stated delivery for the file's `segment`
    ("FH00-15" and so on) and the archive's recorded file time (the Validator's rule on Zetrach-Solution/power-grid-dt-history#873, 2026-10-24).
    An earlier time would let a backtest read a forecast before it was delivered, the leaking direction,
    so a file time before the stated delivery never moves availability earlier. The basis is
    `archive_mtime` only when the file time was the later one."""
    if initial_time.tzinfo is None:
        raise ValueError("initial_time must carry a time zone")
    if segment not in DELIVERY:
        raise Refused(f"segment {segment!r} has no delivery time the publisher states; not guessed")
    floor = initial_time + DELIVERY[segment]
    if archive_mtime is not None:
        if archive_mtime.tzinfo is None:
            raise ValueError("archive_mtime must carry a time zone")
        if archive_mtime < initial_time:
            raise ValueError(
                f"archive mtime {archive_mtime} is before the initial time {initial_time}"
            )
        if archive_mtime > floor:
            return archive_mtime, "archive_mtime"
    return floor, "publisher_stated_delivery"


def valid_time(initial_time, lead_hours):
    return initial_time + dt.timedelta(hours=int(lead_hours))


# ---- which bytes -----------------------------------------------------------------------------
def plan(layout, wanted=WANTED, lead_hours=None):
    """The fields to fetch and the spans that hold them.

    Returns {"header": (start, end), "fields": [{"variable", "category", "number", "lead_hours",
    "interval_hours", "start", "end", "grid"}], "spans": merged half-open (start, end) covering the header,
    every wanted field and the grid section each relies on}. `lead_hours` is the hours to the valid time
    (an interval's end); when given as an argument, only those are kept. Refused: a unit of time other
    than hours, an interval end that disagrees with the reference time, and a wanted variable that
    appears twice at one lead time."""
    picked, seen = [], set()
    for f in layout["fields"]:
        var = wanted.get((f["category"], f["number"]))
        if var is None:
            continue
        lead, interval = _lead_and_interval(layout, f)
        if lead_hours is not None and lead not in lead_hours:
            continue
        key = (var, lead)
        if key in seen:
            raise Refused(f"{var} at lead hour {lead} appears twice in the file")
        seen.add(key)
        picked.append(
            {
                "variable": var,
                "category": f["category"],
                "number": f["number"],
                "lead_hours": lead,
                "interval_hours": interval,
                "start": f["start"],
                "end": f["end"],
                "grid": tuple(f["grid"]),
            }
        )
    spans = [tuple(layout["header"])] + [(p["start"], p["end"]) for p in picked]
    spans += [(gs, gs + gl) for gs, gl in {p["grid"] for p in picked}]
    return {"header": tuple(layout["header"]), "fields": picked, "spans": merge(spans)}


def _lead_and_interval(layout, f):
    """(lead hours to the valid time, interval hours) of one field of `layout`, or Refused."""
    if f["time_unit"] != HOURS or f["interval_unit"] != HOURS:
        raise Refused(
            f"field {f['index']}: time unit {f['time_unit']}/{f['interval_unit']}, not hours"
        )
    lead = f["forecast_time"] + f["interval_length"]
    if f["interval_end"] is not None:
        if layout.get("reference_significance") != 1:
            raise Refused(f"field {f['index']}: reference time is not the start of the forecast")
        ref = dt.datetime(*layout["reference_time"])
        end = dt.datetime(*f["interval_end"])
        if end != ref + dt.timedelta(hours=lead):
            raise Refused(
                f"field {f['index']}: interval ends {end}, but the reference time {ref} plus "
                f"{f['forecast_time']} + {f['interval_length']} h is {ref + dt.timedelta(hours=lead)}"
            )
    return lead, f["interval_length"]


def merge(spans):
    """Half-open spans sorted and merged where they overlap or touch."""
    out = []
    for s, e in sorted(spans):
        if s >= e:
            raise ValueError(f"empty or inverted span ({s}, {e})")
        if out and s <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], e))
        else:
            out.append((s, e))
    return out


# ---- the layout template ---------------------------------------------------------------------
# Per field: the byte spans and the product keys that do not depend on the file's date. The reference time
# and an interval's end are dated, so they stay out; `plan` checks them against each file's own section 1.
TEMPLATE_KEYS = (
    "start",
    "end",
    "grid",
    "sec4",
    "template",
    "category",
    "number",
    "time_unit",
    "forecast_time",
    "interval_unit",
    "interval_length",
    "statistic",
)
TEMPLATES = {"FH00-15": pathlib.Path(__file__).with_name("msm_lsurf_fh00_15_layout.json")}


def template_of(layout):
    """The date-free part of a `grib2_sections.layout`: its length, discipline, header and fields."""
    return {
        "total_length": layout["total_length"],
        "discipline": layout["discipline"],
        "header": list(layout["header"]),
        "fields": [
            {k: list(f[k]) if isinstance(f[k], tuple) else f[k] for k in TEMPLATE_KEYS}
            for f in layout["fields"]
        ],
    }


def load_template(segment):
    """The recorded template of one file segment (`TEMPLATES`), or Refused for a segment without one."""
    path = TEMPLATES.get(segment)
    if path is None:
        raise Refused(f"no layout template for segment {segment!r}")
    return json.loads(path.read_text(encoding="utf-8"))


def template_mismatches(layout, template):
    """Every way `layout` differs from `template`, as text; [] when it matches. A template is a hypothesis
    about the next file, and each file's own sections must confirm it."""
    got = template_of(layout)
    out = [
        f"{k}: {got[k]} in the file, {template[k]} in the template"
        for k in ("total_length", "discipline", "header")
        if got[k] != template[k]
    ]
    if len(got["fields"]) != len(template["fields"]):
        out.append(
            f"{len(got['fields'])} fields in the file, {len(template['fields'])} in the template"
        )
    out += [
        f"field {i}: {a} in the file, {b} in the template"
        for i, (a, b) in enumerate(zip(got["fields"], template["fields"], strict=False))
        if a != b
    ]
    return out


def range_header(spans):
    """The Range header value for half-open spans (HTTP ranges are inclusive)."""
    if not spans:
        raise ValueError("no spans")
    return "bytes=" + ",".join(f"{s}-{e - 1}" for s, e in merge(spans))


# ---- what comes back -------------------------------------------------------------------------
_CONTENT_RANGE = re.compile(r"^\s*bytes\s+(\d+)-(\d+)/(\d+|\*)\s*$", re.I)


def _content_range(value):
    m = _CONTENT_RANGE.match(value or "")
    if not m:
        raise Refused(f"unreadable Content-Range {value!r}")
    first, last = int(m.group(1)), int(m.group(2))
    total = None if m.group(3) == "*" else int(m.group(3))
    if last < first or (total is not None and last >= total):
        raise Refused(f"Content-Range {value!r} is not a range inside the file")
    return first, last + 1, total


def parse_byteranges(status, content_type, content_range, body):
    """{start: bytes} from a 206 reply: one part (Content-Range on the reply) or multipart/byteranges.
    Each part's length must equal its declared range. Anything else, a 200 included (the server ignored
    the range and sent the whole file), is refused."""
    if status != 206:
        raise Refused(f"HTTP {status}: a byte-range request must be answered with 206")
    ctype = content_type or ""
    if not ctype.lower().startswith("multipart/byteranges"):
        start, end, _ = _content_range(content_range)
        if len(body) != end - start:
            raise Refused(f"part {start}-{end - 1}: {len(body)} bytes, expected {end - start}")
        return {start: body}
    m = re.search(r'boundary="?([^";]+)"?', ctype, re.I)
    if not m:
        raise Refused("multipart/byteranges without a boundary")
    delim = b"--" + m.group(1).encode("ascii")
    parts, pos = {}, body.find(delim)
    if pos < 0:
        raise Refused("multipart body holds no boundary")
    while True:
        pos += len(delim)
        if body[pos : pos + 2] == b"--":
            break  # the closing delimiter
        head_end = body.find(b"\r\n\r\n", pos)
        if head_end < 0:
            raise Refused("multipart part without a header end")
        headers = {}
        for line in body[pos:head_end].split(b"\r\n"):
            if b":" in line:
                k, v = line.split(b":", 1)
                headers[k.strip().lower().decode("ascii", "replace")] = v.strip().decode(
                    "ascii", "replace"
                )
        start, end, _ = _content_range(headers.get("content-range"))
        data = body[head_end + 4 : head_end + 4 + (end - start)]
        if (
            len(data) != end - start
            or body[head_end + 4 + (end - start) : head_end + 6 + (end - start)] != b"\r\n"
        ):
            raise Refused(f"part {start}-{end - 1} is truncated or not followed by its boundary")
        if start in parts:
            raise Refused(f"part {start} sent twice")
        parts[start] = data
        pos = body.find(delim, head_end + 4 + (end - start))
        if pos < 0:
            raise Refused("multipart body ends without its closing boundary")
    return parts


def take(parts, start, end):
    """Bytes [start, end) from parsed parts; one part must hold the whole span."""
    for s, data in parts.items():
        if s <= start and end <= s + len(data):
            return data[start - s : end - s]
    raise Refused(f"no part holds bytes {start}-{end - 1}")


def field_message(parts, planned, header_span):
    """One planned field rebuilt as a complete one-field GRIB2 message, refused unless its own section 4
    names the parameter, lead hour and interval it was planned for (the plan's own parameter keys, not
    a module table)."""
    header = take(parts, *header_span)
    gs, gl = planned["grid"]
    grid = take(parts, gs, gs + gl)
    field = take(parts, planned["start"], planned["end"])
    msg = g2.single_field(header, grid, field)
    lay = g2.layout(msg)
    (f,) = lay["fields"]
    got = (f["category"], f["number"]) + _lead_and_interval(lay, f)
    want = (
        planned["category"],
        planned["number"],
        planned["lead_hours"],
        planned["interval_hours"],
    )
    if got != want:
        raise Refused(
            f"bytes {planned['start']}-{planned['end'] - 1} hold (category, number, lead, interval) "
            f"{got}, planned {want}"
        )
    return msg
