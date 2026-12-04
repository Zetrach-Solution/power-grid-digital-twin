"""The headroom export as CSV: one row per substation that shows a value on the map, for the kind asked (checklist item 6 of the ESI phase-4 demo).

The row carries what docs/product/copy/headroom.md asks of every export row: the value, the capacity and the register field it was read from, the estimate's build date, the
claim id, the caveat and the basis marker. A member file has no run id (decision 0033: a member is never shown one); an internal file adds it. There is no validation tier, no
engine layer, no reason code and no answer-key field in either, because the rows are built from the member-readable tables (schema pub) and these columns only.

This is a byte route: the middleware does not run member disclosure over a body that is not JSON, so what the file holds is decided here and in `PubStore.headroom_export`,
and tests/unit/test_api_export.py reads the header of both files against the hidden names.
"""

import csv
import io
from typing import Any

KINDS = ("reverse", "load")
LANGS = ("en", "ja")
MEMBER_COLUMNS = (
    "station_key",
    "station_name",
    "area",
    "kind",
    "reached90_mw",
    "capacity_mw",
    "capacity_field",
    "long_feeder_likely",
    "built",
    "as_of",
    "claim_id",
    "basis",
    "caveat",
)
INTERNAL_COLUMNS = MEMBER_COLUMNS + ("run_id",)
FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r")
NOTE_ROW = {
    False: "Download, file note, member",
    True: "Download, file note",
}  # the copy row for a member file, and the one for an internal file (which names the run)
BOM = chr(
    0xFEFF
)  # the file holds Japanese station names; a spreadsheet opens UTF-8 correctly only with it


def cell(value: object) -> str:
    """One CSV cell. None is empty, a boolean is true or false, and text that a spreadsheet would read as a formula is prefixed with an apostrophe."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return format(value, ".6g")
    text = str(value)
    return "'" + text if text.startswith(FORMULA_STARTS) else text


def file_note(template: str, built: str, as_of: str, run: str | None) -> str:
    """The copy row with its {built}, {date} and {run} filled. A placeholder the row uses and nobody supplied stops the export, so a file never says `{run}`."""
    out = template.replace("{built}", built).replace("{date}", as_of)
    if "{run}" in out:
        out = out.replace("{run}", run or "")
        if not run:
            raise ValueError("the file note names a run and none was given")
    if "{" in out and "}" in out:
        raise ValueError("the file note still holds a placeholder")
    return out


def render(found: dict[str, Any], internal: bool) -> bytes:
    """The file as bytes (UTF-8 with a byte order mark). `found` is PubStore.headroom_export's answer."""
    columns = INTERNAL_COLUMNS if internal else MEMBER_COLUMNS
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(columns)
    caveat = file_note(
        found["note"], found["built"], found["asOf"], found["runId"] if internal else None
    )
    for r in found["rows"]:
        values = [
            r["station_key"],
            r["name"],
            r["utility"],
            found["kind"],
            r["reached90"],
            r["capacity_mw"],
            r["capacity_source"],
            r["long_feeder_likely"],
            found["built"],
            r["as_of"].isoformat(),
            r["claim_id"],
            r["basis"],
            caveat,
        ]
        if internal:
            values.append(found["runId"])
        writer.writerow([cell(v) for v in values])
    return (BOM + out.getvalue()).encode("utf-8")
