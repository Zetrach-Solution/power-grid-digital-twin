"""dt/ingest/etl_msm_gpv.py downloads nothing: RISH's robots.txt disallows /arch, and standing order SO-1 does not
cover a disallowed path (the lead assistant, 2026-10-29). It reads held files only, and never deletes one. No
network, no database."""
import datetime as dt
import pathlib
import re
import sys
import urllib.request

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
SRC = (ROOT / "dt" / "ingest" / "etl_msm_gpv.py").read_text(encoding="utf-8")


def test_the_script_holds_no_way_to_fetch():
    assert not re.search(r"urlretrieve|urlopen|requests\.|http\.client|urllib\.request", SRC)
    assert "SO-1" in SRC and "docs/charter/standing_orders.md" in SRC


def test_the_script_never_deletes_a_held_file():
    assert ".unlink(" not in SRC and "os.remove" not in SRC and "shutil.rmtree" not in SRC


@pytest.fixture()
def etl(tmp_path, monkeypatch):
    pytest.importorskip("pandas")
    sys.path.insert(0, str(ROOT))
    from dt.ingest import etl_msm_gpv
    monkeypatch.setattr(etl_msm_gpv, "GRIB_DIR", tmp_path)
    monkeypatch.setattr(urllib.request, "urlretrieve",
                        lambda *a, **k: pytest.fail("etl_msm_gpv tried to download"))
    monkeypatch.setattr(urllib.request, "urlopen",
                        lambda *a, **k: pytest.fail("etl_msm_gpv tried to open a URL"))
    return etl_msm_gpv


def test_a_file_that_is_not_held_stops_the_run_with_the_reason(etl):
    t = dt.datetime(2024, 8, 15, 0)
    with pytest.raises(RuntimeError, match="SO-1") as e:
        etl._download(t)
    assert etl._fname(t) in str(e.value) and "/arch/" in str(e.value)


def test_a_held_file_is_read_where_it_is(etl, tmp_path):
    t = dt.datetime(2024, 8, 15, 0)
    held = tmp_path / etl._fname(t)
    held.write_bytes(b"\0" * 1_000_001)
    assert etl._download(t) == held and held.exists()
