#!/usr/bin/env python3
"""TEPCO gold standard: load the forecast-flow list PDFs (the system-diagram mapping, data/system data/*_yosochoryu.pdf).
Meeting decision (2026-07): TEPCO's list of distribution substations and their operating capacity follow these PDFs, the
gold standard, not the matsuo_live KML (source catalogue row M1).

What is extracted:
  A) the distribution substation rows of the substation tables: station name, units, equipment capacity MW, operating
     capacity MW, forecast flow, available capacity, remarks
  B) every row of the transmission line tables: line name, kV, circuits, capacity, from -> to (directed; the text
     version of the topology, material for the D -> A completion)
Writes: public_data.tepco_yosochoryu_ss and public_data.tepco_yosochoryu_line (all rows deleted, then loaded again).
Check (the reconciliation rule): for each PDF, the number of distribution substation labels and the number of rows
parsed are always printed side by side."""

import glob
import pathlib
import re
import sys

_R = pathlib.Path(__file__).resolve()
while not (_R / "pyproject.toml").exists():
    if _R.parent == _R:  # at the filesystem root: fail, do not spin (IWA-66)
        raise RuntimeError("repository root (pyproject.toml) not found above " + __file__)
    _R = _R.parent
sys.path.insert(0, str(_R))
from dt import db as _db
from dt.core import pdf_read

SRC = glob.glob("data/system data/*_yosochoryu.pdf")

# The tables are read one row per line (dt.core.pdf_read.text_rows): a row is its header cells, then its values separated by spaces.
SS_HEAD = re.compile(
    r"^変(\S+?)\s*配電用変電所\s+(\d+)\s+(\S.*)$"  # cjk-ok: data
)  # substation row: area, No, then name and values
LINE_HEAD = re.compile(
    r"^(\S+?)\s+(\d+)kV\s+(\d+)\s+(\S.*)$"
)  # line row: area, kV, No, then name and values
UPSTREAM = re.compile(
    r"\S+\s+\d+kV\s+\S.*$"
)  # a substation row's last column: the upstream equipment, "<area> <kV>kV <No>[,...]"
ARROW = "→"


def num(s):
    s = s.replace(",", "").replace("，", "")
    try:
        return float(s)
    except ValueError:
        return None


def parse_rows(rows, pref):
    """Substation rows, line rows and the substation-row count of the text (the denominator printed beside the parsed count)."""
    ss = []
    for row in rows:
        m = SS_HEAD.match(row.strip())
        if not m:
            continue
        area, no, rest = m.group(1), int(m.group(2)), m.group(3)
        up = UPSTREAM.search(rest)
        remark = up.group(0).strip() if up else ""
        tok = (rest[: up.start()] if up else rest).split()
        # The name runs up to the first number, the number of transformers; then the capacity and the operating capacity.
        k = next((j for j in range(1, len(tok)) if num(tok[j]) is not None), None)
        if k is None or len(tok) < k + 3:
            continue
        units, equip, opcap = num(tok[k]), num(tok[k + 1]), num(tok[k + 2])
        if units is None or equip is None or opcap is None:
            continue
        # After the limiting factor, the first two numbers are the forecast flow and the free capacity.
        nums_after = [x for x in (num(v) for v in tok[k + 3 :]) if x is not None]
        yoso = nums_after[0] if nums_after else None
        aki = nums_after[1] if len(nums_after) > 1 else None
        ss.append((pref, area, no, " ".join(tok[:k]), int(units), equip, opcap, yoso, aki, remark))
    n_token = len(re.findall(r"配電用変電所\s+\d+\s+\S", "\n".join(rows)))  # cjk-ok: data
    ln_rows = []
    for row in rows:
        m = LINE_HEAD.match(row.strip())
        if not m or row.strip().startswith("変"):  # cjk-ok: data
            continue
        area, kv, no = m.group(1), int(m.group(2)), int(m.group(3))
        tok = m.group(4).split()
        # The name runs up to the voltage column, which repeats the row's kV; a row without it is not a line row (a remark's "500kV 52").
        k = next((j for j in range(1, len(tok)) if num(tok[j]) == kv), None)
        if k is None:
            continue
        lname, w = " ".join(tok[:k]), tok[k:]
        if "kV" in lname:
            continue
        # Flow direction: "A → B", "A→B" or "A →B"; a row without one (all "-") keeps NULL.
        frm = to = None
        jarrow = None
        for j, v in enumerate(w[:11]):
            if ARROW not in v:
                continue
            a, _, b = v.partition(ARROW)
            frm = a.strip() or (w[j - 1] if j >= 1 else None)
            to = b.strip() or (w[j + 1] if j + 1 < len(w) else None)
            jarrow = j
            break
        # The forecast flow (signed, so it carries the direction): the first number after `to`. NULL when the direction is missing.
        yoso = None
        if jarrow is not None:
            start = jarrow + (1 if w[jarrow].partition(ARROW)[2].strip() else 2)
            for v in w[start : start + 3]:
                x = num(v)
                if x is not None:
                    yoso = x
                    break
        nums = [num(v) for v in w[:6]]
        circ = nums[1] if len(nums) > 1 and nums[1] and nums[1] < 20 else None
        equip = next((x for x in nums[2:5] if x and x >= 20), None)
        opcap = None
        if equip is not None:
            k2 = nums.index(equip)
            opcap = next((x for x in nums[k2 + 1 : 6] if x is not None), None)
        ln_rows.append(
            (pref, area, kv, no, lname, int(circ) if circ else None, equip, opcap, frm, to, yoso)
        )
    return ss, ln_rows, n_token


def parse_pdf(path):
    pref = re.sub(r"_yosochoryu\.pdf$", "", str(path).replace("\\", "/").split("/")[-1])
    return parse_rows(pdf_read.text_rows(path), pref)


def main():
    all_ss, all_ln = [], []
    for f in sorted(SRC):
        ss, ln, tok = parse_pdf(f)
        all_ss += ss
        all_ln += ln
        print(
            f"{f.split('/')[-1]:32s} substation rows {len(ss):4d} / token {tok:4d}   line rows {len(ln):4d}"
        )
    print(f"total: substations {len(all_ss)}  lines {len(all_ln)}")
    ddl = """
    CREATE SCHEMA IF NOT EXISTS public_data;
    CREATE TABLE IF NOT EXISTS public_data.tepco_yosochoryu_ss(
      pref text, area text, no int, name text, units int,
      equip_mw numeric, opcap_mw numeric, yoso_mw numeric, aki_mw numeric,
      remark text, PRIMARY KEY(pref, no, name));
    DROP TABLE IF EXISTS public_data.tepco_yosochoryu_line;
    CREATE TABLE public_data.tepco_yosochoryu_line(
      pref text, area text, kv int, no int, name text, circuits int,
      equip_mw numeric, opcap_mw numeric, from_node text, to_node text,
      yoso_mw numeric,
      PRIMARY KEY(pref, kv, no, name));
    DELETE FROM public_data.tepco_yosochoryu_ss;
    DELETE FROM public_data.tepco_yosochoryu_line;
    """
    _db.psql(["-c", ddl], check=True, capture_output=True)

    def copy(table, rows, ncol):
        tsv = "\n".join("\t".join("" if v is None else str(v) for v in r) for r in rows)
        r = _db.psql(
            ["-c", f"COPY {table} FROM STDIN WITH (NULL '')"],
            input=(tsv + "\n").encode("utf-8"),
            capture_output=True,
        )
        if r.returncode:
            raise RuntimeError(r.stderr.decode("utf-8", "replace")[:500])

    # drop primary-key duplicates (a station listed again on several pages) before loading
    seen, ded = set(), []
    for r in all_ss:
        k = (r[0], r[2], r[3])
        if k in seen:
            continue
        seen.add(k)
        ded.append(r)
    seen, dl = set(), []
    for r in all_ln:
        k = (r[0], r[2], r[3], r[4])
        if k in seen:
            continue
        seen.add(k)
        dl.append(r)
    copy("public_data.tepco_yosochoryu_ss", ded, 10)
    copy("public_data.tepco_yosochoryu_line", dl, 11)
    print(
        f"loaded: ss {len(ded)} rows (duplicates removed -{len(all_ss) - len(ded)})  line {len(dl)} rows (-{len(all_ln) - len(dl)})"
    )


if __name__ == "__main__":
    main()
