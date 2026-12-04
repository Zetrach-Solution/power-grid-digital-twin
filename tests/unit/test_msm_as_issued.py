"""dt/ingest/grib2_sections.py and dt/ingest/msm_as_issued.py on synthetic GRIB2 built here with ecCodes'
own sample: a 4 x 3 grid, made-up values, no real forecast. The layout template is also checked against the
real MSM files data/MANIFEST.yaml pins, where they are on disk. No network, no database."""
import datetime as dt
import hashlib
import json
import os
import pathlib
import sys

import numpy as np
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
eccodes = pytest.importorskip("eccodes")
from dt.ingest import grib2_sections as g2  # noqa: E402
from dt.ingest import msm_as_issued as mai  # noqa: E402

UTC = dt.UTC
INIT = dt.datetime(2024, 8, 15, 0, tzinfo=UTC)


def _one(cat, num, ft, values, unit=1, interval=None):
    """One field. With `interval`, a template 4.8 mean over [ft, ft + interval] hours, as MSM writes DSWRF."""
    h = eccodes.codes_grib_new_from_samples("GRIB2")
    try:
        for k, v in (("gridType", "regular_ll"), ("Ni", 4), ("Nj", 3),
                     ("latitudeOfFirstGridPointInDegrees", 36.0), ("longitudeOfFirstGridPointInDegrees", 139.0),
                     ("latitudeOfLastGridPointInDegrees", 35.9), ("longitudeOfLastGridPointInDegrees", 139.1875),
                     ("iDirectionIncrementInDegrees", 0.0625), ("jDirectionIncrementInDegrees", 0.05),
                     ("dataDate", 20240815), ("dataTime", 0),
                     ("discipline", 0), ("parameterCategory", cat), ("parameterNumber", num),
                     ("indicatorOfUnitOfTimeRange", unit), ("forecastTime", ft)):
            eccodes.codes_set(h, k, v)
        if interval is not None:
            eccodes.codes_set(h, "productDefinitionTemplateNumber", 8)
            eccodes.codes_set(h, "typeOfStatisticalProcessing", 0)              # average
            eccodes.codes_set(h, "indicatorOfUnitOfTimeRange", unit)
            eccodes.codes_set_string(h, "stepRange", f"{ft}-{ft + interval}")
        eccodes.codes_set_values(h, np.asarray(values, dtype=float))
        return eccodes.codes_get_message(h)
    finally:
        eccodes.codes_release(h)


def _values(cat, num, ft):
    return np.arange(12, dtype=float) + 100 * cat + 10 * num + ft


# A JMA-shaped file: sections 0 and 1 once, then fields. The first field carries its grid section and the
# later ones rely on it (sections 4 to 7 only), as a multi-field message may.
# (category, number, forecastTime, interval). (3, 1) is not wanted; DSWRF (4, 7) is a template 4.8 mean over
# the hour 0-1, so its forecastTime is 0 and its lead hour 1.
SPECS = [(0, 0, 0, None), (3, 1, 0, None), (0, 0, 1, None), (1, 1, 1, None), (4, 7, 0, 1), (2, 2, 1, None)]


def _file(specs=SPECS, own_grid_every_field=False):
    header, blocks = None, []
    for i, spec in enumerate(specs):
        c, n, ft, iv = (tuple(spec) + (None,))[:4]
        m = _one(c, n, ft, _values(c, n, ft), interval=iv)
        h, block = g2.split_message(m)
        header = header or h
        if i and not own_grid_every_field:
            lay = g2.layout(m)["fields"][0]
            block = m[lay["sec4"][0]:lay["end"]]
        blocks.append(block)
    return g2.multi_field(header, blocks)


def _decode(msg):
    h = eccodes.codes_new_from_message(msg)
    try:
        return (eccodes.codes_get(h, "parameterCategory"), eccodes.codes_get(h, "parameterNumber"),
                eccodes.codes_get(h, "forecastTime"), eccodes.codes_get_values(h), eccodes.codes_get(h, "endStep"))
    finally:
        eccodes.codes_release(h)


def _multipart(buf, spans, boundary="THIS_STRING_SEPARATES"):
    out = b""
    for s, e in spans:
        out += (f"--{boundary}\r\nContent-Type: application/octet-stream\r\n"
                f"Content-Range: bytes {s}-{e - 1}/{len(buf)}\r\n\r\n").encode() + buf[s:e] + b"\r\n"
    return f"multipart/byteranges; boundary={boundary}", out + f"--{boundary}--\r\n".encode()


# ---- grib2_sections ---------------------------------------------------------------------------
def test_the_layout_finds_every_field_its_keys_and_the_grid_it_relies_on():
    buf = _file()
    lay = g2.layout(buf)
    assert [(f["category"], f["number"], f["forecast_time"], f["interval_length"] or None) for f in lay["fields"]] == SPECS
    assert lay["reference_time"] == (2024, 8, 15, 0, 0, 0) and lay["reference_significance"] == 1
    first = lay["fields"][0]
    assert first["start"] == first["grid"][0]                       # the first field starts at its own grid
    assert all(f["grid"] == first["grid"] and f["start"] == f["sec4"][0] for f in lay["fields"][1:])
    assert lay["total_length"] == len(buf) and lay["header"][0] == 0


def test_every_field_rebuilds_to_a_message_ecCodes_decodes_to_the_same_values():
    buf = _file()
    lay = g2.layout(buf)
    header = buf[slice(*lay["header"])]
    for f in lay["fields"]:
        gs, gl = f["grid"]
        msg = g2.single_field(header, buf[gs:gs + gl], buf[f["start"]:f["end"]])
        c, n, ft, vals, _ = _decode(msg)
        assert (c, n, ft) == (f["category"], f["number"], f["forecast_time"])
        assert np.allclose(vals, _values(c, n, ft), atol=0.01)


def test_a_damaged_message_is_refused_not_guessed():
    buf = _file()
    with pytest.raises(g2.Grib2Error, match="not a GRIB"):
        g2.layout(b"GRIX" + buf[4:])
    with pytest.raises(g2.Grib2Error, match="declares"):
        g2.layout(buf[:-10] + b"7777")                              # total length no longer matches
    cut = buf[:len(buf) - 4 - 30]
    cut = cut[:8] + (len(cut)).to_bytes(8, "big") + cut[16:]
    with pytest.raises(g2.Grib2Error):
        g2.layout(cut)                                               # a section runs past the data
    lay = g2.layout(buf)
    with pytest.raises(g2.Grib2Error, match="section 3 or 4"):
        g2.single_field(buf[slice(*lay["header"])], None, b"\x00\x00\x00\x09\x05" + b"\x00" * 4)


# ---- the fetch plan ---------------------------------------------------------------------------
def test_the_plan_keeps_the_wanted_variables_and_their_grid_and_merges_touching_spans():
    buf = _file()
    lay = g2.layout(buf)
    p = mai.plan(lay)
    assert [(f["variable"], f["lead_hours"]) for f in p["fields"]] == [
        ("TMP", 0), ("TMP", 1), ("RH", 1), ("DSWRF", 1), ("UGRD", 1)]
    covered = lambda s, e: any(a <= s and e <= b for a, b in p["spans"])
    assert covered(*p["header"]) and all(covered(f["start"], f["end"]) for f in p["fields"])
    assert all(covered(f["grid"][0], f["grid"][0] + f["grid"][1]) for f in p["fields"])
    skipped = lay["fields"][1]                                       # (3, 1): not wanted
    assert not covered(skipped["start"], skipped["end"])
    assert len(p["spans"]) == 2                                      # header+field 0, then fields 2..5
    assert [f["lead_hours"] for f in mai.plan(lay, lead_hours={0})["fields"]] == [0]


def test_a_grid_carried_by_an_unwanted_field_is_still_fetched_and_the_field_rebuilds():
    buf = _file([(3, 1, 0), (0, 0, 0), (4, 7, 0, 1)])               # the grid sits in front of the unwanted field
    lay = g2.layout(buf)
    p = mai.plan(lay)
    gs, gl = lay["fields"][0]["grid"]
    unwanted_rest = (gs + gl, lay["fields"][0]["end"])                # its sections 4 to 7
    assert any(a <= gs and gs + gl <= b for a, b in p["spans"])
    assert not any(a <= unwanted_rest[0] and unwanted_rest[1] <= b for a, b in p["spans"])
    ctype, body = _multipart(buf, p["spans"])
    parts = mai.parse_byteranges(206, ctype, None, body)
    for f in p["fields"]:
        c, n, ft, vals, _ = _decode(mai.field_message(parts, f, p["header"]))
        assert np.allclose(vals, _values(c, n, ft), atol=0.01)


def test_a_mean_over_the_hour_before_is_labelled_by_the_end_of_its_interval():
    # MSM's DSWRF is template 4.8, a mean over the hour before: forecastTime 0 and stepRange 0-1 describe the
    # hour ending at initial + 1 h. Labelling it by forecastTime would put radiation an hour early.
    lay = g2.layout(_file([(4, 7, 0, 1), (4, 7, 1, 1), (0, 0, 1, None)]))
    f0 = lay["fields"][0]
    assert (f0["template"], f0["forecast_time"], f0["interval_length"], f0["statistic"]) == (8, 0, 1, 0)
    assert f0["interval_end"] == (2024, 8, 15, 1, 0, 0)
    p = mai.plan(lay)
    assert [(f["variable"], f["lead_hours"], f["interval_hours"]) for f in p["fields"]] == [
        ("DSWRF", 1, 1), ("DSWRF", 2, 1), ("TMP", 1, 0)]
    assert mai.valid_time(INIT, p["fields"][0]["lead_hours"]) == INIT + dt.timedelta(hours=1)
    assert [f["lead_hours"] for f in mai.plan(lay, lead_hours={1})["fields"]] == [1, 1]   # DSWRF 0-1 and TMP at 1


def test_an_interval_end_that_disagrees_with_the_reference_time_is_refused():
    buf = bytearray(_file([(4, 7, 0, 1)]))
    lay = g2.layout(bytes(buf))
    off = lay["fields"][0]["sec4"][0]
    buf[off + 38] = 5                                                # octet 39: the end's hour, 01 -> 05
    with pytest.raises(mai.Refused, match="interval ends"):
        mai.plan(g2.layout(bytes(buf)))
    buf[off + 38] = 1
    buf[off + 7:off + 9] = (1).to_bytes(2, "big")                    # template 4.1: not read
    with pytest.raises(g2.Grib2Error, match="4.1"):
        g2.layout(bytes(buf))


def test_the_field_check_uses_the_plans_own_parameter_keys():
    buf = _file()
    p = mai.plan(g2.layout(buf), wanted={(3, 1): "X"})                # a mapping other than the module's
    (f,) = p["fields"]
    c, n, ft, vals, _ = _decode(mai.field_message({0: buf}, f, p["header"]))
    assert (c, n) == (3, 1) and np.allclose(vals, _values(3, 1, 0), atol=0.01)


def test_a_field_in_other_time_units_or_a_repeated_field_is_refused():
    lay = g2.layout(_file())
    lay["fields"][0]["time_unit"] = 0                                # minutes
    with pytest.raises(mai.Refused, match="not hours"):
        mai.plan(lay)
    lay = g2.layout(_file(SPECS + [(0, 0, 1, None)]))
    with pytest.raises(mai.Refused, match="appears twice"):
        mai.plan(lay)


def test_range_header_is_inclusive_and_merged():
    assert mai.range_header([(10, 20), (0, 10), (30, 31)]) == "bytes=0-19,30-30"
    with pytest.raises(ValueError):
        mai.range_header([(5, 5)])


# ---- what comes back --------------------------------------------------------------------------
def test_a_multipart_reply_rebuilds_each_planned_field_and_checks_it():
    buf = _file()
    p = mai.plan(g2.layout(buf))
    ctype, body = _multipart(buf, p["spans"])
    parts = mai.parse_byteranges(206, ctype, None, body)
    assert sorted(parts) == [s for s, _ in p["spans"]]
    for f in p["fields"]:
        c, n, ft, vals, end = _decode(mai.field_message(parts, f, p["header"]))
        assert (mai.WANTED[(c, n)], end) == (f["variable"], f["lead_hours"])      # ecCodes' own end step
        assert np.allclose(vals, _values(c, n, ft), atol=0.01)


def test_a_planned_offset_that_holds_another_field_is_refused():
    buf = _file()
    p = mai.plan(g2.layout(buf))
    parts = {0: buf}
    wrong = dict(p["fields"][1], variable="RH", category=1, number=1)   # bytes of TMP at lead 1, planned as RH
    with pytest.raises(mai.Refused, match="planned"):
        mai.field_message(parts, wrong, p["header"])


def test_a_reply_that_is_not_the_asked_ranges_is_refused():
    buf = _file()
    with pytest.raises(mai.Refused, match="206"):
        mai.parse_byteranges(200, "application/octet-stream", None, buf)      # the server sent the whole file
    one = mai.parse_byteranges(206, "application/octet-stream", f"bytes 0-99/{len(buf)}", buf[:100])
    assert one == {0: buf[:100]}
    with pytest.raises(mai.Refused, match="expected 100"):
        mai.parse_byteranges(206, "application/octet-stream", f"bytes 0-99/{len(buf)}", buf[:99])
    ctype, body = _multipart(buf, [(0, 50), (100, 150)])
    with pytest.raises(mai.Refused):
        mai.parse_byteranges(206, ctype, None, body[:-40])                    # truncated
    with pytest.raises(mai.Refused, match="boundary"):
        mai.parse_byteranges(206, "multipart/byteranges", None, body)
    short = body.replace(buf[0:50] + b"\r\n", buf[0:45] + b"\r\n", 1)          # declares 0-49, carries 45 bytes
    with pytest.raises(mai.Refused, match="truncated"):
        mai.parse_byteranges(206, ctype, None, short)
    with pytest.raises(mai.Refused, match="no part holds"):
        mai.take(mai.parse_byteranges(206, ctype, None, body), 40, 60)


# ---- times, schema, collection ----------------------------------------------------------------
def test_available_at_is_never_earlier_than_the_stated_delivery_and_states_its_basis():
    floor = dt.datetime(2024, 8, 15, 2, 30, tzinfo=UTC)
    later = dt.datetime(2024, 8, 15, 3, 10, tzinfo=UTC)
    earlier = dt.datetime(2024, 8, 15, 2, 15, tzinfo=UTC)          # the RISH file time the scout saw for a 00 UTC run
    assert mai.available_at(INIT, "FH00-15", later) == (later, "archive_mtime")
    assert mai.available_at(INIT, "FH00-15", earlier) == (floor, "publisher_stated_delivery")   # never earlier
    assert mai.available_at(INIT, "FH00-15", floor) == (floor, "publisher_stated_delivery")
    assert mai.available_at(INIT, "FH52-78") == (floor, "publisher_stated_delivery")
    with pytest.raises(ValueError):
        mai.available_at(INIT, "FH00-15", dt.datetime(2024, 8, 14, 23, tzinfo=UTC))      # before the run existed
    with pytest.raises(ValueError):
        mai.available_at(INIT.replace(tzinfo=None), "FH00-15")
    with pytest.raises(mai.Refused, match="no delivery time"):
        mai.available_at(INIT, "FH00-99")                                          # a segment the page does not give
    assert mai.valid_time(INIT, 39) == dt.datetime(2024, 8, 16, 15, tzinfo=UTC)
    assert set(mai.AVAILABLE_BASES) == {"archive_mtime", "publisher_stated_delivery"}


def test_the_table_keeps_the_four_times_apart_and_every_row_its_lineage():
    names = mai.AS_ISSUED.names
    for col in ("initial_time_utc", "lead_hours", "interval_hours", "valid_time_utc", "available_at_utc", "available_basis",
                "source_file", "field_sha256", "retrieved_at_utc"):
        assert col in names and not mai.AS_ISSUED.field(col).nullable, col
    assert all(str(mai.AS_ISSUED.field(c).type) == "timestamp[s, tz=UTC]" for c in names if c.endswith("_utc"))


def test_collection_is_held_and_refused_before_any_request():
    with pytest.raises(mai.Refused, match="held"):
        mai.require_collection_allowed()
    assert "robots.txt" in mai.SOURCE["collection"]["status"]
    src = (ROOT / "dt" / "ingest" / "msm_as_issued.py").read_text(encoding="utf-8")
    assert "urllib" not in src and "requests" not in src and "http.client" not in src     # no network here


def test_the_fixture_is_deterministic():
    a, b = _file(), _file()
    assert hashlib.sha256(a).hexdigest() == hashlib.sha256(b).hexdigest()


# ---- the layout template ---------------------------------------------------------------------
def test_the_template_is_one_contiguous_message_with_every_wanted_field_once_per_hour():
    t = mai.load_template("FH00-15")
    fields = t["fields"]
    assert t["header"][0] == 0 and fields[0]["start"] == t["header"][1]
    assert all(a["end"] == b["start"] for a, b in zip(fields, fields[1:], strict=False))          # no gap, no overlap
    assert fields[-1]["end"] + len(g2.END) == t["total_length"] == t["derived_from"]["bytes"]
    assert {tuple(f["grid"]) for f in fields} == {tuple(fields[0]["grid"])}         # one grid, carried by field 0
    for (cat, num), var in mai.WANTED.items():
        leads = sorted(f["forecast_time"] + f["interval_length"] for f in fields
                       if (f["category"], f["number"]) == (cat, num))
        assert leads == list(range(1, 16) if var == "DSWRF" else range(0, 16)), var
    # the sizes are a property of the file, recorded, never configured: 4.0 and 4.8 fields differ in length
    assert {f["end"] - f["start"] for f in fields[1:] if f["template"] == 0} != \
           {f["end"] - f["start"] for f in fields if f["template"] == 8}


def test_a_layout_is_compared_with_its_template_field_by_field():
    lay = g2.layout(_file())
    t = mai.template_of(lay)
    assert mai.template_mismatches(lay, t) == []
    moved = json.loads(json.dumps(t))
    moved["fields"][2]["start"] += 1
    assert any(m.startswith("field 2:") for m in mai.template_mismatches(lay, moved))
    swapped = json.loads(json.dumps(t))
    swapped["fields"][0], swapped["fields"][1] = swapped["fields"][1], swapped["fields"][0]
    assert len(mai.template_mismatches(lay, swapped)) == 2
    shorter = dict(t, fields=t["fields"][:-1])
    assert any("fields in the file" in m for m in mai.template_mismatches(lay, shorter))
    with pytest.raises(mai.Refused, match="no layout template"):
        mai.load_template("FH99-99")


def _pinned_msm_files():
    """(path, size, sha256) of every FH00-15 file under data/msm/frames_grib that data/MANIFEST.yaml pins and that
    is on disk here (DT_DATA_DIR points at a checkout that holds the raw data)."""
    import yaml
    manifest = yaml.safe_load((ROOT / "data" / "MANIFEST.yaml").read_text(encoding="utf-8"))["files"]
    data = pathlib.Path(os.environ.get("DT_DATA_DIR") or ROOT / "data")
    pinned = sorted(k for k in manifest if k.startswith("msm/frames_grib/") and k.endswith("_FH00-15_grib2.bin"))
    assert pinned, "data/MANIFEST.yaml pins no MSM FH00-15 file: the check below would look at nothing"
    return [(data / k, *manifest[k]) for k in pinned if (data / k).exists()]


def test_the_template_matches_every_pinned_msm_file():
    held = _pinned_msm_files()
    if not held:
        pytest.skip("no pinned MSM file is on disk here; set DT_DATA_DIR to a checkout that holds data/msm")
    t = mai.load_template("FH00-15")
    for path, size, sha in held:
        buf = path.read_bytes()
        assert len(buf) == size and hashlib.sha256(buf).hexdigest() == sha, f"{path.name} differs from the manifest"
        assert mai.template_mismatches(g2.layout(buf), t) == [], path.name
