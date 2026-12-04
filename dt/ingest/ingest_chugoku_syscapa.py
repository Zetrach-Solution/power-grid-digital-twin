#!/usr/bin/env python3
"""Load the authoritative distribution-substation capacity from Chugoku Electric Power Transmission &
Distribution's available-capacity list CSVs (sys_capa_local*_tr).
1. public_data.chugoku_syscapa: every winding, one row per substation number (number, name, primary and secondary
   kV, bank count, equipment capacity, operating capacity).
   Matched against the number at the end of a power-flow equipment name (e.g. "Amago substation_<prefecture letter>
   S3-1"), it settles which winding a published series is (secondary 6/6.6 kV = distribution demand, the ground
   truth; 66/22 kV = a transmission or intermediate winding, not demand).
2. Replace the CHUGOKU rows of public_data.haihen_capacity: the secondary 6/6.6 kV windings summed by substation name
   (n_banks = sum of banks, op_cap = sum of operating capacity). More authoritative than the KML (circuit counts
   only, no bank counts). The crosswalk is attached with build_capacity_crosswalk's norm.
Reconciliation rule: the denominator (CSV rows / substations) and the number loaded are reported. cp932; the header
is on the second row.
Usage: python ingest_chugoku_syscapa.py"""

import collections
import glob

import pandas as pd

from dt import db as _db
from dt.core.repo import repo_root as _repo_root
from dt.foundation.build_capacity_crosswalk import norm

ROOT = _repo_root()
FILES = sorted(glob.glob(str(ROOT / "data/chugoku/published/sys_capa_local*_tr_*.csv")))


def num(x):
    try:
        return float(str(x).replace(",", ""))
    except Exception:
        return None


def db(sql, inp=None):
    return _db.psql(
        ["-v", "ON_ERROR_STOP=1", "-c", sql], input=inp, strict=True, capture_output=True
    )


def q(sql):
    return [
        l.split("|")
        for l in _db.psql(["-tA", "-F", "|", "-c", sql], strict=True, capture_output=True)
        .stdout.decode("utf-8", "replace")
        .strip()
        .splitlines()
        if l.strip()
    ]


def main():
    rows = []
    nraw = 0
    for f in FILES:
        df = pd.read_csv(f, encoding="cp932", skiprows=1, dtype=str)
        df.columns = [str(c).strip() for c in df.columns]
        for _, r in df.iterrows():
            # cjk-ok-begin: data; the real column name holds a half-width space
            no = str(r.get("変電所 No", "")).strip()
            # cjk-ok-end
            nm = str(r.get("変電所名", "")).strip()  # cjk-ok: data
            if not no or no in ("nan", "変電所 No") or not nm or nm == "nan":  # cjk-ok: data
                continue
            nraw += 1
            rows.append(
                (
                    no,
                    nm,
                    # cjk-ok-begin: data
                    num(r.get("電圧(一次)（kV）")),
                    num(r.get("電圧(二次)（kV）")),
                    num(r.get("台数")),
                    num(r.get("設備容量(100%×台数)（MW）")),
                    num(r.get("運用容量値（MW）")),
                    # cjk-ok-end
                )
            )
    print(f"CSV denominator: {len(FILES)} files, valid rows={nraw}, rows loaded={len(rows)}")
    # 1. every winding
    db("""CREATE TABLE IF NOT EXISTS public_data.chugoku_syscapa(
        station_no text PRIMARY KEY, station_name text, v_pri_kv numeric, v_sec_kv numeric,
        n_banks int, equip_cap_mw numeric, op_cap_mw numeric);""")
    db("DELETE FROM public_data.chugoku_syscapa;")
    tsv = "\n".join(
        "\t".join(
            [no, nm]
            + [
                str(x) if x is not None else r"\N"
                for x in (vp, vs, int(nb) if nb else None, ec, oc)
            ]
        )
        for no, nm, vp, vs, nb, ec, oc in rows
    )
    r = db(
        "COPY public_data.chugoku_syscapa FROM STDIN WITH (FORMAT text, NULL '\\N')",
        inp=tsv.encode("cp932", errors="replace").decode("cp932").encode("utf-8"),
    )
    print("syscapa:", (r.stdout + r.stderr).decode("utf-8", "replace").strip().splitlines()[-1])
    # 2. sum by distribution substation (secondary 6/6.6 kV) -> replace the haihen_capacity CHUGOKU rows
    #    Stations of the same name exist in different prefectures, so the prefecture letter that starts the
    #    substation number separates them before the sum
    # cjk-ok-begin: data
    PREFC = {"鳥": "鳥取県", "島": "島根県", "岡": "岡山県", "広": "広島県", "山": "山口県"}
    # cjk-ok-end
    # (prefecture letter, name) -> [sum of banks, sum of equipment, sum of operating]
    agg = collections.defaultdict(lambda: [0, 0.0, 0.0])
    for no, nm, _vp, vs, nb, ec, oc in rows:
        if vs in (6.0, 6.6):
            a = agg[(no[:1] if no[:1] in PREFC else "", nm)]
            a[0] += int(nb or 0)
            a[1] += ec or 0
            a[2] += oc or 0
    # crosswalk (to the master haihen rows by prefecture + name). The master comes from the KML and holds duplicate
    #   nodes of one name (one per voltage layer), so an ambiguity is settled by the node that has an estimate
    #   (estimated_demand): the point is to attach capacity to the node the demand is estimated for.
    mp = collections.defaultdict(set)
    mn = collections.defaultdict(set)
    for sid, nm, pf in q(
        "SELECT station_id, station_name, coalesce(pref,'') FROM lab_data.substation_master "
        "WHERE utility='CHUGOKU' AND node_type='haihen' AND station_name IS NOT NULL"
    ):
        k = norm(nm)
        if k:
            mp[(pf, k)].add(sid)
            mn[k].add(sid)
    EST = {
        r[0]
        for r in q(
            "SELECT DISTINCT station_id FROM lab_data.estimated_demand WHERE utility='CHUGOKU'"
        )
    }

    def resolve(s):
        if not s:
            return None
        if len(s) == 1:
            return list(s)[0]
        e = s & EST
        # ambiguous: the node with an estimate, when it is unique
        return list(e)[0] if len(e) == 1 else None

    out = []
    matched = 0
    for (pc, nm), (nb, ec, oc) in agg.items():
        k = norm(nm)
        sid = resolve(mp.get((PREFC.get(pc, ""), k))) or resolve(mn.get(k))
        if sid:
            matched += 1
        out.append(
            (
                "CHUGOKU",
                pc,
                nm,
                "6.6",
                str(nb) if nb else r"\N",
                str(round(ec, 1)) if ec else r"\N",
                str(round(oc, 1)) if oc else r"\N",
                "energia_syscapa_csv",
                sid or r"\N",
            )
        )
    db("DELETE FROM public_data.haihen_capacity WHERE utility='CHUGOKU';")
    tsv2 = "\n".join("\t".join(x) for x in out)
    r = db(
        "COPY public_data.haihen_capacity(utility,station_no,station_name,voltage_sec,n_banks,"
        "equip_cap_mw,op_cap_mw,source,station_id) FROM STDIN WITH (FORMAT text, NULL '\\N')",
        inp=(tsv2 + "\n").encode("utf-8"),
    )
    print(
        f"haihen_capacity CHUGOKU: distribution substations (secondary 6/6.6 kV)={len(agg)} crosswalk={matched} "
        f"{(r.stdout + r.stderr).decode('utf-8', 'replace').strip().splitlines()[-1]}"
    )


if __name__ == "__main__":
    main()
