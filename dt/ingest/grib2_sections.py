"""Walk the sections of a GRIB2 file, and rebuild one field as a stand-alone GRIB2 message.

JMA's MSM files on the RISH archive are one GRIB2 message with many repeated fields: section 0
(indicator) and section 1 (identification) once, then sections 3 to 7 repeated for every field,
then "7777". There is no index file. To fetch only the fields a backtest needs, the fetcher asks for
byte ranges, so it has to know where each field lies. This module:

  - `layout(buf)`: every field's byte span and the keys of its product definition (section 4):
    parameter category and number, product template, forecast time and its unit, and for a
    statistically processed field (template 4.8) the interval's length and end; plus the message's
    reference time (section 1);
  - `single_field(header, grid, field)`: sections 0 and 1, a grid section and one field's sections
    4 to 7, joined into a complete one-field message with the total length corrected, so ecCodes
    decodes it like any other message.

It reads only the octets the GRIB2 specification fixes (WMO Manual on Codes, FM 92 GRIB edition 2):
section 0 is 16 octets ending in a 64-bit total length; every other section starts with its 32-bit
length and its 8-bit number; section 4 octets 8-9 hold the template number, 10-11 the category and
number, 18 the unit of the forecast time and 19-22 the forecast time (templates 4.0 and 4.8 alike;
for 4.8 that is the start of the interval, see `product_keys`).
The values themselves are never decoded here; ecCodes does that.
"""

import struct

INDICATOR = b"GRIB"
END = b"7777"


class Grib2Error(ValueError):
    pass


def _section0(buf):
    if len(buf) < 16 or buf[:4] != INDICATOR:
        raise Grib2Error("not a GRIB message: section 0 does not start with 'GRIB'")
    if buf[7] != 2:
        raise Grib2Error(f"GRIB edition {buf[7]}, not 2")
    return buf[6], struct.unpack(">Q", buf[8:16])[0]  # discipline, total length


def _sections(buf, start):
    """Yield (number, offset, length) for every section from `start` up to the end section."""
    pos = start
    while True:
        if buf[pos : pos + 4] == END:
            return
        if pos + 5 > len(buf):
            raise Grib2Error(f"truncated at octet {pos}: no section header and no '7777'")
        length, number = struct.unpack(">IB", buf[pos : pos + 5])
        if length < 5 or pos + length > len(buf):
            raise Grib2Error(
                f"section {number} at octet {pos} declares length {length}, beyond the data"
            )
        yield number, pos, length
        pos += length


def product_keys(sec4):
    """The keys of a section 4 that identify a field: template, category, number, time unit, forecast time,
    and the statistical interval.

    Template 4.0 is an instantaneous value at the forecast time: interval length 0. Template 4.8 is a
    value processed over a time interval (MSM's radiation and precipitation: a mean or a total over the
    hour before). There the forecast time is the START of the interval (octets 19-22); octets 35-41 hold
    the end of the overall interval, 42 the number of time ranges, 47 the statistical process, 49 the
    unit and 50-53 the length of the range. Only one time range is read; more are refused."""
    if len(sec4) < 22 or sec4[4] != 4:
        raise Grib2Error("not a section 4")
    template = struct.unpack(">H", sec4[7:9])[0]
    keys = {
        "template": template,
        "category": sec4[9],
        "number": sec4[10],
        "time_unit": sec4[17],
        "forecast_time": struct.unpack(">I", sec4[18:22])[0],
        "interval_unit": sec4[17],
        "interval_length": 0,
        "statistic": None,
        "interval_end": None,
    }
    if template == 8:
        if len(sec4) < 58:
            raise Grib2Error(f"template 4.8 section 4 of {len(sec4)} octets is too short")
        if sec4[41] != 1:
            raise Grib2Error(f"template 4.8 with {sec4[41]} time ranges; only one is read")
        keys.update(
            statistic=sec4[46],
            interval_unit=sec4[48],
            interval_length=struct.unpack(">I", sec4[49:53])[0],
            interval_end=(struct.unpack(">H", sec4[34:36])[0],) + tuple(sec4[36:41]),
        )
    elif template != 0:
        raise Grib2Error(f"product definition template 4.{template} is not read (only 4.0 and 4.8)")
    return keys


def reference_time(sec1):
    """(significance, (year, month, day, hour, minute, second)) of a section 1: octet 12 and octets 13-19."""
    if len(sec1) < 21 or sec1[4] != 1:
        raise Grib2Error("not a section 1")
    return sec1[11], (struct.unpack(">H", sec1[12:14])[0],) + tuple(sec1[14:19])


def layout(buf):
    """{'discipline', 'total_length', 'header': (0, end of section 1), 'fields': [...]}.

    Each field: {'index', 'grid': (offset, length) of the section 3 in force, 'start', 'end' (the
    field's own sections 3 or 4 through 7, half-open), 'sec4': (offset, length), plus its product
    keys}. A field that repeats its section 3 starts there; one that relies on an earlier grid starts
    at its section 4."""
    discipline, total = _section0(buf)
    if total != len(buf):
        raise Grib2Error(f"section 0 declares {total} octets, the data holds {len(buf)}")
    secs = list(_sections(buf, 16))
    if not secs or secs[0][0] != 1:
        raise Grib2Error("section 1 does not follow section 0")
    header_end = secs[0][1] + secs[0][2]
    significance, ref = reference_time(buf[secs[0][1] : header_end])
    fields, grid, start, sec4 = [], None, None, None
    for number, off, length in secs[1:]:
        if number == 2:
            continue  # local use: not needed to decode, never fetched
        if number == 3:
            grid, start = (off, length), off
        elif number == 4:
            if grid is None:
                raise Grib2Error(f"section 4 at octet {off} has no grid section before it")
            if start is None:
                start = off
            sec4 = (off, length)
        elif number == 7:
            if sec4 is None:
                raise Grib2Error(f"section 7 at octet {off} has no section 4 before it")
            f = {
                "index": len(fields),
                "grid": grid,
                "start": start,
                "end": off + length,
                "sec4": sec4,
            }
            f.update(product_keys(buf[sec4[0] : sec4[0] + sec4[1]]))
            fields.append(f)
            start, sec4 = None, None
        elif number not in (5, 6):
            raise Grib2Error(f"unexpected section {number} at octet {off}")
    if buf[-4:] != END:
        raise Grib2Error("the message does not end in '7777'")
    return {
        "discipline": discipline,
        "total_length": total,
        "header": (0, header_end),
        "fields": fields,
        "reference_time": ref,
        "reference_significance": significance,
    }


def single_field(header, grid, field):
    """A complete one-field GRIB2 message from section 0+1 bytes, a section 3 and one field's bytes.

    `field` is the field's sections, either 3 to 7 (then `grid` may be None) or 4 to 7."""
    _section0(header)
    if grid is not None and field[4:5] == b"\x03":
        grid = None  # the field carries its own grid section
    body = header[16:] + (grid or b"") + field + END
    if field[4] not in (3, 4):
        raise Grib2Error("a field must start at its section 3 or 4")
    return header[:8] + struct.pack(">Q", 16 + len(body)) + body


def multi_field(header, blocks):
    """Join sections 0+1 and several fields' sections 3 to 7 into one multi-field message, the way JMA
    publishes them (used to build test fixtures; the fetcher never writes such a file)."""
    _section0(header)
    body = header[16:] + b"".join(blocks) + END
    return header[:8] + struct.pack(">Q", 16 + len(body)) + body


def split_message(msg):
    """(sections 0+1, [each field's sections 3..7]) of a one-field message written by ecCodes."""
    lay = layout(msg)
    h0, h1 = lay["header"]
    (f,) = lay["fields"]
    return msg[h0:h1], msg[f["start"] : f["end"]]
