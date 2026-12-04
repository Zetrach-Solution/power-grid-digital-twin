"""ingest_flow_measured_rest.scope_of(): the scope must not collide for distinct filenames.

equipment_id is scope + type + column position, so a scope that truncates the filename lets two
files share ids. The function is taken out of the loader's source text (the loader loads at import).
"""
import os
import pathlib
import re

SRC = (pathlib.Path(__file__).resolve().parents[2] / "dt" / "ingest" / "ingest_flow_measured_rest.py"
       ).read_text(encoding="utf-8")
_m = re.search(r"^def scope_of\(.*?(?=^\S)", SRC, re.DOTALL | re.MULTILINE)
assert _m, "could not find scope_of() in the rest loader"
_ns = {"re": re, "os": os}
exec(compile(_m.group(0), "scope_of", "exec"), _ns)
scope_of = _ns["scope_of"]


def test_two_names_sharing_their_first_20_characters_get_different_scopes():
    a, b = "01_chouryu_Tr_2024_154more.csv", "01_chouryu_Tr_2024_165more.csv"
    assert a[:20] == b[:20]
    assert scope_of(a) != scope_of(b)


def test_kansais_two_transformer_files_stay_apart_and_the_short_one_keeps_its_scope():
    assert scope_of("01_chouryu_Tr_2024.csv") == "01_chouryu_Tr_2024"          # 18 characters: unchanged
    assert scope_of("01_chouryu_Tr_2024_154more.csv") == "01_chouryu_Tr_2024_154more"


def test_names_that_carry_a_tier_keep_the_tier_as_scope():
    assert scope_of("jisseki_kikan_line_2024_06.csv") == "kikan"
    assert scope_of("jisseki_local01_line_2024_05.csv") == "local01"
    assert scope_of("tyoryu_2024_1.csv") == "tyoryu_2024"


# ---- the rest loader's scope: Hokuriku's FY2023 files apart, every FY2024 file as it was loaded --------------------
def test_hokurikus_fy2023_local_files_get_distinct_scopes():
    names = [f"jisseki_local_{p}_{k}_2023.csv" for p in ("fukui", "ishikawa", "toyama") for k in ("line", "tr")]
    scopes = {n: scope_of(n) for n in names}
    assert scopes["jisseki_local_fukui_line_2023.csv"] == scopes["jisseki_local_fukui_tr_2023.csv"] == "local_fukui"
    assert {scopes[n] for n in names} == {"local_fukui", "local_ishikawa", "local_toyama"}


def test_every_held_file_the_rest_loader_reads_for_fy2024_keeps_the_scope_it_was_loaded_with():
    import fnmatch
    import sys
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "governance"))
    import data_manifest
    globs = re.findall(r'^\s*"[A-Z]+":\s*\(\s*"data/([^"]+)"', SRC, re.M)
    assert len(globs) == 5, globs
    held = [p for p in data_manifest.load() for g in globs
            if p.rsplit("/", 1)[0] == g.rsplit("/", 1)[0] and fnmatch.fnmatch(p.rsplit("/", 1)[1], g.rsplit("/", 1)[1])]
    assert len(held) > 50, len(held)
    for p in held:
        fn = p.rsplit("/", 1)[1]
        m = re.search(r"(kikan\d*|local\d*|tyoryu_?\d*)", fn)                   # the rule FY2024 was loaded with
        assert scope_of(fn) == (m.group(1) if m else fn.rsplit(".", 1)[0]), fn
