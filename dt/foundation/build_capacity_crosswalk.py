#!/usr/bin/env python3
"""Give public_data.haihen_capacity its station_id (the crosswalk from capacity to the estimated distribution substations).
The third-party KML's names carry area-specific decoration: a prefecture prefix, a regional prefix, a leading district code
(05_) and a trailing code (_DW and the like). The name with these stripped is matched, uniquely, against
lab_data.substation_master (node_type='haihen').
★Matching discipline: an ambiguous name (several stations of the same name) gets no id (no wrong links). The match rate is
reported per area.
Result (2026-07), percent matched: Shikoku 99, Hokuriku 98, Chubu 88, Tohoku 80, Hokkaido (after this fix), Kyushu 65,
Kansai 21. TEPCO needs none: it has LT_true.
Usage: python build_capacity_crosswalk.py"""

import pathlib as _pl

_R = _pl.Path(__file__).resolve()
while not (_R / "pyproject.toml").exists():
    _R = _R.parent
import collections
import re

from dt import db as _db

# cjk-ok-begin: data   (prefecture names as they appear in the KML's prefixes)
PREF = (
    "北海道|青森|岩手|宮城|秋田|山形|福島|茨城|栃木|群馬|埼玉|千葉|東京|神奈川|新潟|富山|石川|"
    "福井|山梨|長野|岐阜|静岡|愛知|三重|滋賀|京都|大阪|兵庫|奈良|和歌山|鳥取|島根|岡山|広島|山口|"
    "徳島|香川|愛媛|高知|福岡|佐賀|長崎|熊本|大分|宮崎|鹿児島|沖縄"
)
# cjk-ok-end


def norm(s):
    s = str(s)
    s = re.sub(r"^[0-9]+_", "", s)  # leading district code 05_
    # cjk-ok-begin: data
    s = re.sub(
        r"^(" + PREF + r"|北|南|東|西|中部|関西|四国|中国|九州|北陸|東北)_",
        "",
        s,
    )  # prefecture or regional prefix
    # cjk-ok-end
    s = re.sub(r"[（(][0-9０-９]+[)）]", "", s)  # a bracketed serial number, such as (2)
    # cjk-ok-begin: data
    s = re.sub(r"[（(]変[)）]", "", s)  # the abbreviation for substation in brackets
    # cjk-ok-end
    # cjk-ok-begin: data
    s = re.sub(r"_[0-9A-Za-z陸北南東西中L]{1,6}$", "", s)  # trailing code such as _DW
    # cjk-ok-end
    s = re.sub(r"変電所|配電塔|開閉所|変電|水力|火力|号|　| |第|ノ|の", "", s)  # cjk-ok: data
    return s.strip()


def q(sql):
    return [
        l
        for l in _db.psql(["-tA", "-F", "|", "-c", sql], capture_output=True)
        .stdout.decode("utf-8", "replace")
        .splitlines()
        if l
    ]


def main():
    m = collections.defaultdict(set)  # (utility,norm)->{station_id}  to detect ambiguity
    for l in q(
        "SELECT utility,station_id,station_name FROM lab_data.substation_master "
        "WHERE node_type='haihen' AND station_name IS NOT NULL"
    ):
        u, sid, nm = l.split("|", 2)
        k = norm(nm)
        if k:
            m[(u, k)].add(sid)
    q("ALTER TABLE public_data.haihen_capacity ADD COLUMN IF NOT EXISTS station_id text;")
    # ★CHUGOKU is left out: its names are the KML's heavily decorated originals (66kV_<area>_<prefecture>_<core>_code),
    #   which the generic norm cannot match. ingest_chugoku_capacity.py sets its crosswalk on load (core_chugoku);
    #   touching it here would erase it.
    q("UPDATE public_data.haihen_capacity SET station_id=NULL WHERE utility<>'CHUGOKU';")
    # Kansai only: the master's names mix proper names and station-code names (a one-character prefecture letter followed
    #   by Latin letters). A KML name is <one-character prefecture prefix>_<proper name>_<station code>. Two passes:
    #   (1) match the proper name, (2) match the code (each still a unique match).
    KPREF = r"^[京神北和滋奈姫阪]_"  # cjk-ok: data
    EST = {
        (r[0], r[1])
        for r in [
            l.split("|")
            for l in _db.psql(
                [
                    "-tA",
                    "-F",
                    "|",
                    "-c",
                    "SELECT DISTINCT utility, station_id FROM lab_data.estimated_demand",
                ],
                capture_output=True,
            )
            .stdout.decode("utf-8", "replace")
            .splitlines()
            if "|" in l
        ]
    }  # nodes that have an estimate (to resolve ambiguity)
    kcode = {}  # Kansai master station-code name -> station_id (codes assumed unique; ambiguous ones left out)
    for (u, k), sids in m.items():
        if (
            u == "KANSAI"
            and re.fullmatch(r"[京神北和滋奈姫阪][A-Z]{1,4}[0-9]{0,3}", k)  # cjk-ok: data
            and len(sids) == 1
        ):
            kcode[k] = list(sids)[0]
    pairs = []
    stat = collections.Counter()
    for l in q(
        "SELECT id,utility,station_name FROM public_data.haihen_capacity WHERE utility<>'CHUGOKU'"
    ):
        hid, u, nm = l.split("|", 2)
        s = m.get((u, norm(nm)))
        if not s and u == "KANSAI":
            core = re.sub(KPREF, "", nm)
            core = re.sub(r"_[^_]+$", "", core)  # (1) the proper name (prefix and suffix stripped)
            s = m.get((u, norm(core)))
            if not s:
                # cjk-ok-begin: data
                mc = re.search(r"_([京神北和滋奈姫阪][A-Z0-9]{1,6})$", nm)  # (2) the station code
                # cjk-ok-end
                if mc and mc.group(1) in kcode:
                    s = {kcode[mc.group(1)]}
        if s and len(s) > 1:
            # ★Ambiguity resolved by principle: among duplicate master rows (e.g. Kansai's 268 pairs, loaded twice under one
            #   name) the row that has an estimate wins. Capacity belongs to the node the twin actually uses (a structural
            #   tie-break, with no leakage).
            s2 = {x for x in s if (u, x) in EST}
            if len(s2) == 1:
                s = s2
        if s and len(s) == 1:
            pairs.append((hid, list(s)[0]))
            stat[u + "_ok"] += 1
        elif s:
            stat[u + "_ambig"] += 1
        else:
            stat[u + "_none"] += 1
    q("DROP TABLE IF EXISTS public_data._xw; CREATE TABLE public_data._xw(id bigint, sid text);")
    _db.psql(
        ["-c", "COPY public_data._xw FROM STDIN"],
        input=("\n".join(f"{a}\t{b}" for a, b in pairs) + "\n").encode(),
        capture_output=True,
    )
    q(
        "UPDATE public_data.haihen_capacity h SET station_id=x.sid FROM public_data._xw x WHERE h.id=x.id;"
    )
    q("DROP TABLE public_data._xw;")
    for l in q(
        "SELECT utility||': '||count(station_id)||'/'||count(*)||' ('||round(100.0*count(station_id)/count(*))||'%)' "
        "FROM public_data.haihen_capacity GROUP BY utility ORDER BY utility"
    ):
        print(l)
    # ── One source for capacity (P0): fill missing master.opcap_mva from haihen_capacity (the third-party KML).
    #    Existing non-NULL values are kept (so each area's own source and its calibration stay intact). Full unification
    #    is P1 (it needs HC recalibrated).
    q("""UPDATE lab_data.substation_master m SET opcap_mva=h.cap
         FROM (SELECT utility,station_id,max(op_cap_mw) cap FROM public_data.haihen_capacity
               WHERE station_id IS NOT NULL AND op_cap_mw>0 GROUP BY 1,2) h
         WHERE m.utility=h.utility AND m.station_id=h.station_id
           AND (m.opcap_mva IS NULL OR m.opcap_mva<=0)""")
    for l in q(
        "SELECT 'after the opcap fill '||utility||': '||count(*) FILTER (WHERE opcap_mva>0)||'/'||count(*) "
        "FROM lab_data.substation_master WHERE node_type='haihen' GROUP BY utility ORDER BY utility"
    ):
        print(l)
    # Audit trail (P2): every rewrite of the database is logged in correction_log (traceability to government standard)
    q("""CREATE TABLE IF NOT EXISTS canonical.correction_log(
         id bigserial PRIMARY KEY, at timestamptz DEFAULT now(), actor text, target text, action text, reason text);""")
    # cjk-ok-begin: data   (the reason below is a value stored in canonical.correction_log; kept byte-identical)
    q("""INSERT INTO canonical.correction_log(actor,target,action,reason) VALUES
        ('build_capacity_crosswalk.py','haihen_capacity.station_id + master.opcap_mva',
         'crosswalk rebuild + opcap fill','松尾KML容量↔配変名寄せ再構築(欠損opcapの単源補完含む)')""")
    # cjk-ok-end


if __name__ == "__main__":
    main()
